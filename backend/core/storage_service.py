import logging
import uuid

import requests as http_requests
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

logger = logging.getLogger(__name__)


class SupabaseStorageError(Exception):
    """Raised when a Supabase Storage operation fails."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class SupabaseStorageService:
    """Upload and delete objects in Supabase Storage buckets.

    Uses the Supabase Storage REST API directly with the server-only
    service-role key. Clients never access this service directly —
    all uploads go through Django views and services.
    """

    @staticmethod
    def _get_base_url() -> str:
        supabase_url = settings.SUPABASE_URL
        if not supabase_url:
            raise SupabaseStorageError('SUPABASE_URL is not configured.')
        return supabase_url.rstrip('/')

    @staticmethod
    def _get_headers() -> dict:
        key = settings.SUPABASE_SERVICE_ROLE_KEY
        if not key:
            raise SupabaseStorageError('SUPABASE_SERVICE_ROLE_KEY is not configured.')
        return {
            'Authorization': f'Bearer {key}',
            'Content-Type': 'application/octet-stream',
        }

    @classmethod
    def upload(cls, bucket: str, file_bytes: bytes, content_type: str, object_path: str) -> str:
        """Upload file bytes to a Supabase Storage bucket.

        Args:
            bucket: Target bucket name.
            file_bytes: Raw file content.
            content_type: MIME type (e.g. image/png).
            object_path: Path within the bucket (e.g. 'pet-images/<uuid>.png').

        Returns:
            Public URL of the uploaded object.

        Raises:
            SupabaseStorageError: If the upload fails.
        """
        base_url = cls._get_base_url()
        headers = cls._get_headers()
        headers['Content-Type'] = content_type

        url = f'{base_url}/storage/v1/object/{bucket}/{object_path}'

        try:
            response = http_requests.post(url, data=file_bytes, headers=headers, timeout=30)
        except http_requests.RequestException as exc:
            logger.error('Supabase Storage upload failed for %s/%s: %s', bucket, object_path, exc)
            raise SupabaseStorageError(f'Storage upload failed: {exc}') from exc

        if response.status_code not in (200, 201):
            logger.error(
                'Supabase Storage upload returned %s for %s/%s: %s',
                response.status_code, bucket, object_path, response.text,
            )
            raise SupabaseStorageError(
                f'Storage upload returned status {response.status_code}.',
                status_code=response.status_code,
            )

        return f'{base_url}/storage/v1/object/public/{bucket}/{object_path}'

    @classmethod
    def delete(cls, bucket: str, object_path: str) -> bool:
        """Delete an object from a Supabase Storage bucket.

        Returns True if the object was deleted or did not exist.
        """
        base_url = cls._get_base_url()
        headers = cls._get_headers()

        url = f'{base_url}/storage/v1/object/{bucket}/{object_path}'

        try:
            response = http_requests.delete(url, headers=headers, timeout=30)
        except http_requests.RequestException as exc:
            logger.warning('Supabase Storage delete failed for %s/%s: %s', bucket, object_path, exc)
            return False

        if response.status_code in (200, 404):
            return True

        logger.warning(
            'Supabase Storage delete returned %s for %s/%s: %s',
            response.status_code, bucket, object_path, response.text,
        )
        return False

    @classmethod
    def download(cls, bucket: str, object_path: str, max_bytes: int) -> bytes:
        """Read an object using the server-only Storage credentials."""
        url = f'{cls._get_base_url()}/storage/v1/object/{bucket}/{object_path}'
        try:
            response = http_requests.get(
                url, headers=cls._get_headers(), timeout=30, stream=True,
            )
        except http_requests.RequestException as exc:
            raise SupabaseStorageError('Storage download failed.') from exc

        if response.status_code != 200:
            response.close()
            raise SupabaseStorageError(
                f'Storage download returned status {response.status_code}.',
                status_code=response.status_code,
            )
        content = bytearray()
        try:
            for chunk in response.iter_content(chunk_size=64 * 1024):
                if not chunk:
                    continue
                content.extend(chunk)
                if len(content) > max_bytes:
                    raise SupabaseStorageError('Stored object exceeds the allowed image size.')
        except http_requests.RequestException as exc:
            raise SupabaseStorageError('Storage download failed.') from exc
        finally:
            response.close()
        return bytes(content)

    @staticmethod
    def build_object_path(prefix: str, extension: str) -> str:
        """Generate a UUID-based object path.

        Example: build_object_path('pet-images', 'png') -> 'pet-images/<uuid32hex>.png'
        """
        return f'{prefix}/{uuid.uuid4().hex}.{extension.lstrip(".")}'


class MediaStorageError(Exception):
    """Raised when a local media storage operation fails."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class MediaStorageService:
    """Write and delete objects under Django's local ``MEDIA_ROOT``.

    Screening images are stored locally by default; Supabase Storage remains
    available for deployments that configure it.
    """

    @staticmethod
    def _storage_name(bucket: str, object_path: str) -> str:
        bucket = (bucket or '').strip('/').strip()
        object_path = (object_path or '').lstrip('/')
        if bucket and object_path:
            return f'{bucket}/{object_path}'
        return object_path or bucket

    @staticmethod
    def build_object_path(prefix: str, extension: str) -> str:
        """Generate a UUID-based object path."""
        return f'{prefix}/{uuid.uuid4().hex}.{extension.lstrip(".")}'

    @classmethod
    def upload(
        cls,
        bucket: str,
        file_bytes: bytes,
        content_type: str,
        object_path: str,
    ) -> str:
        """Write bytes to local media storage and return the public URL."""
        del content_type  # filesystem storage does not need MIME metadata
        name = cls._storage_name(bucket, object_path)
        try:
            saved_name = default_storage.save(name, ContentFile(file_bytes))
        except Exception as exc:
            logger.error('Local media upload failed for %s: %s', name, exc)
            raise MediaStorageError('Storage upload failed.') from exc
        try:
            return default_storage.url(saved_name)
        except Exception as exc:
            logger.error('Local media URL lookup failed for %s: %s', saved_name, exc)
            raise MediaStorageError('Storage URL lookup failed.') from exc

    @classmethod
    def delete(cls, bucket: str, object_path: str) -> bool:
        """Delete a local media object, returning True when it is gone."""
        name = cls._storage_name(bucket, object_path)
        try:
            if default_storage.exists(name):
                default_storage.delete(name)
        except Exception as exc:
            logger.warning('Local media delete failed for %s: %s', name, exc)
            return False
        return True

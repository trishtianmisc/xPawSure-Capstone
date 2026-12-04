# API_SPEC.md

> Version: 2.0
> Project: XPawSure
> Last Updated: July 2026

---

# 1. Overview

XPawSure exposes a REST API built with Django REST Framework.

Authentication uses JWT (SimpleJWT).

All endpoints require authentication unless explicitly marked as public.

All endpoints require role-based authorization.

The API returns JSON responses.

All timestamps are stored in UTC and serialized as ISO 8601 in `Asia/Manila`
time (`+08:00`). Date-only fields represent calendar dates in `Asia/Manila`
unless an endpoint documents a clinic-specific timezone override.

---

# 2. Authentication

## POST /api/auth/login/

Public.

Request:

{
  "email": "string",
  "password": "string"
}

Response (200):

{
  "refresh": "string",
  "access": "string",
  "user": {
    "id": "uuid",
    "email": "string",
    "full_name": "string",
    "role": "string",
    "clinic_name": "string | null",
    "profile_picture": "string (public URL or empty string)"
  }
}

`clinic_name` is the name of the clinic the staff member belongs to; `null` for users without a clinic (e.g. Super Admin, owners).

---

## POST /api/auth/refresh/

Public.

Request:

{
  "refresh": "string"
}

Response (200):

{
  "access": "string"
}

---

## POST /api/auth/register/

Public.

Owner self-registration only.

Request:

{
  "email": "string",
  "password": "string",
  "full_name": "string",
  "phone": "string (optional)"
}

Response (201):

{
  "id": "uuid",
  "email": "string",
  "full_name": "string",
  "role": "OWNER",
  "profile": {
    "id": "uuid",
    "address": null,
    "profile_picture": null
  }
}

Errors:

- 400: Validation error
- 409: Email already exists

---

## POST /api/auth/logout/

Requires authentication.

Blacklists the refresh token.

---

## POST /api/auth/change-password/

Requires authentication.

Request:

{
  "old_password": "string",
  "new_password": "string"
}

Response (200):

{
  "detail": "Password changed successfully"
}

---

## POST /api/auth/password-reset/

Public. Requests a password reset email for eligible mobile accounts (`OWNER`
or `VETERINARIAN`). The response is the same whether or not the email belongs
to an eligible account, to avoid exposing account existence. The endpoint is
rate limited.

Request:

{
  "email": "string"
}

Response (200):

{
  "detail": "If an account with that email exists, we sent a password reset link."
}

The email link expires after one hour and can be used once. Email delivery
failure does not reveal whether the account exists.

---

## POST /api/auth/password-reset/confirm/

Public. Exchanges a valid email reset token for a new password and invalidates
all existing sessions for that user.

Request:

{
  "token": "string",
  "new_password": "string (at least 8 characters; password validators apply)"
}

Responses:

- 200: password reset successfully
- 400: invalid, expired, or already-used link; or invalid password
- 429: request rate limit exceeded

---

## GET /api/auth/profile/

Requires authentication.

Returns the authenticated user's profile.

Response (200):

{
  "id": "uuid",
  "email": "string",
  "full_name": "string",
  "phone": "string",
  "role": "string",
  "is_active": true,
  "clinic_name": "string | null",
  "position": "string | null",
  "license_number": "string | null",
  "license_expiration_date": "YYYY-MM-DD | null",
  "profile_picture": "string (public URL or empty string)"
}

---

## PUT /api/auth/profile/

Requires authentication.

Accepts JSON or `multipart/form-data` when uploading a profile picture.

Request:

{
  "first_name": "string (optional)",
  "last_name": "string (optional)",
  "phone": "string (optional)",
  "profile_picture": "file (optional; JPEG, PNG, or WebP up to 2 MB; send null to remove)"
}

Response (200):

{
  "id": "uuid",
  "email": "string",
  "full_name": "string",
  "first_name": "string",
  "last_name": "string",
  "phone": "string",
  "role": "string",
  "clinic_name": "string | null",
  "position": "string | null",
  "license_number": "string | null",
  "license_expiration_date": "YYYY-MM-DD | null",
  "profile_picture": "string (public URL or empty string)"
}

Changing `phone` revokes any public pet QR phone-sharing consent. The owner
must opt in again before the new number can appear publicly.

---

# 3. Owner Profile Endpoints

## GET /api/owner/profile/

Requires authentication. Owner only.

Returns the owner profile of the authenticated user.

Response (200):

{
  "id": "uuid",
  "user": {
    "id": "uuid",
    "email": "string",
    "full_name": "string",
    "phone": "string"
  },
  "clinic": {
    "id": "uuid",
    "name": "string"
  },
  "address": "string",
  "profile_picture": "string (url)",
  "public_phone_consent": false
}

Implementation notes:

- `clinic` is always `null` — owners are not permanently attached to a clinic
  (see AUTHENTICATION.md). The key is kept so the documented shape stays stable.
- `profile_picture` is `""` when no picture has been uploaded.

---

## PUT /api/owner/profile/

Requires authentication. Owner only.

Request:

{
  "address": "string (optional)",
  "profile_picture": "file (optional)",
  "public_phone_consent": "boolean (optional)"
}

`public_phone_consent` defaults to `false`. Setting it to `true` requires a
phone number and allows that number to appear on the owner's public pet QR
profiles. The owner can revoke consent by setting it to `false`. Changing the
phone number revokes existing consent; the owner must opt in again.

`profile_picture` accepts JPEG, PNG, or WebP up to 2 MB; the file is stored in the
Supabase `owner-images` bucket and the returned URL is saved. Sending
`"profile_picture": null` clears the current picture.

Response (200) — same shape as GET above.

---

# 4. Pet Endpoints

## GET /api/pets/

Requires authentication.

Owner: Returns only own pets.
Clinic staff: Returns pets registered at their clinic.

Query parameters:

- search: string (name, breed)
- page: integer
- page_size: integer

Response (200):

{
  "count": integer,
  "next": "string (url)",
  "previous": "string (url)",
  "results": [
    {
      "id": "uuid",
      "name": "string",
      "species": "string",
      "breed": "string",
      "date_of_birth": "date",
      "sex": "string",
      "weight": "decimal",
      "color": "string",
      "owner": {
        "id": "uuid",
        "full_name": "string"
      }
    }
  ]
}

---

## POST /api/pets/

Requires authentication. Owner or receptionist.

Owner: Creates pet under own profile.
Receptionist: Creates pet under any owner at their clinic.

Request:

{
  "name": "string",
  "species": "string",
  "breed": "string (optional)",
  "date_of_birth": "date (optional)",
  "sex": "string (optional)",
  "weight": "decimal (optional)",
  "color": "string (optional)",
  "microchip_id": "string (optional)",
  "profile_picture": "file (optional)"
}

Response (201):

{
  "id": "uuid",
  "name": "string",
  ...
}

---

## GET /api/pets/{id}/

Requires authentication.

Returns pet detail.

---

## PUT /api/pets/{id}/

Requires authentication.

Owner: Can update own pets.
Clinic staff: Can update any pet at their clinic.

Note: Currently owner-only (`IsOwner`); clinic-staff update is not yet implemented.
Partial updates are supported — only provided fields change. `profile_picture: null`
clears the picture; a new image upload replaces it (multipart).

---

## DELETE /api/pets/{id}/

Requires authentication.

Soft delete.

Owner: Can delete own pets.
Clinic staff: Can delete any pet at their clinic.

Note: Currently owner-only (`IsOwner`); clinic-staff delete is not yet implemented.
Returns `204 No Content`. The pet disappears from list/detail but medical history
is preserved.

---

## GET /api/pets/public/{qr_code}/

Public. No authentication required.

Reached by scanning a pet's QR code (encoded value:
`{FRONTEND_URL}/pets/{qr_code}/public` → rendered by the web at
`/pets/:qrCode/public`). Throttled to 60 requests/min per IP.

Returns a restricted, privacy-safe profile of an active pet looked up by its
`qr_code` (the pet ID). Never exposes the owner's name, email, address,
microchip number, weight, or internal IDs. The owner contact number is null
unless the owner has explicitly opted in. Deleted or inactive pets return `404`.

Response (200):

{
  "qr_code": "uuid",
  "name": "string",
  "breed_name": "string | null",
  "sex": "MALE | FEMALE",
  "date_of_birth": "YYYY-MM-DD | null",
  "age": "integer | null",
  "color": "string | null",
  "profile_picture": "url | null",
  "owner_contact_number": "string | null",
  "vaccinations": [
    {
      "name": "string",
      "date_given": "YYYY-MM-DD",
      "next_due": "YYYY-MM-DD | null",
      "status": "OVERDUE | DUE_SOON | CURRENT | NO_DUE_DATE | null",
      "is_latest_in_series": "boolean",
      "source": "VET | OWNER"
    }
  ],
  "vaccination_statuses": ["OVERDUE", "CURRENT"]
}

`owner_contact_number` is shown only when the owner has opted in and has a
non-empty phone number; otherwise it is `null`.

The public QR profile exposes the full vaccination list with vaccine name,
administration date, next due date, and whether each record was reported by the
owner or entered by a veterinarian. It does not expose brand, batch, dose,
route, or notes. Per-record `status` is set only on the latest dose in a series;
older doses have `status: null`. The summary `vaccination_statuses` contains one
status per latest series, sorted by urgency: `OVERDUE`, `DUE_SOON`, `CURRENT`,
`NO_DUE_DATE` (`DUE_SOON` = due within 30 days).

---

## GET /api/receptionist/pets/  (Receptionist, web)

Clinic-scoped patient directory behind the sidebar "Patients" tab.

Query parameters: `search`, `owner_id`, `scope`, `page`, `page_size`

- Default: only active pets with at least one non-deleted appointment at the
  receptionist's own clinic whose status is not `CANCELLED` or `NO_SHOW`. A pet
  becomes a clinic patient once it has a non-cancelled, non-no-show appointment
  there; a pet whose only appointments were cancelled or no-show is not listed.
- `scope=owner` (requires `owner_id`): that owner's active pets from any clinic,
  regardless of appointment history at the caller's clinic.
- Detail and history endpoints still require only a non-deleted appointment at
  the clinic, so a pet removed from the directory by the rule above remains
  reachable by direct link (read-only access is unchanged).
- Invalid `page` / `page_size` values fall back to defaults (never a 500).
- Each `results[]` item carries the base pet fields plus `owner_name`
  (`"First Last"`, `null` if missing), `last_visit_date`, and
  `next_appointment_date`. Both dates are clinic-local `YYYY-MM-DD` strings in
  the receptionist's clinic timezone and are `null` when no such appointment
  exists: `last_visit_date` is the latest past appointment that is neither
  `CANCELLED` nor `NO_SHOW`; `next_appointment_date` is the next
  `PENDING`/`CONFIRMED` appointment from now onward.

## POST /api/receptionist/pets/

Requires authentication. Receptionist.

Registers a pet for an existing owner. Registration does not attach the pet to a
clinic — the pet appears in the clinic's Patients tab after its first appointment
there.

## GET /api/receptionist/pets/{id}/

Requires authentication. Receptionist.

Returns the pet only if it has an appointment at the receptionist's clinic,
otherwise `404`.

Payload: the base pet fields plus an `owner` block
(`{ "name": "First Last", "phone": "+63..." | null, "email": "..." }`) so the
detail page can show who to call. The owner block is detail-only — list rows
carry `owner_name` instead.

## PATCH /api/receptionist/pets/{id}/

Requires authentication. Receptionist.

Same clinic rule as GET — otherwise `404`.

## GET /api/receptionist/pets/{id}/history/

Requires authentication. Receptionist.

Visit history for the Patient record page: who saw the pet, when, and its
vaccines. The pet must have an appointment at the receptionist's clinic (`404`
otherwise); a receptionist without a staff profile gets `400`.

Response:

```json
{
  "vaccinations": [],
  "appointments": []
}
```

Each `appointments[]` item carries exactly `apt_id`, `apt_scheduled_at`,
`apt_type`, `apt_status`, and `vet_name` (`null` when unassigned).

Scoping (shared patients — a pet treated at multiple clinics):

- `appointments`: only records from the receptionist's own clinic (per
  `BUSINESS_RULES.md` — no records outside their own clinic).
- `vaccinations`: **pet-level** — returned in full, including owner-reported
  vaccinations that belong to the pet rather than any clinic.

Privacy: this is deliberately not the medical record. Consultations (SOAP notes,
diagnosis, treatment), prescriptions (items, instructions), and AI screenings are
vet- and clinic-admin-only, so they are never serialised here — no consultations,
prescriptions, or screenings keys, and no clinical values inside the appointment
rows. Any client needing those fields must use the vet or clinic-admin endpoints.

Read-only: the endpoint never mutates records (medical history is immutable).

Each `vaccinations[]` item also carries two reminder fields computed on the
server (the frontend never recomputes the windows):

- `due_status`: `DUE_SOON` (due today through today + 14 days), `OVERDUE`
  (up to 90 days past due), or `null` — always `null` when the row is not the
  latest dose of its series or has no next due date. Stages use the
  clinic-local (Asia/Manila) calendar day.
- `owner_reminded`: `true` when a clinic-sent `Clinic reminder`
  `VACCINATION_REMINDER` notification already exists for this record's current
  stage. The automatic owner scan never sets this flag.

## POST /api/receptionist/vaccinations/{id}/remind/

Requires authentication. Receptionist only (vet, owner, and clinic admin get
`403`).

Pushes the in-app vaccination reminder to the pet's owner from the Patient
record page. The vaccination's pet must be a patient of the receptionist's
clinic (`404` otherwise, including unknown ids). Allowed only when the
server-computed stage is `DUE_SOON` or `OVERDUE` — records beyond the 90-day
lookback, more than 14 days away, or that are not the latest dose of their
series return `400`.

Creates a clinic-sent `VACCINATION_REMINDER` notification
(`ntf_reference_table = "VACCINATION"`, `ntf_reference_id` = vaccination id,
title `Clinic reminder`, message
`"{clinic} reminds you: {pet}'s {vaccine} is due on {YYYY-MM-DD}. Please book an appointment."`).
This is distinct from the automatic owner-scan notification (title
`Vaccination Due Soon` / `Vaccination Overdue`): both may exist for the same
vaccination and stage, and only the clinic-sent one counts for
`owner_reminded` and `already_sent`.

Dedup is per (vaccination, stage) among clinic-sent reminders only. The stage
of an existing clinic reminder is derived from its `ntf_created_at`
(clinic-local calendar day) together with the record's next due date, so one
clinic reminder is sent per stage. Edge case: editing a record's next due date
after a reminder was sent changes the stage derived for that old reminder,
because it is recomputed from the new due date.

The same text is emailed to the owner through the mail helper after the
notification transaction commits (`transaction.on_commit`). Email failures are
logged and never fail the request. Limitation: a failed email is not retried —
the in-app notification already exists, so the stage is deduplicated.

Response (200):

```json
{ "already_sent": false, "email_sent": true }
```

`already_sent: true` when a clinic reminder for this stage already exists —
nothing is created and no email is sent. `email_sent` is present on the send
path only. Errors: `400` not due, `403` wrong role, `404` not found.

---

# 4A. Receptionist Owner Endpoints (Web)

## GET /api/owners/

Requires authentication. Receptionist.

Owner directory. Owners are platform-wide (not attached to one clinic), so by
default the list is not clinic-filtered. `pet_count` counts only the owner's
active pets that have an appointment at the receptionist's clinic.

Query parameters: `search`, `scope`, `page`, `page_size`

- `scope=clinic`: only owners whose pets are clinic patients (same rule as
  `GET /api/receptionist/pets/`). Used by the receptionist Owners tab, so it
  never lists owners with no record at that clinic.
- A receptionist without a staff profile gets `400` when `scope=clinic`.

## GET /api/owners/{id}/

Requires authentication. Receptionist.

`pets` only includes pets with an appointment at the receptionist's clinic.

---

# 4B. Clinic Admin Patient Endpoints (Web)

Read-only. Requires authentication as Clinic Admin. Other roles receive `403`;
all unsafe methods (`POST`, `PUT`, `PATCH`, `DELETE`) receive `403`.

A patient is the canonical clinic patient definition: an active, non-deleted pet
with a non-deleted appointment at the caller's clinic whose status is not
`CANCELLED` or `NO_SHOW`. This is the same definition used by the clinic admin
"Total Patients" KPI and the receptionist Patients directory.

## GET /api/clinic/patients/

Query parameters:

- `search`: pet name, owner first/last name, phone, or email
- `breed`: breed UUID
- `vaccination_status`: `up_to_date`, `due_soon`, `overdue`, or `none_recorded`
- `has_no_shows`: `true`/`1`/`yes`
- `sort`: `name`, `last_visit`, or `no_shows`
- `order`: `asc` or `desc`
- `page`, `page_size` (default `20`, maximum `100`)

Invalid `breed` or `vaccination_status` returns `400`.

Response:

```json
{
  "total": 12,
  "total_patients": 48,
  "page": 1,
  "page_size": 20,
  "total_pages": 3,
  "results": [
    {
      "id": "uuid",
      "name": "Bella",
      "profile_picture": null,
      "breed": "Shih Tzu",
      "sex": "FEMALE",
      "age": 3,
      "owner": {
        "name": "Maria Santos",
        "phone": "09171234567",
        "email": "maria@example.com"
      },
      "last_visit_date": "2026-10-01",
      "next_appointment_date": "2026-10-29",
      "total_appointments": 4,
      "no_show_count": 1,
      "cancelled_count": 2,
      "vaccination_status": "overdue"
    }
  ]
}
```

Notes:

- `total_patients` is the unfiltered canonical clinic patient count; `total` is
  the filtered count.
- `last_visit_date` is the latest past, non-cancelled/non-no-show appointment.
- `next_appointment_date` is the earliest `PENDING`/`CONFIRMED` appointment at or
  after the current time.
- Counts include all non-deleted clinic appointments, including cancelled and
  no-show appointments.
- Dates are clinic-local calendar dates; the clinic timezone is used to compute
  age and "today".

## GET /api/clinic/patients/{id}/

Returns one clinic patient. Pets outside the clinic or pets that are not clinic
patients return `404`.

Response:

```json
{
  "id": "uuid",
  "name": "Bella",
  "profile_picture": null,
  "breed": "Shih Tzu",
  "sex": "FEMALE",
  "age": 3,
  "date_of_birth": "2023-02-01",
  "weight": "6.50",
  "color": "Cream",
  "registered_at": "2024-01-15T02:30:00Z",
  "owner": {
    "name": "Maria Santos",
    "phone": "09171234567",
    "email": "maria@example.com"
  },
  "summary": {
    "consultations": 3,
    "vaccinations": 4,
    "ai_screenings": 5
  },
  "vaccination_status": "overdue",
  "vaccinations": [
    {
      "name": "Rabies",
      "date_given": "2026-01-05",
      "next_due": "2027-01-05"
    }
  ],
  "appointments": [
    {
      "apt_id": "uuid",
      "apt_scheduled_at": "2026-10-02T01:00:00Z",
      "apt_type": "CONSULTATION",
      "apt_status": "COMPLETED",
      "vet_name": "Dr. Reyes",
      "apt_cancellation_reason": null
    }
  ]
}
```

Scoping and privacy:

- Consultation summary and appointment history are clinic-scoped.
- Vaccinations and AI screening counts are pet-level, including records created
  outside the clinic.
- Appointment history is newest first and limited to 50 records.
- `apt_cancellation_reason` is returned only for `CANCELLED` appointments.
- The response never exposes QR codes, microchips, diagnoses, prescriptions,
  consultation notes, treatment details, screening results/images, or
  appointment reasons.

## GET /api/clinic/patients/{id}/appointments/

Paginated appointment history for one clinic patient. The detail endpoint
above embeds the same rows as a flat array capped at 50; this endpoint is
the paged source of truth for the history table (no 50-row cap).

Query parameters:

- `page` (default `1`), `page_size` (default `10`, maximum `100`); invalid or
  out-of-range values are clamped, never a `400`.

Response 200:

```json
{
  "total": 25,
  "page": 2,
  "page_size": 10,
  "total_pages": 3,
  "results": [
    {
      "apt_id": "uuid",
      "apt_scheduled_at": "2026-10-02T01:00:00Z",
      "apt_type": "CONSULTATION",
      "apt_status": "COMPLETED",
      "vet_name": "Dr. Reyes",
      "apt_cancellation_reason": null
    }
  ]
}
```

Notes:

- Same envelope shape as every other list endpoint (`staff`, `clinic/patients`,
  `appointments`, ...), so list pages share one Previous/Next pagination
  pattern.
- Clinic-scoped and newest first (`-apt_scheduled_at`), identical scoping to
  the detail payload: this clinic only, non-deleted appointments only.
- Pets outside the clinic or pets that are not clinic patients return `404`.
- Clinic Admin read-only: any write method returns `403`.

---

# 5. Appointment Endpoints

## GET /api/appointments/

Requires authentication. Receptionist or Clinic Admin (read). Owner bookings use
`GET /api/owner/appointments/`.

Owner: Returns own pets' appointments. `REVIEW` follow-ups are hidden from
owners until the receptionist schedules them. `CONFIRMATION` appointments are
visible and displayed as `AWAITING PAYMENT` with an in-app payment action (see
`POST /api/owner/appointments/{id}/checkout/`).
Clinic staff: Returns clinic appointments (clinic-scoped).

Query parameters:

- date (single day, `YYYY-MM-DD`), status, vet_id, pet_id, search, page, page_size
- date_from, date_to (`YYYY-MM-DD`, inclusive range on clinic-local calendar days
  in the clinic's configured timezone; used by Clinic Admin date-range filtering). `400` if a value is not
  a valid date or if `date_from` is after `date_to`.
- overdue (`1`/`true`): only past-due appointments (status `PENDING` or `CONFIRMED`
  with `apt_scheduled_at` already in the past). Used by the receptionist dashboard's
  "Needs attention" indicator; additive, combines with the other filters.
- has_request (`1`/`true`): only appointments with a vet request on record
  (`apt_request_type` not null). Used by the receptionist appointments page
  "Vet requests" filter; additive. Legacy rows without a recorded request are
  never matched.
- sort: `apt_scheduled_at` (oldest first) or `-apt_scheduled_at` (newest first,
  default). Unknown values fall back to the default. Ordering is applied in SQL
  before pagination, with `apt_id` as a tie-breaker.

Notes:

- `GET /api/appointments/` is read-only for Clinic Admin; creating appointments
  remains receptionist-only (`POST` returns `403` for Clinic Admin).
- Receptionist list rows include `has_open_request` (bool) and `vet_request`
  (`{ type, status, reason, requested_by, requested_at, decline_note }` or
  `null`). Other list consumers never receive the request block. The request
  `reason` is the vet's recorded reason text and is visible only to
  receptionists and the requesting veterinarian — never to owners.

---

## GET /api/dashboard/stats/

Requires authentication. Receptionist or Clinic Admin dashboard summary
(read-only).

Response: `today` (clinic-local-day status counts), `total_owners`, `total_pets`,
`recent_appointments`, `needs_attention` (the count of past-due appointments
still awaiting action), and `review_pending` (all open `REVIEW` follow-ups in
the clinic). `review_pending` drives the receptionist dashboard's "needs
review" card. `today.pending` counts only upcoming `PENDING` appointments;
past-due ones surface through `needs_attention` instead of double-counting in
Pending/Confirmed.

`vet_requests` lists the clinic's open veterinarian requests (one entry per
appointment with `apt_request_status = OPEN`), newest requested first, capped
at 5. Each entry is `{ apt_id, pet_name, type, requested_by, requested_at }`.
The key is included only for `RECEPTIONIST` callers; Clinic Admin responses
omit it. It drives the receptionist dashboard's "open vet request" group.

`total_pets` is the canonical clinic-patient count: distinct active,
non-deleted pets with at least one non-deleted appointment at the clinic whose
status is not `CANCELLED` or `NO_SHOW`. `total_owners` is the number of owners
of those pets. A pet that never booked at the clinic is not counted; repeated
visits count once; a pet whose only appointments were cancelled or no-show does
not count. The clinic admin "Total Patients" KPI, the receptionist
`GET /api/receptionist/pets/` directory, and the future clinic admin Patients
page must all use this definition.

`upcoming` counts every `PENDING` and `CONFIRMED` appointment scheduled from
now onward (clinic-local), regardless of day, so the dashboard's "To confirm"
card agrees with the appointments list the receptionist compares it against;
past-due rows are excluded here and surface through `needs_attention` instead.

`unpaid_completions` lists up to 10 `COMPLETED` appointments from the last 7
days (by scheduled time, clinic-local) with no `PAID` payment linked through
`APT_ID`, newest first. The list is empty when the clinic's consultation fee
is `0`, because every completion would otherwise be flagged. The field remains
for API consumers; the receptionist dashboard no longer renders a
"completed without payment" row, because no endpoint records a payment
against an already-completed appointment.

Refresh on read: overdue statuses are refreshed on reads. This endpoint and
`GET /api/appointments/` run `AppointmentService.close_past_due(clinic_id)`
for the requesting clinic before returning. It cancels past-due
`CONFIRMATION` appointments (reason "Payment not completed before appointment
time") and releases their slots, cancels past-due `PENDING` appointments
(reason "Not confirmed in time"), and marks `CONFIRMED` appointments more than
60 minutes past (`NO_SHOW_GRACE_MINUTES`) as `NO_SHOW`. The work is idempotent, clinic-scoped, and row-locked
(`select_for_update`), so no scheduler, Celery worker, or beat process is
required. Because the refresh runs first, past-due `PENDING` rows are already
`CANCELLED` and expired `CONFIRMED` rows are already `NO_SHOW` when the
counts are taken — `needs_attention` therefore surfaces late-but-actionable
`CONFIRMED` appointments (inside the grace window).

---

## POST /api/appointments/

Requires authentication. Owner or receptionist.

Owner: Books appointment for own pet (`POST /api/owner/appointments/`).
The receptionist web app no longer offers booking — owners book through the
mobile app. The endpoint still accepts a receptionist token for API clients
and books any pet at that clinic.

Owner booking rule: the owner must attach a skin screening result for the booked pet.
If `screening_id` is missing, does not belong to the pet, or the pet has no screening,
the API responds `403` with:

{ "detail": "A skin scan result is required for this pet before booking." }

Receptionist bookings are not gated by screenings.

Payment rule: when `CLINIC_SETTINGS.CLS_CONSULTATION_FEE` is greater than `0`, a
paid payment is required before the appointment exists (`pay_id` below). With a fee
of `0` the field is ignored and booking behaves exactly as before. See section 5B.

When payment is required but `pay_id` is missing, not `PAID`, already used, or does
not belong to this clinic/owner, the API responds `400` with:

{
  "detail": "This clinic requires payment before an appointment can be booked.",
  "code": "PAYMENT_REQUIRED",
  "amount": 500.0,
  "currency": "PHP"
}

`code` is `PAYMENT_INVALID` instead when a `pay_id` was supplied but cannot be used.

Initial status: owner bookings start as `PENDING` (awaiting clinic confirmation; owner
notified with `APPOINTMENT_CREATED`). Receptionist desk bookings start as `CONFIRMED`
(owner notified with `APPOINTMENT_CONFIRMED`). Follow-up appointments created from
a consultation recommendation start as `REVIEW` and are not directly creatable
through this endpoint.

Request (owner):

{
  "pet_id": "uuid",
  "slot_id": "uuid",
  "apt_type": "CONSULTATION | FOLLOW_UP | VACCINATION | AI_REVIEW | EMERGENCY",
  "reason": "string (optional)",
  "screening_id": "uuid (required for owner bookings)",
  "pay_id": "uuid (required when the clinic charges a fee)"
}

Request (receptionist) is the same payload minus `screening_id`.

Slot validation: the slot's day must be open in `CLINIC_OPERATING_HOURS`, and the
slot must fall inside that day's opening/closing times. A closed day returns
`{ "detail": "The clinic is closed on this day." }`; outside hours returns
`{ "detail": "This slot is outside the clinic operating hours." }`.

---

## GET /api/appointments/{id}/

Requires authentication. Receptionist, veterinarian (own appointments only), or
Clinic Admin (read-only). Appointments outside the caller's clinic return `404`.

Owner: own pets' appointments only; `REVIEW` follow-ups return `404`. Clinic
staff: appointments within their own clinic, otherwise `404`.

The owner detail response includes `consultation_fee`, the clinic's current fee,
so the mobile follow-up pay card can show the amount before it creates a
checkout. The value does not change an existing payment; the backend owns the
amount charged.

The shared `screening` summary includes the stored `symptom_answers`
questionnaire rows (display-only `{question, answer}` objects) alongside the
final condition, confidence, image URL, and review statuses. `symptom_answers`
is `null` when the screening was saved without a questionnaire.

The `consultation` object includes the consultation's own `created_at`
timestamp. The vet history endpoint also adds the source appointment's
`scheduled_at`, `checked_in_at`, and `completed_at` timestamps.

The detail response also includes `payment_provider_ref`, the linked payment's
provider reference (`null` when no payment is linked or the provider did not
return one), and a read-only `payment` summary (`null` when no payment is
linked):

{
  "status": "PENDING | PAID | FAILED | EXPIRED | REFUNDED | VOID",
  "amount": 250.0,
  "kind": "FULL | DOWN_PAYMENT | BALANCE",
  "fee_total": 500.0,
  "down_payment": 250.0,
  "balance_due": 0.0,
  "balance_paid": true,
  "currency": "PHP",
  "method": "GCASH | CARD | CASH",
  "reference_no": "XPS-20261026-A1B2C3",
  "provider_ref": "string | null",
  "paid_at": "timestamp | null",
  "refunded_at": "timestamp | null",
  "refund_reason": "string | null",
  "refund_reference": "RFD-YYYYMMDD-XXXXXX | null"
}

`kind` is `FULL` for the staff/counter payment, `DOWN_PAYMENT` for the
owner's 50% checkout, and `BALANCE` for the remaining 50% recorded at
check-in. `fee_total`, `down_payment`, and `balance_due` describe the whole
visit; `balance_paid` is true once a `PAID` balance row exists. `amount` is
the amount of this particular row.

The `payment` summary is included for receptionist, veterinarian, owner, and
clinic-admin appointment details. Web/mobile receipts also read the same refund
fields from the payment endpoints.

Receptionist appointment list rows also include this read-only payment summary
so quick check-in actions can be shown only when the server reports the balance
as paid (or no balance is due).

Clinic Admin receives a narrower, read-only summary for oversight: no
consultation, prescription, or other clinical records. It carries the owner's
contact details and both profile images (`pet_profile_image` and
`owner_profile_image`). Beyond the shared appointment fields it adds:

- `created_by_role`: `RECEPTIONIST` or `OWNER` (null for legacy rows with no
  recorded creator).
- `status_change`: who set the current status, and when -
  `{ changed_at, changed_by, changed_by_role, source }`. `source` is `STAFF`
  for audited staff transitions, `SYSTEM` for the past-due auto-close (it runs
  without a user and is attributed by fallback), `UNKNOWN` otherwise; all
  fields are null when no status has been set yet (e.g. `PENDING`).
- `screening`: narrower AI summary exposing the final condition only, with
  `vet_diagnosis` and `reviewed_at` (the veterinarian's recorded outcome).
  `null` when no screening is linked. No clinical notes are exposed.

Receptionist and veterinarian responses include the vet request block:
`has_open_request` (bool) and `vet_request` (`{ type, status, reason,
requested_by, requested_at, decline_note }`, `null` when none). The owner
detail response strips the block, both reason columns, and
`has_open_request`; owners never see a vet's request reason or a decline
note. Legacy appointments with no recorded request (`apt_request_type`
null) report `vet_request: null`.

---

## POST /api/appointments/{id}/confirm-follow-up/

Requires authentication. Receptionist only.

Schedules a `REVIEW` follow-up appointment. When the clinic's consultation fee
is greater than `0` it moves to `CONFIRMATION` (displayed as `AWAITING PAYMENT`)
and the owner is notified with a payment prompt (`APPOINTMENT_CREATED`). When
the fee is `0` it moves directly to `CONFIRMED` and the owner is notified with
`APPOINTMENT_CONFIRMED`; no payment is created.

The slot must be future, available, in the same clinic, and assigned to the
follow-up's veterinarian. The slot becomes `BOOKED` and `apt_scheduled_at`
becomes the slot start time.

Request:

{
  "slot_id": "uuid"
}

Responses:

- 200: updated appointment object
- 400: appointment is not `REVIEW`, is not a `FOLLOW_UP`, has no veterinarian,
  or `slot_id` is missing/invalid
- 403: caller is not a receptionist or belongs to another clinic
- 404: unknown appointment
- 409: slot is unknown, blocked/taken/past, or belongs to another
  veterinarian/clinic

This endpoint is the only way to perform `REVIEW -> CONFIRMATION` or
`REVIEW -> CONFIRMED`. A generic `PATCH` cannot make either transition.

---

## POST /api/owner/appointments/{id}/balance-checkout/

Requires authentication. Owner only; the appointment must belong to one of the
owner's pets, be `PENDING` or `CONFIRMED`, and have a paid down payment with a
remaining balance. The client sends only `method` (`GCASH` or `CARD`); the API
calculates the amount. A pending checkout is not considered paid. On provider
settlement the `BALANCE` row remains separate from the down-payment receipt and
does not change appointment status.

## POST /api/appointments/{id}/balance/cash/

Requires authentication. Receptionist only, within the receptionist's clinic.
The appointment must be `CONFIRMED` and within the clinic-local check-in window.
Records a `PAID` `BALANCE` row with method/provider `CASH` without changing the
appointment status. The receptionist can check the patient in after the API
reports that the balance is paid. Requests are idempotent.

## POST /api/owner/appointments/{id}/checkout/

Requires authentication. Owner only; the appointment must belong to one of the
caller's pets. The appointment must be a `FOLLOW_UP` in `CONFIRMATION`, and its
scheduled time must still be in the future.

Starts or resumes the payment for a follow-up that is already scheduled. The
slot is already `BOOKED`; this endpoint does not create an appointment or
consume a slot.

Request:

{
  "method": "GCASH | CARD"
}

The amount is always 50% of the clinic's consultation fee
(`kind = DOWN_PAYMENT`); the owner may optionally pay the remaining balance
online before check-in. A pending
attempt is reused, so tapping Pay twice does not create duplicate payments. A
failed, expired, or void attempt stays as history and a new attempt is
created.

`appointment_id` remains `null` on the payment until it is `PAID`; the intended
appointment is tracked in `pay_metadata.appointment_id`. On successful payment
the backend links `APT_ID`, moves the appointment to `CONFIRMED`, and notifies
the owner (`APPOINTMENT_CONFIRMED`). If the appointment was cancelled or is
already past due when payment settles, the payment stays recorded for manual
reconciliation and the appointment is not changed.

Responses:

- 201: pending payment object with `checkout_url`
- 400 `VALIDATION_ERROR` / `METHOD_NOT_ALLOWED`
- 404 `APPOINTMENT_NOT_FOUND` / `PET_NOT_FOUND`
- 409 `NOT_A_FOLLOW_UP` / `NOT_AWAITING_PAYMENT` / `APPOINTMENT_EXPIRED` /
  `ALREADY_PAID` / `PAYMENT_NOT_REQUIRED`
- 502 `PROVIDER_ERROR` · 503 `PROVIDER_NOT_CONFIGURED` / `PROVIDER_MISCONFIGURED`

A pending checkout can be cancelled with `POST /api/payments/{id}/cancel/`.
That voids the checkout only; the appointment stays `CONFIRMATION` until it is
paid or auto-cancelled at the scheduled time. The owner cannot cancel a
`CONFIRMATION` follow-up itself.

When the appointment has a linked screening, the payload embeds a `screening`
summary object (`ais_id`, `disease`, `ais_confidence`, `ais_model_version`,
`ais_status`, `ais_source`, `ais_is_correct`, `ais_created_at`, `image_url`,
`claude_status`, `cross_analysis_status`, and `symptom_answers`). The
`symptom_answers` field carries the owner's questionnaire rows as display-only
context for the treatment team and is `null` when absent; it can never
influence the AI fields.

---

## PATCH /api/appointments/{id}/

Requires authentication. Receptionist.

Update appointment status. Clinic Admin cannot write appointments: a Clinic
Admin `PATCH` returns `403` (their access to this endpoint is read-only).
Appointments outside the caller's clinic return `404`. Veterinarians cannot
change status directly: a veterinarian `PATCH` returns `403`. Veterinarians
submit reschedule or cancellation requests through the endpoints in section
5A instead.

Request body:

{
  "status": "CONFIRMED | CHECKED_IN | COMPLETED | CANCELLED | NO_SHOW",
  "cancellation_reason": "string (optional)"
}

Check-in does not record payment. When a balance is due, the backend rejects
check-in until the owner balance checkout has settled or reception has recorded
cash using `POST /api/appointments/{id}/balance/cash/`.

Time-based rules (clinic timezone "now"):

- Confirming a `PENDING` appointment whose scheduled time has passed returns `400`:
  `{ "detail": "Cannot confirm an appointment that has already passed." }`
- Checking in before the appointment's calendar date returns `400`:
  `{ "detail": "Cannot check in before the appointment date." }`. Check-in is
  allowed at any time on the appointment's date, even before the scheduled
  slot time.
- Cash recording and check-in are allowed only through the 60-minute no-show
  grace period after the scheduled time. After that, the appointment's
  check-in window is closed.
- Marking `NO_SHOW` before the scheduled time returns `400`:
  `{ "detail": "Cannot mark an appointment as no-show before its scheduled time." }`
- `NO_SHOW` is allowed immediately once the scheduled time has passed. The
  60-minute grace period (`NO_SHOW_GRACE_MINUTES`) gates read-time auto-close
  and the `CHECKED_IN` action.
- Invalid status transitions still return `400` as before.
- `REVIEW` and `CONFIRMATION` may only transition to `CANCELLED` through this
  endpoint. Scheduling a `REVIEW` follow-up uses the dedicated confirm endpoint.
- Cancelling an appointment refunds every `PAID` payment for the visit
  automatically in full, regardless of reschedule. This includes the owner's
  down/full payment and any online or staff-recorded balance. The response
  `payment` summary becomes `REFUNDED`; each refund is stamped with
  `refund_reason = "Receptionist cancelled the appointment."`, a unique
  `RFD-YYYYMMDD-XXXXXX` reference, a `REFUNDED` payment event,
  `PAYMENT_REFUNDED` audit row, and `PAYMENT_REFUNDED` owner notification. This
  is ledger-only and idempotent.
- Marking an appointment `COMPLETED` creates its consultation's linked
  `FOLLOW_UP` appointment in `REVIEW` status when follow-up was requested.
  Cancelling the source appointment before completion creates no follow-up.
  If a linked follow-up was already processed under the previous behavior, it
  is left untouched.

---

## DELETE /api/appointments/{id}/

Requires authentication.

Soft delete.

---

## POST /api/appointments/{id}/request/decline/

Requires authentication. Receptionist. Declines an open veterinarian request
without changing the appointment itself.

Request body:

- note (required): 1-200 characters

Responses:

- 200: appointment detail with `vet_request.status = DECLINED` and
  `vet_request.decline_note` set
- 400: missing/blank/over-long note, no open request, or no staff profile
- 403: caller is not a receptionist
- 404: unknown appointment, or the appointment belongs to another clinic

The decline is recorded in the audit log (actor + note), and the requesting
veterinarian receives a neutral notification — the note text is never placed
in the notification body.

---

## POST /api/appointments/{id}/reschedule/

Requires authentication. Receptionist. Moves an appointment to another
available slot of the same veterinarian.

Request body:

- slot_id (required): UUID of the target slot

Responses:

- 200: appointment detail with the new `apt_scheduled_at`. When the
  appointment had an OPEN `RESCHEDULE` request, that request is resolved in
  the same transaction (an OPEN `CANCEL` request is left open); otherwise the
  appointment keeps its current request state.
- 400: missing `slot_id`, slot already booked/stale/not for this vet
  ("That slot is no longer available."), appointment not in `PENDING`/
  `CONFIRMED`, or no staff profile
- 403: caller is not a receptionist
- 404: unknown appointment or slot
- 409: appointment status does not allow rescheduling

The appointment and the target slot are locked together
(`select_for_update`) so two concurrent moves cannot take the same slot. A
stale slot is reported as `400` (not `409`) so the receptionist can simply
pick another slot. The move is audited with the old and new scheduled times.

A successful move sets `apt_rescheduled_at` to the current time, clears
`apt_reschedule_acknowledged_at`, and returns `reschedule_approval_pending:
true`. The owner receives an `APPOINTMENT_RESCHEDULED` notification with
Approve/Cancel actions; the appointment's status is unchanged. A second
reschedule clears any earlier acknowledgement and asks the owner again.

---

## POST /api/owner/appointments/{id}/reschedule/approve/

Requires authentication. Owner only; the appointment must belong to one of the
caller's pets.

Records the owner's acknowledgement of the latest reschedule set by the clinic.
Approval is an acknowledgement only: it never changes `apt_status` and never
moves the slot. The appointment remains `PENDING`/`CONFIRMED`, and the owner can
still cancel it through `POST /api/owner/appointments/{id}/cancel/`.

No request body is required.

Responses:

- 200: appointment detail with `apt_reschedule_acknowledged_at` set,
  `reschedule_approval_pending: false`, and the unchanged `apt_status`.
  Repeating the call is idempotent and returns the same state.
- 400: the appointment has no reschedule, its status is not `PENDING` or
  `CONFIRMED`, the scheduled time has passed, or no owner profile exists
- 403: caller is not an owner
- 404: unknown appointment, or it belongs to another owner

If the owner ignores the notification, the appointment stays scheduled at the
new time; there is no automatic cancellation or hold.

---

## POST /api/owner/appointments/{id}/cancel/

Requires authentication. Owner only; the appointment must belong to one of the
caller's pets and be `PENDING` or `CONFIRMED`.

Request body (optional):

{
  "reason": "string"
}

The appointment becomes `CANCELLED`, the slot is freed, and an
`APPOINTMENT_CANCELLED` notification is sent. If the appointment was rescheduled
by the clinic (`APT_RESCHEDULED_AT` is set), every `PAID` payment for the visit
(the owner's down/full payment and any balance recorded at check-in) is
atomically refunded in full:

- `status` becomes `REFUNDED`
- `refunded_at` is stamped
- `refund_reason` is `Owner cancelled a rescheduled appointment.`
- `refund_reference` is a unique `RFD-YYYYMMDD-XXXXXX`
- a `REFUNDED` payment event, `PAYMENT_REFUNDED` audit row, and
  `PAYMENT_REFUNDED` owner notification are written

Refund is ledger-only (no provider refund API). Repeating the cancellation
cannot refund twice. Owner cancellations without a prior reschedule and
appointments with no `PAID` payment do not refund. Receptionist cancellations
use the automatic refund on `PATCH /api/appointments/{id}/` above and refund
every `PAID` payment for the visit regardless of reschedule.

Responses:

- 200: updated owner appointment detail, including the `payment` summary
- 400: no owner profile, or the appointment is no longer cancellable
- 403: caller is not an owner
- 404: unknown appointment, or it belongs to another owner

---

## GET /api/appointments/volume/

Requires authentication. Clinic Admin.

Daily appointment counts for the Clinic Admin oversight trend chart.

Query parameters:

- date_from, date_to (`YYYY-MM-DD`, optional), vet_id, status
- Default window: last 30 clinic-local days ending today.
- Same `400` validation rules as `GET /api/appointments/` for the date params.

Response:

{ "results": [ { "date": "2026-10-01", "count": 3 }, { "date": "2026-10-02", "count": 0 } ] }

Days are bucketed on clinic timezone calendar boundaries and zero-filled across the
window so chart timelines have no gaps.

---

# 5A. Veterinarian Appointment Endpoints

Requires authentication with the `VETERINARIAN` role. A veterinarian may only act on
appointments assigned to them at their own clinic; appointments belonging to another
veterinarian return `403`, and unknown ones return `404`. Callers without a staff
profile receive `400`.

## GET /api/veterinarian/dashboard/

Query parameters:

- date (optional, `YYYY-MM-DD`, defaults to the clinic-local today). `400` for an
  invalid date.

Response (200): `{ clinic_name, stats: { consultations_this_month, pending, completed,
today_stats: { total, confirmed, ongoing, completed } }, today_consultations: [
...appointment summaries ], upcoming_consultations: [ ...appointment summaries ] }`.
`today_consultations` lists the vet's appointments scheduled on `date` (confirmed,
checked-in, in-progress, and completed). `upcoming_consultations` lists the vet's confirmed,
checked-in, and in-progress appointments scheduled on or after `date`, ordered by schedule
time, capped at 10.

The monthly stats remain for mobile clients and are scoped to the calendar month of the
`date` query parameter: `consultations_this_month` is the monthly total (confirmed,
checked-in, in-progress, and completed appointments scheduled within that month, so
`consultations_this_month == pending + completed`), `pending` counts the not-completed
portion (confirmed, checked-in, in-progress), and `completed` counts completed appointments.
Unconfirmed (PENDING), cancelled, and no-show appointments are excluded from all three.

`today_stats` is scoped to `date` and powers the four web dashboard cards:
`total` is the sum of confirmed, ongoing, and completed appointments that day,
`confirmed` counts confirmed appointments (Upcoming), `ongoing` counts checked-in plus
in-progress appointments, and `completed` counts completed appointments. PENDING,
cancelled, and no-show appointments are excluded.

---

## GET /api/veterinarian/appointments/

Query parameters: `start_date`, `end_date` (optional `YYYY-MM-DD`; `400` for invalid
values or when `start_date` is after `end_date`). Returns the vet's own appointments as
appointment summaries (each includes `apt_reschedule_request_reason` and
`apt_cancellation_request_reason`). Each summary embeds the same `screening`
object as `GET /api/appointments/{id}/`, including the display-only
`symptom_answers` rows.

---

## GET /api/veterinarian/pets/{pet_id}/history/

Returns the pet's completed consultation history at the veterinarian's clinic,
newest first. Only consultations tied to `COMPLETED` appointments are included.
Only consultations from the caller's clinic are included. Accessible to
veterinarians; the pet must have at least one appointment at the caller's clinic.

Response (200):

- pet: `{ pet_id, pet_name, pet_species, pet_profile_image }`
- consultations: array of consultation objects (same shape as
  `GET /api/appointments/{id}/` `consultation`, plus `scheduled_at` and the
  source appointment's `checked_in_at` and `completed_at`; either timestamp is
  `null` when it was never recorded).

Responses:

- 400: the caller has no staff profile or is not assigned to a clinic
- 403: the caller is not a veterinarian
- 404: unknown pet, or the pet has no appointments at the caller's clinic

---

## POST /api/veterinarian/appointments/{id}/start/

Starts the consultation for an assigned appointment. Responses: `200` with the
appointment detail, `403` when the appointment belongs to another veterinarian, `409`
when the appointment is not in a startable status.

---

## POST /api/veterinarian/appointments/{id}/request-reschedule/

Requires the appointment to be `CONFIRMED`. Records the reason without changing
`apt_status`. Only one open request is allowed per appointment.

Request body:

- reason (required): non-empty string

Response (200): Appointment detail with `apt_reschedule_request_reason` set.

On submission every receptionist and clinic admin of the appointment's clinic
receives a neutral `SYSTEM` notification (`Reschedule Requested`,
`ntf_reference_table = APPOINTMENT`); the reason text is never included.

Responses:

- 400: missing/blank reason, the caller has no staff profile, or the
  appointment already has an open request
- 403: appointment belongs to another veterinarian, or caller is not a veterinarian
- 404: unknown appointment
- 409: appointment is not `CONFIRMED`

---

## POST /api/veterinarian/appointments/{id}/request-cancel/

Requires the appointment to be `CONFIRMED`. Records the reason without changing
`apt_status`; cancellation is a request, not a direct cancellation. Only one
open request is allowed per appointment.

Request body:

- reason (required): non-empty string

Response (200): Appointment detail with `apt_cancellation_request_reason` set.

On submission every receptionist and clinic admin of the appointment's clinic
receives a neutral `SYSTEM` notification (`Cancellation Requested`,
`ntf_reference_table = APPOINTMENT`); the reason text is never included.

Responses:

- 400: missing/blank reason, the caller has no staff profile, or the
  appointment already has an open request
- 403: appointment belongs to another veterinarian, or caller is not a veterinarian
- 404: unknown appointment
- 409: appointment is not `CONFIRMED`

---

# 5B. Payment Endpoints

Payments gate booking: the consultation fee is configured per clinic
(`CLINIC_SETTINGS.CLS_CONSULTATION_FEE`, default `0.00`). A fee of `0` disables
the gate entirely.

`POST /api/payments/checkout/` is for a new booking whose slot is still
available. A follow-up whose slot is already booked uses
`POST /api/owner/appointments/{id}/checkout/` instead. Zero-fee follow-ups are
confirmed by the scheduling endpoint and never create a payment.

Providers: `PAYMENT_MODE=mock` (default, signed checkout page in the web app) or
`PAYMENT_MODE=paymongo` (hosted checkout + webhook). See `docs/database/PAYMENT.md`.

The amount is also exposed before checkout so the booking flow can show it:
`GET /api/owner/clinics/` returns `consultation_fee` per clinic (owners), and
`GET /api/clinic/settings/` returns it for staff.

When a payment settles or a checkout lapses the owner receives an in-app
notification (`PAYMENT_COMPLETED` / `PAYMENT_EXPIRED`, `ntf_reference_table`
`PAYMENT`) — the mobile app does not have to poll to learn the outcome.

Payment object:

{
  "pay_id": "uuid",
  "reference_no": "XPS-20261026-A1B2C3",
  "clinic_id": "uuid",
  "owner_id": "uuid",
  "owner_name": "Olivia Owner",
  "appointment_id": null,
  "pet_name": "Rex",
  "amount": 250.0,
  "kind": "FULL | DOWN_PAYMENT | BALANCE",
  "fee_total": 500.0,
  "down_payment": 250.0,
  "balance_due": 250.0,
  "currency": "PHP",
  "method": "GCASH | CARD | CASH",
  "status": "PENDING | PAID | FAILED | EXPIRED | REFUNDED | VOID",
  "provider": "MOCK | PAYMONGO | CASH",
  "checkout_url": "https://…/payments/mock/XPS-…?token=…",
  "expires_at": "2026-10-26T12:34:56Z",
  "paid_at": null,
  "failure_reason": null,
  "refunded_at": null,
  "refund_reason": null,
  "refund_reference": null,
  "created_at": "…",
  "updated_at": "…"
}

---

## POST /api/payments/checkout/

Requires authentication. Receptionist or owner — clinic admins get `403`
(clinic admins read payments; only the counter and the payer record them).

Creates the payment for a booking. The slot must still be `AVAILABLE`; owners
pay only for their own pets and must pass the `screening_id` their booking will
use. The amount always comes from the clinic's consultation fee: owners are
charged 50% (`kind = DOWN_PAYMENT`) and staff at the counter pay the full fee
(`kind = FULL`).

Allowed methods: staff `GCASH | CARD | CASH`, owners `GCASH | CARD` only.
`CASH` is stored as `PAID` immediately (recorded at the counter); the other
methods return a `checkout_url`.

Request:

{
  "pet_id": "uuid",
  "slot_id": "uuid",
  "apt_type": "CONSULTATION | FOLLOW_UP | VACCINATION | AI_REVIEW | EMERGENCY",
  "method": "GCASH | CARD | CASH",
  "reason": "string (optional)",
  "screening_id": "uuid (owner bookings only)"
}

Responses:

- 201: payment object
- 400 `PAYMENT_NOT_REQUIRED`: the clinic fee is `0`
- 400 `METHOD_NOT_ALLOWED`: method not available for this role
- 400 `SCREENING_REQUIRED`: owner checkout without a screening
- 403 `BOOKING_NOT_ALLOWED`: clinic has disabled owner booking
- 404 `PET_NOT_FOUND` / `SLOT_NOT_FOUND`
- 409 `SLOT_UNAVAILABLE`: slot was taken between lookup and write
- 502 `PROVIDER_ERROR`: gateway unreachable (nothing is stored)

---

## GET /api/payments/

Requires authentication. Receptionist or clinic admin. Scoped to the caller's
clinic; owners get `403`.

**Role split.** A receptionist request shows only the clinic's collection for
the current clinic-local day: the server forces the paid window to today and
IGNORES every client date parameter (`date_from`, `date_to`, `paid_from`,
`paid_to`) outright — not even a malformed value returns `400`, because the
parameter is not part of a receptionist request. The one exception is an
appointment-scoped request (`appointment` supplied): that already narrows to a
single clinic-checked appointment, so no paid window is applied and that
appointment's payments — including unpaid attempts — are returned regardless
of day. Clinic admins keep the full history and the date filters below.

Query params: `status`, `method`, `reference` (partial match on receipt
number, owner first/last name, or pet name), `appointment` (uuid),
`date_from`, `date_to` (creation date, `Asia/Manila` calendar days — clinic
admin only), `paid_from`, `paid_to` (payment date, clinic-local calendar days —
clinic admin only; excludes unpaid rows, so a range here reconciles with the
revenue KPI for the same range), `page`, `page_size` (max 100).

`paid_from`/`paid_to` are inclusive clinic-local days (`[from 00:00, to+1
00:00)` in the clinic's time zone). Validation (clinic admin only): `400
VALIDATION_ERROR` when a date is malformed, `paid_from` is after `paid_to`,
or the paid range exceeds 366 days.

Response (200):

{ "total", "page", "page_size", "total_pages",
  "paid_from", "paid_to",
  "summary": { "paid_total", "pending_total", "refunded_total", "payment_count" },
  "results": [payment] }

`paid_from`/`paid_to` echo the paid window the server actually applied —
`today`/`today` for a receptionist (except an appointment-scoped request,
which echoes `null`/`null` because no window was applied), the parsed
parameters (or `null` when unbounded) for a clinic admin — so a UI can render
its own date line without trusting the client clock.

`summary` aggregates EVERY payment matching the filters (independent of
`page`/`page_size`) with one conditional-sum query on the same queryset.
Amounts are fixed two-decimal strings; `paid_total` counts only `PAID` rows
(never netted against refunds) and honours the paid window, so it equals the
Reports revenue KPI for the same range — for a receptionist the strip IS the
clinic admin's `paid_from=paid_to=today` figure. On that strip a receptionist's
`pending_total` is always `0.00`: unpaid rows have no `PAY_PAID_AT`, so no
paid window can hold them. An appointment-scoped request has no window, so its
`pending_total` can be non-zero (unpaid attempts for that appointment count).

**Exact-receipt exception (receptionist only).** With `reference`, the search
narrows only the list — `summary` still describes the whole windowed day, so
a lookup never moves a total. When `reference` is an exact `pay_reference`
(unique), that one payment is pulled into the list from outside today's
window (an owner asking about an older visit): scope, `status` and `method`
still apply; only the paid window is lifted for that single row. Owner/pet
name searches stay inside the window. `total` counts the list (including the
escaped row), while `payment_count` stays with the summary (windowed).
Without the escape — every clinic admin and owner request — `payment_count`
equals `total`.

---

## GET /api/owner/payments/

Requires authentication. Owner only — clinic staff get `403`. Same query params
and response envelope as `GET /api/payments/`, scoped to the caller's own
payments.

`?status=PENDING` is how the mobile app finds a checkout that was abandoned
mid-payment and offers "resume payment".

`?appointment={id}` matches both the linked `PAID` payment and pending
follow-up attempts whose `pay_metadata.appointment_id` equals the appointment.
That lets the appointment detail screen resume a follow-up checkout before the
payment is linked.

---

## GET /api/payments/{id}/

Requires authentication. Owners read their own payments, clinic staff read their
clinic's payments, otherwise `404`.

---

## POST /api/payments/{id}/cancel/

Requires authentication. Receptionist or owner (the payer) — clinic admins get
`403`: like checkout, cancelling is a counter/owner action even though clinic
admins may read the payment.

Only `PENDING` payments can be cancelled → `VOID`. Settled payments return
`409 { "code": "PAYMENT_PROCESSED" }`; there is no staff endpoint to manually
void or refund a settled payment. Automatic refunds are created by owner
cancellation after reschedule or receptionist cancellation, as described above.

---

## GET /api/payments/mock/{reference}/?token=…

No authentication: the signed `token` from `checkout_url` is the credential.

Returns the payment so a checkout page can poll until it is `PAID`, `FAILED`, or
`EXPIRED`. An invalid or stale token returns
`403 { "code": "INVALID_TOKEN" }`.

---

## POST /api/payments/mock/{reference}/confirm/

No authentication (signed token only). Drives the mock checkout:

{ "token": "…", "outcome": "success | decline | expire" }

Responses: `200` payment object · `400 PAYMENT_EXPIRED` · `409 PAYMENT_PROCESSED`
(already confirmed) · `403 INVALID_TOKEN`.

---

## POST /api/payments/webhooks/paymongo/

PayMongo callback (no session auth). Requires `PAYMONGO_WEBHOOK_SECRET`; verifies
`Paymongo-Signature` (`t`, `te`, `li` parts; `HMAC-SHA256(secret, "{t}.{raw_body}")`,
constant-time compare) before touching data.

Handles `checkout_session.payment.paid`, `checkout_session.payment.failed`, and
`checkout_session.expired`, matched on `reference_number`. Replays are no-ops.

Responses: `200 { "received": true }` · `403 INVALID_SIGNATURE` ·
`400 INVALID_PAYLOAD` · `503 WEBHOOK_NOT_CONFIGURED`.

---

## GET /api/clinic/settings/

Requires authentication. Clinic admin or receptionist (read-only for
receptionists — only clinic admins may `PUT`).

`consultation_fee` is the amount the payment module charges. A value of `0`
means no payment is required and `pay_id` is ignored by the booking endpoints.

Response (200):

{
  "opening_time": "09:00:00",
  "closing_time": "17:00:00",
  "appointment_duration": 30,
  "max_appointments_per_day": 50,
  "allow_owner_booking": true,
  "consultation_fee": 500,
  "timezone": "Asia/Manila"
}

`PUT` accepts the same fields; `consultation_fee` is optional (omitting it keeps
the stored value) and must be between 0 and 1000000 with at most 2 decimals.

---

# 5C. Owner Clinic Discovery (Mobile)

Requires authentication with the `OWNER` role.

## GET /api/owner/clinics/

Returns clinics that are `ACTIVE`, not deleted, and have owner booking enabled.
The response is a JSON array ordered by clinic name:

```json
[
  {
    "cln_id": "5e0f5d8e-8e5d-4f0e-9d6a-6d4d7a3a1f0e",
    "cln_name": "Happy Paws Clinic",
    "cln_address": "123 Main Street, Manila",
    "cln_phone": "09171234567",
    "cln_logo_url": null,
    "consultation_fee": 500,
    "cln_latitude": 14.599512,
    "cln_longitude": 120.984222
  }
]
```

`cln_latitude` and `cln_longitude` are numbers when the clinic address has been
geocoded, or `null` when no map location is available yet. A clinic without
coordinates remains in the list and is still bookable; the mobile app simply
does not render a pin for it. This endpoint only reads cached coordinates and
never calls the geocoding provider.

## GET /api/owner/vets/

Returns bookable veterinarians at the requested clinic. Query params:
`clinic_id` (required), `date` (optional). Each row includes `stf_id`,
`full_name`, `email`, `profile_picture` (URL or `null`), and
`available_count` (`null` when no date was supplied).

---

# 6. Schedule Management

## GET /api/schedule/

Receptionist only.

Returns vet schedule for a date range.

Query params:

- start_date (required): YYYY-MM-DD
- end_date (required): YYYY-MM-DD, max 7 days from start
- vet_id (optional): filter to a single vet

Response (200):

{
  "start_date": "2026-09-18",
  "end_date": "2026-09-20",
  "vets": [
    {
      "stf_id": "uuid",
      "full_name": "Dr. Smith",
      "days": [
        {
          "date": "2026-09-18",
          "is_working": true,
          "slots": [
            {
              "vsl_id": "uuid",
              "vsl_start_time": "09:00",
              "vsl_end_time": "09:30",
              "status": "AVAILABLE",
              "is_past": false,
              "appointment": null
            }
          ]
        }
      ]
    }
  ]
}

`is_past` is computed against the clinic timezone (not the caller's clock): true when the slot's date is before today, or it is today and the slot has already started. The schedule grid, its block-confirmation counts, and the block-remaining endpoint share this clock.

---

## GET /api/schedule/vet-list/

Receptionist only.

Returns list of veterinarians with today's slot summary.

Response (200):

{
  "vets": [
    {
      "stf_id": "uuid",
      "full_name": "Dr. Smith",
      "today_summary": {
        "total_slots": 16,
        "booked": 3,
        "available": 10,
        "blocked": 3,
        "is_working": true,
        "has_slots": true
      }
    }
  ]
}

---

## POST /api/generate-slots/

Receptionist only.

Pre-generates time slots for vets based on clinic operating hours.

Request:

{
  "start_date": "2026-09-18",
  "end_date": "2026-09-24",
  "vet_id": "uuid (optional)"
}

Response (200):

{
  "generated": true,
  "slots_created": 96,
  "already_existed": 16,
  "skipped_dates": [
    { "date": "2026-09-20", "reason": "clinic_closed" }
  ]
}

- `slots_created` counts only slots created by this call; slots that already existed for the vet/date are reported in `already_existed`.
- `skipped_dates` lists dates where nothing could be generated (no operating hours / clinic closed), deduplicated across vets. The only `reason` value is `clinic_closed`.

---

## PATCH /api/schedule/slots/{slot_id}/status/

Receptionist only.

Toggles a slot's status between AVAILABLE and BLOCKED.

Request:

{
  "status": "BLOCKED"
}

Response (200):

{
  "vsl_id": "uuid",
  "status": "BLOCKED"
}

Errors:

- 400: Slot has an appointment (cannot block)
- 400: Invalid status value
- 404: Slot not found

---

## POST /api/schedule/vets/{vet_id}/block-remaining/

Receptionist only.

Blocks the remaining available slots for a vet on a specific date. Skips booked slots and slots that have already started (clinic timezone), so "rest of today" never touches passed slots.

Query params:

- date (required): YYYY-MM-DD

Response (200):

{
  "blocked": 12,
  "skipped_booked": 3,
  "skipped_passed": 2
}

---

## GET /api/available-slots/

Receptionist only.

Returns available slots for a specific vet on a specific date.

Query params:

- vet_id (required): UUID
- date (required): YYYY-MM-DD

Response (200): Array of VetSlot objects with status = AVAILABLE

---

## GET /api/vets/

Receptionist only.

Returns veterinarians working on a specific date.

Query params:

- date (required): YYYY-MM-DD

Response (200): Array of { stf_id, full_name, email }

---

# 7. Consultation Endpoints

Owner read-only GETs and the veterinarian write flow are implemented.
Clinic-staff scoping is not yet implemented.

## GET /api/consultations/

Requires authentication.

Owner: Returns consultations for own pets (read-only).
Clinic staff: Returns consultations at their clinic.

Query params:

- pet_id (optional): filter by pet. Foreign or unknown pet returns an empty
  list; invalid UUID returns 400.

Response (200): Array of { id, appointment_id, screening_id, pet_id, pet_name, veterinarian,
chief_complaint, subjective, objective, assessment, plan, diagnosis,
specific_disease, prescription_id, treatment, notes, follow_up_required,
follow_up_target_date, follow_up_appointment, created_at }

`specific_disease` is `null` when no specific disease/subtype is recorded.
`prescription_id` is the linked prescription UUID when one exists, otherwise
`null`. A consultation has at most one prescription.
`screening_id` is the visit's screening UUID, resolved through its appointment,
or `null` if none is linked. A different pet's screening is never returned.
The owner app uses it for **View Screening**. This is a read-only link and does
not depend on prediction/diagnosis agreement or screening comparison metadata.
`follow_up_required` defaults to `false`; `follow_up_target_date` is `null`
when no follow-up is requested. `follow_up_appointment` is `null` until a
non-deleted follow-up appointment exists; otherwise it contains its `id`,
`status`, `scheduled_at`, and `consultation_id`. `consultation_id` is returned
only after the follow-up appointment is completed and has a consultation.

---

## GET /api/consultations/{id}/

Requires authentication.

Response (200): Consultation object as above. Returns 404 for consultations
that do not belong to the requesting owner.

---

## POST /api/consultations/

Requires authentication. Veterinarian only.

Creates the consultation for an appointment that is assigned to the
requesting veterinarian and has been started (`apt_status = IN_PROGRESS`).

Request body:

- appointment_id (required): UUID
- chief_complaint (optional): string
- objective (optional): string
- diagnosis (required): non-empty string (a seeded skin disease, or a
  free-text disease name when the UI "Other" option is used)
- specific_disease (optional): string, a more specific disease/subtype for the
  diagnosis (stored as null when blank)
- notes (optional): string
- follow_up_required (optional): boolean, defaults to `false`
- follow_up_target_date (optional): date (`YYYY-MM-DD`), required when
  `follow_up_required` is `true`; must be after the appointment date and cannot
  be in the past (Asia/Manila). Stored as `null` when follow-up is not
  requested.

Responses:

- 201: Consultation object as above
- 400: blank diagnosis, invalid or missing follow-up date, or the caller has no
  staff profile
- 403: appointment belongs to another veterinarian, or caller is not a
  veterinarian
- 404: unknown appointment
- 409: appointment is not `IN_PROGRESS`, or a consultation already exists

When `follow_up_required` is `true`, the recommendation is stored on the
consultation, but no appointment is created yet. When the source appointment is
marked `COMPLETED`, the system creates one linked `FOLLOW_UP` appointment in
`REVIEW` status for the same pet, clinic, and veterinarian. Its initial
`apt_scheduled_at` is the preferred date at midnight Asia/Manila; the
receptionist replaces it with an actual slot time.

Diagnosis date is not stored on the consultation; the appointment's
`apt_checked_in_at` records when the patient arrived.

---

## PUT /api/consultations/{id}/

Requires authentication. Veterinarian only.

Replaces the consultation fields while the appointment is still
`IN_PROGRESS`. The record becomes read-only once the appointment leaves
`IN_PROGRESS`.

Request body: same fields as POST, except `appointment_id`.

Omitted follow-up fields keep their stored values. Setting
`follow_up_required` to `false` clears `follow_up_target_date`.

The recommendation is stored on the consultation while the source appointment
is `IN_PROGRESS`; no follow-up appointment exists until the source appointment
is marked `COMPLETED`. Completing the source appointment makes the consultation
read-only, so any later update returns `409`.

Responses:

- 200: Consultation object as above
- 400: blank diagnosis, invalid or missing follow-up date, or the caller has no
  staff profile
- 403: consultation belongs to another veterinarian, or caller is not a
  veterinarian
- 404: unknown consultation
- 409: appointment is not `IN_PROGRESS`

---

# 7. Prescription Endpoints

Owner read-only GETs and the veterinarian write flow are implemented.
Clinic-staff scoping is not yet implemented.

## GET /api/prescriptions/

Requires authentication.

Owner: Returns prescriptions for own pets (read-only).
Clinic staff: Returns prescriptions at their clinic.

Query params:

- pet_id (optional): filter by pet. Foreign or unknown pet returns an empty
  list; invalid UUID returns 400.

Response (200): Array of { id, consultation_id, pet_id, pet_name, pet_breed,
pet_sex, pet_birth_date, pet_weight, pet_color, owner_name, veterinarian,
vet_license_number, clinic_name, clinic_address, clinic_phone, instructions,
items, created_at } where items is an array of
{ id, medicine_name, generic_name, dosage, frequency, duration, route,
quantity, notes }

The pet, owner, clinic, and veterinarian-license fields are read-only and
support the owner mobile prescription PDF, which mirrors the veterinarian web
printable document. They are resolved through the prescription's consultation
and appointment, so the owner can only receive values for their own pets.

---

## GET /api/prescriptions/{id}/

Requires authentication.

Response (200): Prescription object as above. Returns 404 for prescriptions
that do not belong to the requesting owner.

---

## POST /api/prescriptions/

Requires authentication. Veterinarian only.

Creates the prescription for a consultation whose appointment is assigned to
the requesting veterinarian and is `IN_PROGRESS`. A consultation has at most
one prescription; when one already exists it is updated and its medication
items are replaced. Multiple medications are stored as items on that single
prescription.

Request body:

- consultation_id (required): UUID
- instructions (optional): string
- items (required): array with at least one entry
  - medicine_name (required)
  - generic_name (optional)
  - dosage (required)
  - frequency (required)
  - duration (required)
  - route (required): ORAL | TOPICAL | INJECTION | EAR | EYE | OTHER
  - quantity (required): positive integer
  - notes (optional): string

Responses:

- 201: prescription created; 200: existing prescription updated
- 400: empty items, invalid route, missing required item field, or the
  caller has no staff profile
- 403: consultation belongs to another veterinarian, or caller is not a
  veterinarian
- 404: unknown consultation
- 409: appointment is not `IN_PROGRESS`

---

# 8. Vaccination Endpoints

Owner read and write flow (list, detail, create, update, delete) is
implemented. Clinic-staff scoping and the veterinarian write flow are not yet
implemented.

## GET /api/vaccinations/

Requires authentication.

Owner: Returns vaccinations for own pets.
Clinic staff: Returns vaccinations at their clinic.

Query params:

- pet_id (optional): filter by pet. Foreign or unknown pet returns an empty
  list; invalid UUID returns 400.

Response (200): Array of { id, consultation_id, pet_id, pet_name, veterinarian,
name, brand, batch_no, series_id, dose, route, date_given, next_due, notes,
source, created_at, is_latest_in_series }, ordered by date_given descending.

- source is "VET" (veterinarian-issued) or "OWNER" (owner-reported).
- veterinarian is the linked staff veterinarian on clinic records, or the
  optional owner-entered free-text name on owner-reported records. Consultation
  ID is null for owner-reported records.
- `series_id` groups doses for one pet. `is_latest_in_series` identifies the
  newest dose; due status is based only on that dose. Older doses remain in
  history but no longer contribute an overdue status after a newer dose is
  recorded.

---

## GET /api/vaccinations/{id}/

Requires authentication.

Response (200): Vaccination object as above. Returns 404 for vaccinations
that do not belong to the requesting owner.

---

## POST /api/vaccinations/

Requires authentication. Owner role only (staff receive 403).

Creates an owner-reported vaccination record (source=OWNER) for one of the
owner's active pets. The record is not tied to a consultation or veterinarian.

Request:

{
  "pet_id": "uuid",
  "name": "Rabies",
  "brand": "Nobivac (optional)",
  "batch_no": "LOT-123 (optional)",
  "veterinarian": "Dr. Example (optional)",
  "series_id": "uuid (optional; use to record another dose in an existing series)",
  "date_given": "2026-09-30",
  "next_due": "2027-09-30 (optional)"
}

Dose, route, and notes are accepted as optional legacy fields but are not
collected by the current owner app. If `series_id` is omitted, a normalized
same-pet vaccine-name match reuses the existing series; otherwise a new series
is created. A supplied series must already belong to the selected pet.

Validation errors (400): missing required fields, date_given in the future,
next_due before date_given, or a series that does not belong to the selected pet.
The new dose date cannot precede the latest recorded dose in the selected series.
Unknown or foreign pet returns 404.

Response (201): Vaccination object as above.

---

## PUT /api/vaccinations/{id}/

Requires authentication. Owner role only.

Updates an owner-reported record. All required fields must be provided (full
update). Vet-issued records (source=VET) return 403. Foreign records return
404. Validation matches POST.

Response (200): Updated vaccination object.

---

## DELETE /api/vaccinations/{id}/

Requires authentication. Owner role only.

Deletes an owner-reported record. Vet-issued records return 403. Foreign
records return 404. Deletions are recorded in the audit log.

Response (204).

---

# 9. AI Screening Endpoints

Owner screening endpoints are implemented under `/api/owner/screenings/`.
The generic staff-facing routes below remain the spec for a future release.

All screenings are created from **on-device AI results** (`source: "DEVICE"`).
Server-side mock screenings no longer exist; older `MOCK` rows were deleted
by migration `ai_screenings.0003`.

A screening session uses 1 photo (legacy single-image flow) or 3–5 photos
(multi-image flow). Exactly 2 photos is never a valid session size: the
create endpoint returns `400`, and more than 5 photos (`MAX_SCREENING_IMAGES =
5`) also returns `400`. The mobile app prepares one 512 px JPEG per photo and
first sends each photo — one call per photo — to the Anthropic image-validation
gate. Only when Claude marks a photo suitable and eligible with a visible
abnormality does that photo run through the on-device EfficientNetB0 classifier;
a photo whose inference later
fails is marked Invalid and blocks the run until it is removed or replaced. A
run requires at least 3 Valid photos (`MIN_VALID_IMAGES = 3`).

Every Valid photo produces one complete 5-class score vector (percent,
0–100, 2 dp). The consolidated result is the arithmetic mean of those complete
vectors, `S(c) = (1/N) * sum over the N valid photos` — the denominator is the
actual number of valid photos — with Top-1/Top-3 ranked from the mean vector.
There is no majority voting, no averaging of Top-1 labels, and no fusion with
Claude: the classifier and Claude review remain independent (agreement is not
confirmation). The two results are stored separately and are never averaged
into a combined probability. One run creates exactly one screening record with
one consolidated prediction/confidence and one care-guidelines card.

The `prediction` and `confidence` fields are the raw on-device classifier
output — the sole primary result. The questionnaire's display-ready answer rows
are sent in the optional `symptom_answers` field (JSON array of at most 12
`{question, answer}` rows, each string at most 300 characters) and stored only
as supplementary display context; no other questionnaire state is ever part of
a request or stored field, and `symptom_answers` can never influence the AI
outputs.

Owner write endpoints are rate limited (`VISION_ANALYSIS_THROTTLE_RATE`,
`SCREENING_CREATE_THROTTLE_RATE`). The vision-analysis endpoint accepts
exactly ONE photo per call, and the mobile app calls it once per added photo,
so a screening session uses up to 5 vision calls; deployments should set
`VISION_ANALYSIS_THROTTLE_RATE=50/hour` in the backend `.env` so a session is
not cut off mid-run (the `settings.py` default stays `10/hour`). Image uploads
are capped by `SCREENING_IMAGE_MAX_BYTES` and validated by MIME type, file
signature, and pixel count.

## GET /api/owner/screenings/

Requires authentication (Owner role).

Returns screenings for the owner's pets, newest first.

Query parameters:

- pet_id (optional uuid filter; must belong to the owner, otherwise 404)
- page, page_size

Response:

{
  "total": 1,
  "page": 1,
  "page_size": 20,
  "total_pages": 1,
  "results": [
    {
      "ais_id": "uuid",
      "pet_id": "uuid",
      "pet_name": "Rex",
      "disease": "Fungal",
      "disease_code": "FUNGAL",
      "ais_confidence": "87.40",
      "ais_model_version": "2.0.0",
      "ais_inference_time_ms": 412,
      "ais_device": "android",
      "ais_status": "PENDING_REVIEW",
      "ais_source": "DEVICE",
      "ais_is_correct": null,
      "ais_created_at": "...",
      "is_booked": false,
      "is_consulted": false,
      "linked_consultations": [
        { "kind": "ORIGINAL", "id": "...", "created_at": "...", "veterinarian": "..." }
      ],
      "symptom_answers": [
        { "question": "Where is the affected area?", "answer": "Back, Ears" }
      ],
      "image": {
        "url": "https://.../screening.jpg",
        "content_type": "image/jpeg",
        "size_bytes": 48123,
        "sha256": "hex digest",
        "created_at": "..."
      },
      "claude": {
        "status": "OK",
        "model": "claude-sonnet-4-6",
        "result": {
          "image_suitability": "SUITABLE",
          "screening_eligibility": "ELIGIBLE",
          "screening_message": "Dog detected and affected skin area is sufficiently visible.",
          "dog_present": true,
          "skin_area_visible": true,
          "subject_scale": "MID_RANGE",
          "lesion_visibility": "CLEAR",
          "abnormality_visible": true,
          "visible_features": ["Red patches", "Thinning hair around the muzzle"],
          "image_quality": { "adequate": true, "observations": ["..."] },
          "condition_assessment": {
            "closest_match": "FUNGAL",
            "other_possibilities": ["BACTERIAL"],
            "unclear": false,
            "rationale": "..."
          },
          "vet_recommendation": "..."
        },
        "analyzed_at": "...",
        "latency_ms": 2400,
        "usage": { "input_tokens": 1500, "output_tokens": 420 }
      },
      "cross_analysis": {
        "status": "COMPATIBLE",
        "summary": "Both analyses pointed to Fungal. This agreement does not confirm a diagnosis; a veterinarian should examine the skin."
      }
    }
  ]
}

Each result also carries the multi-image session fields: `images` (every
stored photo: `url`, `content_type`, `size_bytes`, `sha256`, `created_at`,
`scores`), `aggregated_scores` (the stored mean vector), `image_count`, and
`valid_image_count`. `image` is the cover photo (slot 0). The aggregate and
count fields are `null` for legacy single-image or image-less screenings.

`ais_is_correct` is `null` until a consultation with a diagnosis is saved for
the linked appointment; it then becomes `true`/`false` (see verdict rules
below).

`is_booked` is `true` while a live, non-cancelled appointment was booked from the
screening; cancelling or soft-deleting that appointment returns it to `false`.
A deleted appointment is hidden everywhere else in the app, so a scan it used no
longer reads as booked and can be booked again.

`is_consulted` is `true` once the visit booked from the screening is completed
and has a recorded consultation. A consultation drafted while the appointment is
still in progress, a cancelled appointment, and a deleted appointment all keep it
`false`. The owner app shows a **Consulted** pill when it is `true`, otherwise
**Booked** while `is_booked`.

`linked_consultations` contains at most two `{ kind, id, created_at, veterinarian }`
summaries of the visits linked to this screening for the same pet, on non-deleted
appointments. `kind` is `ORIGINAL` for the earliest visit — the one the scan was
first used for — and `FOLLOW_UP` for a follow-up visit that reused the same scan.
A follow-up is only linked once its appointment is `COMPLETED`, so an unfinished
follow-up is never exposed. Entries are ordered original first, then follow-up.
The list is empty when no consultation exists (booking alone does not count). The
owner app labels the links **View Consultation** and **View Follow-up
Consultation**. No medical record or AI output is modified when following a link.
The scan's `con_id` is comparison metadata and is not used as the full visit
history because later follow-up comparisons may replace it.

`symptom_answers` is the stored questionnaire summary, returned as display
context only. It is `null` when the screening was saved without answers or
predates the column; stored rows never influence prediction, confidence,
review, or booking.

`cross_analysis` is deterministic audit data computed at save time from the
two independent outputs. The mobile app no longer renders it (the API field is
retained for backward compatibility, audit, and future tooling); agreement is
never treated as confirmation.

Historical image-less screenings return `image: null`, `claude.status:
"NOT_REQUESTED"`, and `cross_analysis.status: "INSUFFICIENT_EVIDENCE"`.

---

## GET /api/owner/screenings/{id}/

Requires authentication (Owner role). Returns the same screening object as a
list item, including `linked_consultations`, looked up directly by screening ID.
This supports older scans that are not in the first page of history.

- 200: the owner's screening.
- 404: unknown screening or screening belonging to a different owner.
- 401/403: unauthenticated or not an owner.
- 400: the authenticated owner has no owner profile.

Read-only: update and delete methods are not supported.

---

## POST /api/owner/screenings/

Requires authentication (Owner role). Pet must belong to the owner and be active (404 otherwise).

Creates one screening from an on-device inference result. The current flow uses
`multipart/form-data`; a legacy JSON request without an image is still accepted
for backward compatibility.

Multipart fields:

| Field | Required | Notes |
|-------|----------|-------|
| `pet_id` | yes | Must belong to the owner |
| `source` | yes | `DEVICE` only |
| `prediction` | yes | Disease code or name, resolved against DISEASE |
| `confidence` | yes | Number 0-100 |
| `model_version` | yes | On-device model version |
| `inference_time_ms` | no | Integer |
| `device` | no | e.g. `android`, `ios` |
| `image` | yes for validated screening | Repeated once per Valid photo (1 = legacy flow, 3-5 = multi-image flow). The first Valid photo (slot 0) is the cover |
| `claude_token` | yes with a single image | Signed token from the vision-analysis endpoint (legacy single-photo flow) |
| `claude_tokens` | yes for multi-image | JSON array aligned with the `image` files — one signed token per photo |
| `image_scores` | yes for multi-image | JSON array of 5-number percent vectors (0-100), one per uploaded photo |
| `aggregated_scores` | yes for multi-image | 5 numbers (mean vector, class order); the server recomputes the mean from `image_scores` and rejects a mismatch > 0.5 |
| `image_count` | no for multi-image | Photos in the session when the run started; must be at least the uploaded photo count |
| `valid_image_count` | yes for multi-image | Photos actually analyzed; must equal the uploaded photo count |
| `symptom_answers` | no | JSON string of an array of up to 12 `{"question","answer"}` rows (each string ≤ 300 chars). Display-only; multipart sends the JSON string, plain JSON requests may send the array itself |

Rules:

- The `image` field is repeated once per photo: 1 photo (legacy single-image
  flow) or 3-5 photos (multi-image flow). Exactly 2 photos returns `400`
  ("Provide either 1 photo or 3-5 photos for a screening."); more than 5
  photos (`MAX_SCREENING_IMAGES = 5`) returns `400`. Unexpected field names
  return `400`.
- `symptom_answers` must be a list of at most 12 objects with exactly the
  `question` and `answer` keys, both strings of at most 300 characters.
  Anything else (non-list, extra keys, non-string or oversized values, or
  malformed JSON in multipart) returns `400` with a field-level error. The
  stored rows are supplementary display data and can never modify the
  persisted prediction, confidence, status, review outputs, or booking.
- Every uploaded photo must be a valid JPEG, PNG, or WebP whose declared MIME
  type matches its decoded format. Empty, oversized, or invalid files return
  `400`.
- Every uploaded photo requires a signed validation token. In a multi-image
  request, `claude_tokens` must contain exactly one token per uploaded file
  (array length equals the file count), and each token's image SHA-256 must
  match its photo. Invalid, expired, or mismatched tokens return `400`.
- Each token must represent a completed `OK` review with
  `image_suitability: "SUITABLE"`, `screening_eligibility: "ELIGIBLE"`,
  `abnormality_visible: true`, `subject_scale` in `CLOSE_UP` or `MID_RANGE`,
  and `lesion_visibility: "CLEAR"`. One failed or non-eligible token rejects
  the whole request with `400`; no classifier result is saved.
- For multi-image requests, `image_scores` must contain one 5-number vector
  per uploaded photo and `valid_image_count` must equal the uploaded photo
  count; `aggregated_scores` must match the server-recomputed mean of
  `image_scores` within 0.5 per class. Violations return `400`.
- Each image is stored after the screening row is created. If storage fails,
  the row is rolled back and `502` is returned.
- Reusing a token with a different image or user is rejected.
- A legacy JSON request without an image remains accepted for backward
  compatibility and creates a screening with `claude.status:
  "NOT_REQUESTED"`.

Response `201` with the screening object (see GET above). The response keeps
the existing `image` object (the cover photo) and adds:

- `images` — every stored photo of the session: `url`, `content_type`,
  `size_bytes`, `sha256`, `created_at`, and `scores` (that photo's 5-number
  percent vector)
- `aggregated_scores` — the stored mean vector (5 numbers, class order;
  `null` for legacy single-image/image-less screenings)
- `image_count` — photos in the session when the run started
- `valid_image_count` — photos actually analyzed (always equals the number of
  uploaded files in a multi-image request)

Business rules:

- Only veterinarians may later change `ais_status` (vet review UI is future work).
- AI predictions and both review outputs are immutable after creation.
- When a consultation for the linked appointment is saved with a diagnosis,
  the backend compares it (normalized substring match of the disease name in
  the diagnosis) and stores `ais_is_correct`, `ais_compared_diagnosis`,
  `ais_compared_at`, plus the `con_id` link, for ML training/retraining sets.

---

## POST /api/owner/screenings/vision-analysis/

Requires authentication (Owner role). Runs the Anthropic image-validation gate
before any on-device screening. Nothing is persisted.

This endpoint is unchanged for multi-image sessions: it accepts exactly ONE
photo per call. The mobile app calls it once per photo as each photo is added
to the slot grid, so a screening session uses up to 5 vision calls; each call
returns its own signed token bound to the owner and that photo's SHA-256.
Deployments should therefore set `VISION_ANALYSIS_THROTTLE_RATE=50/hour` in
the backend `.env` (the `settings.py` default stays `10/hour`) so a session is
not cut off mid-run.

Request (`multipart/form-data`):

| Field | Required | Notes |
|-------|----------|-------|
| `image` | yes | Exactly ONE JPEG, PNG, or WebP per call |

Response `200`:

{
  "status": "OK",
  "model": "claude-sonnet-4-6",
  "analyzed_at": "...",
  "latency_ms": 2400,
  "usage": { "input_tokens": 1500, "output_tokens": 420 },
  "result": {
    "image_suitability": "POOR_QUALITY",
    "screening_eligibility": "NOT_ELIGIBLE",
    "screening_message": "The image is too blurry or dark. Please take another photo with better lighting and focus.",
    "dog_present": true,
    "skin_area_visible": true,
    "subject_scale": "MID_RANGE",
    "lesion_visibility": "SUBTLE",
    "abnormality_visible": true,
    "visible_features": ["The image is blurred"],
    "image_quality": { "adequate": false, "observations": ["..."] },
    "condition_assessment": {
      "closest_match": "UNCLEAR",
      "other_possibilities": [],
      "unclear": true,
      "rationale": "..."
    },
    "vet_recommendation": "..."
  },
  "detail": "Image review completed.",
  "token": "signed-token"
}

`image_suitability` values:

- `SUITABLE` (a dog is present with a sufficiently visible skin/fur area, the
  subject is not `FAR_AWAY`, `lesion_visibility` is `CLEAR`, a visible
  abnormality is clearly present, and the photo is clear enough to assess a
  supported canine skin disease)
- `POOR_QUALITY` (the image is too blurry or dark; the owner app shows the
  universal photo precaution message)
- `NOT_DOG_SKIN` (no dog detected in the photo; the owner app shows the
  universal photo precaution message)
- `SKIN_NOT_VISIBLE` (the dog is too far away or the affected skin area is
  not clearly visible; the owner app shows the universal photo precaution
  message)
- `NO_VISIBLE_LESIONS` (canine skin is visible and appears normal; kept
  distinct internally from the other rejection statuses; the owner app shows
  the universal photo precaution message)
- `WOUND_OR_INJURY` (more consistent with a wound or injury, never as healthy
  skin; the owner app shows the universal photo precaution message)
- `UNCERTAIN` (cannot be confidently assessed; the owner app shows the
  universal photo precaution message)

`subject_scale` values:

- `CLOSE_UP` (the affected skin area fills most of the frame)
- `MID_RANGE` (the dog and affected area are clearly visible at a reasonable
  distance)
- `FAR_AWAY` (the dog or affected area is small in the overall frame,
  surrounded by a large border/background, or too distant for reliable
  fine-detail assessment). `FAR_AWAY` is never eligible: `SUITABLE` and
  `NO_VISIBLE_LESIONS` results are downgraded to `SKIN_NOT_VISIBLE` /
  `NOT_ELIGIBLE`.

`lesion_visibility` values:

- `NONE` — normal skin or normal anatomy only: diffuse pink skin under
  thin white/light fur, nipples and areolae (including a circular or oval
  raised pink, tan, or brown structure and its surrounding ring), skin folds,
  normal pigment spots, grooming marks, shadows, a pinpoint red or brown dot,
  flea dirt, a small nick, one tiny scab, yellowish/greenish fur staining,
  saliva staining, or scattered pinpoints without surrounding change.
- `SUBTLE` — possible mild redness or one small nonspecific mark without a
  clear lesion pattern; never screenable.
- `CLEAR` — a distinct, clearly demarcated lesion that is obvious at a glance
  and has surrounding change, such as a patch of erythema with scaling or
  crusting, a raised plaque, a pustule, an ulcer, or an area of hair loss.
  A nipple/areola, fur staining, scattered pinpoints, diffuse discoloration,
  or mild pinkness is never `CLEAR`. `SUITABLE` requires `CLEAR`; `NONE` and
  `SUBTLE` are never eligible and downgrade a `SUITABLE` claim to
  `NO_VISIBLE_LESIONS` / `NOT_ELIGIBLE`.

The server still returns an internal `screening_message` for diagnostics and
telemetry, but the owner app does not render per-status rejection copy. Every
non-`SUITABLE` result shows the one universal precaution message; operational
failures (timeouts, rate limits, provider errors, incomplete responses) keep
their diagnostic `detail`.

`abnormality_visible` is a visible-finding fact only; it is not a disease
diagnosis and never confirms a condition. `subject_scale` is a framing fact
only and `lesion_visibility` is a lesion-clarity fact only; neither identifies
a disease.

The review is a fail-closed gate: the backend cross-checks the structured
`dog_present`, `skin_area_visible`, `subject_scale`, `lesion_visibility`, and
`abnormality_visible` facts against the claimed suitability and downgrades any
inconsistent `SUITABLE` result (`dog_present: false` → `NOT_DOG_SKIN`,
`skin_area_visible: false` → `SKIN_NOT_VISIBLE`, `subject_scale: FAR_AWAY` →
`SKIN_NOT_VISIBLE`, `lesion_visibility: NONE/SUBTLE` →
`NO_VISIBLE_LESIONS`, `abnormality_visible: false` → `NO_VISIBLE_LESIONS`, all
`NOT_ELIGIBLE`). A `FAR_AWAY` result that claims `NO_VISIBLE_LESIONS` is also
downgraded to `SKIN_NOT_VISIBLE`. A response missing any of these facts, or
carrying a non-boolean/non-enum value, is rejected as
`MALFORMED_RESPONSE`. Every failure status (`NOT_CONFIGURED`, `TIMEOUT`,
`RATE_LIMITED`, `QUOTA_EXHAUSTED`, `MALFORMED_RESPONSE`, `PROVIDER_ERROR`)
marks the photo invalid in the mobile app — a photo is never auto-Valid
without a `SUITABLE` + `ELIGIBLE` review that reports a visible abnormality,
a non-`FAR_AWAY` subject scale, and a `CLEAR` lesion.

Only `SUITABLE` may pair with `screening_eligibility: "ELIGIBLE"`. Every other
suitability value is `NOT_ELIGIBLE`; the mobile app must not run the classifier
and the final create endpoint requires `SUITABLE` + `ELIGIBLE` +
`abnormality_visible: true` + `subject_scale` in `CLOSE_UP` or `MID_RANGE` +
`lesion_visibility: "CLEAR"`.

Status values:

- `OK`
- `NOT_CONFIGURED` (missing `ANTHROPIC_API_KEY` — the key was never set on the server)
- `TIMEOUT`
- `RATE_LIMITED`
- `QUOTA_EXHAUSTED`
- `MALFORMED_RESPONSE`
- `PROVIDER_ERROR` (Anthropic unavailable/transport failure, or the configured
  key was rejected with HTTP 401/403 — in that case `detail` explicitly says
  the server's API key was rejected, never that review is "not configured")

A failed review still returns a signed token, but the final create endpoint
rejects it. The mobile app shows a retry/error message and does not run the
classifier. The token expires after `SCREENING_CLAUDE_TOKEN_MAX_AGE` seconds
and is bound to the owner and the image SHA-256.

Claude findings are non-diagnostic: no confidence percentages, certainty
claims, or treatment plans. Claude must not force a disease category for a
healthy-looking, wounded, unsuitable, or ambiguous image. The endpoint never
logs the API key or image bytes.

---

## GET /api/screenings/stats/

Requires authentication (Clinic Admin). Clinic is resolved from the
authenticated staff profile; other roles get 403.

Screenings are scoped to pets that are clinic patients under the canonical
patient rule: at least one non-deleted appointment at the authenticated
admin's clinic whose status is neither CANCELLED nor NO_SHOW (the same rule
as the Patients directory). Pets whose only appointments here were cancelled
or no-shows are excluded, and each screening is counted exactly once
regardless of how many appointments its pet has. A pet treated at multiple
clinics therefore appears in each clinic's stats.

Optional query parameters `date_from` and `date_to` (`YYYY-MM-DD`) restrict
`screenings_by_disease` to screenings created within that inclusive range,
resolved in the clinic's local days (a screening at 00:30 clinic time belongs to
that day). Either parameter may be sent alone to bound only that side. With no
date parameters the response is all-time (previous behavior, unchanged).
Malformed dates or `date_from` after `date_to` return `400` with
`{"detail": "...", "code": "VALIDATION_ERROR"}`.

`screenings_pending_review` is derived, not read from `ais_status`: it counts
screenings whose `ais_status` is `PENDING_REVIEW` **and** `ais_compared_at` is
null. The status field is not transitioned after comparison in production, so
reviewed screenings are identified by `ais_compared_at` (the appointment detail
page uses the same rule). Pending review is a work queue and is therefore never
windowed: it always counts all screenings regardless of the date parameters.
`screenings_by_disease` counts all screenings in the requested window, reviewed
or not.

Response `200`:

{
  "screenings_pending_review": 3,
  "screenings_by_disease": [
    { "label": "Mange", "value": 12 },
    { "label": "Ringworm", "value": 7 }
  ]
}

---

## GET /api/screenings/  (spec only, not implemented)

Requires authentication.

Owner: Returns screenings for own pets (read-only).
Clinic staff: Returns screenings at their clinic.

---

## POST /api/screenings/  (spec only, not implemented)

Requires authentication. Owner or veterinarian.

Owner: Uploads screening result for own pet.
Veterinarian: Uploads screening result during consultation.

Request (multipart/form-data):

{
  "pet_id": "uuid",
  "image": "file",
  "prediction": "string",
  "confidence": "decimal",
  "top_predictions": "json (optional)",
  "model_version": "string",
  "inference_time_ms": "integer (optional)"
}

---

## GET /api/screenings/{id}/  (spec only, not implemented)

Requires authentication.

---

# 9A. Clinic Profile Endpoints (Clinic Admin)

Requires authentication. Clinic Admin (own clinic) or Super Admin.

## GET /api/clinic/profile/

Returns the clinic profile: name, address, contact details, and logo URL.

## PUT /api/clinic/profile/

Updates the clinic profile. Accepts the same fields as the response.

## POST /api/clinic/logo/

Multipart upload for the clinic logo (`logo` field). Replaces the existing logo.

## GET /api/clinic/settings/

Returns `appointment_duration`, `max_appointments_per_day`,
`allow_owner_booking`, and `timezone` (IANA name). `opening_time` and
`closing_time` are no longer part of this response; per-day hours live in
`/api/clinic/operating-hours/`.

## PUT /api/clinic/settings/

Updates clinic settings. `timezone` must be a valid IANA timezone (validated
with `zoneinfo`), for example `Asia/Manila`. Sending the removed
`opening_time` or `closing_time` fields returns `400` with a message pointing to
`/api/clinic/operating-hours/`.

Changing `timezone` does not shift existing slots or appointments; it changes
how clinic-local days/times are interpreted and displayed from then on.

## GET /api/clinic/operating-hours/

Returns the seven weekday rows ordered Monday to Sunday:

```json
{
  "results": [
    {
      "day_of_week": "MON",
      "day_index": 0,
      "is_closed": false,
      "opening_time": "09:00",
      "closing_time": "17:00"
    }
  ]
}
```

## PUT /api/clinic/operating-hours/

Replaces all seven weekday rows. Each row uses the shape above. Times are
required for open days; closed days may send `null`. At least one day must be
open, otherwise the API returns `400`
`{ "detail": "At least one day must be open." }`. For open days, closing time
must be after opening time.

These per-day rows are the single source of truth for slot generation and
booking validation. Slots are not generated on closed days, and bookings must
fall within the selected day's opening/closing times.

---

# 10. Clinic Endpoints (Super Admin)

Clinic responses include the read-only `latitude` and `longitude` fields. They
are resolved from `address` by the backend and are not writable. Creating a
clinic with an address or changing that address triggers a best-effort
geocoding lookup; a lookup failure leaves both fields `null` and does not block
the clinic write.

## GET /api/clinics/

Super Admin only.

## POST /api/clinics/

Super Admin only.

## GET /api/clinics/{id}/

Super Admin or clinic staff of that clinic.

## PUT /api/clinics/{id}/

Super Admin only.

---

# 10A. Super Admin Endpoints

All endpoints below are Super Admin only (`IsSuperAdmin`). Every write is
audit-logged. Medical records are never writable through these endpoints — the
per-clinic drill-down listings are strictly read-only.

## GET /api/super-admin/analytics/overview/

Platform-wide aggregates: clinics by status, users by role, owners, pets,
appointments by status, consultations, prescriptions, vaccinations, AI
screenings, payments (paid amount/count), and 12-month zero-filled growth
series for clinics, users, pets, and appointments.

## GET /api/super-admin/clinics/{id}/overview/

Single-clinic aggregates: staff breakdown by position and activity, owners,
pets, appointments by status and this-month count, consultations,
prescriptions, vaccinations, screenings, and payments. Returns `404` for
unknown or soft-deleted clinics.

## GET /api/super-admin/admins/

Cross-clinic listing of every Clinic Admin account.

Query params: `clinic_id`, `search` (name, email, or clinic name), `status`
(`ACTIVE` | `PENDING` | `DEACTIVATED`), `page`, `page_size`. Shares the
standard pagination envelope.

## GET /api/super-admin/clinics/{id}/admins/

Clinic Admin accounts for one clinic.

## POST /api/super-admin/clinics/{id}/admins/

Creates an additional Clinic Admin for an existing clinic. Body: `email`,
`first_name`, `last_name`, optional `phone`. Generates a temporary password,
sets `must_change_password`, emails the credentials to the admin, and returns
`temp_password` once (it is never retrievable again). Returns `400` on
duplicate email or invalid phone.

## POST /api/super-admin/admins/{user_id}/{action}/

Actions:

- `resend-credentials` — rotates the password, sets `must_change_password`,
  increments `usr_token_version` (revoking all active sessions), and resends
  the email. Throttled (`admin-credentials`, default `10/hour`).
- `deactivate` — sets `usr_is_active=false` and revokes outstanding tokens.
  Rejects deactivating your own account.
- `activate` — sets `usr_is_active=true`.

Only `CLINIC_ADMIN` targets resolve; anything else returns `404`.

## GET /api/super-admin/clinics/{id}/staff/

Read-only staff listing for one clinic (reuses the staff service). Query
params: `role`, `search`, `status`, `page`, `page_size`.

## GET /api/super-admin/clinics/{id}/owners/

Read-only owner listing scoped to pets seen at that clinic. Query params:
`search`, `page`, `page_size`.

## GET /api/super-admin/clinics/{id}/pets/

Read-only pet listing scoped to appointments at that clinic. Query params:
`search`, `page`, `page_size`.

## GET /api/super-admin/clinics/{id}/appointments/

Read-only appointment listing for one clinic. Query params: `status`,
`page`, `page_size`.

## GET /api/super-admin/audit-logs/

Cross-clinic audit trail. Query params: `clinic_id` (resolves to that
clinic's staff user IDs), `module`, `action`, `search` (description or table
name), `date_from` / `date_to` (`YYYY-MM-DD`, inclusive), `page`,
`page_size`. Shares the standard pagination envelope.

## GET /api/super-admin/owners/

Cross-clinic pet owner directory. Query params: `clinic_id` (owners linked
through pets seen at that clinic), `search` (name or email), `page`,
`page_size`. Shares the standard pagination envelope. Each row includes
`first_name`, `last_name`, `email`, `phone`, `address`, `is_active`,
`pet_count`, `created_at`.

## GET /api/super-admin/owners/{own_id}/

Owner detail with `pets` (active, non-soft-deleted) and the distinct
`clinics` their pets have appointments at. Returns `404` for unknown owners.

## PUT /api/super-admin/owners/{own_id}/

Edits contact info only: `first_name`, `last_name`, optional `phone`,
optional `address`. Email and role are **not** editable — unknown fields
reject with `400`. Audit-logged (`UPDATE`, module `owners`) with old/new
values. Returns the updated detail.

## GET /api/super-admin/vaccinations/

Read-only cross-clinic vaccination listing (medical history is never
writable through Super Admin). Query params: `clinic_id`, `search` (vaccine,
pet, or owner name), `date_from` / `date_to` (`vac_date_given`, inclusive),
`page`, `page_size`. Shares the standard pagination envelope.

## GET /api/super-admin/analytics/accuracy/

Preliminary AI accuracy: on-device classifier predictions vs. the
veterinarian's confirmed diagnosis (`ais_is_correct`, recorded after the
fact by the consultation signal). Never fuses classifier and review outputs;
agreement is not confirmation. Query params: `clinic_id`, `model_version`,
`date_from` / `date_to`. Returns `summary` (total, compared, correct,
incorrect, awaiting comparison, accuracy %), `model_versions`,
`by_model_version`, `by_disease`, `by_clinic`, and a zero-filled monthly
`trend`.

## GET /api/super-admin/analytics/diseases/

Cross-clinic disease distribution. Query params: `clinic_id`, `date_from` /
`date_to`. Returns `totals`, `screenings_by_disease` (structured prediction
with severity), `confirmed_by_disease` (consultation free text grouped
case-insensitively, top 20), `severity_breakdown`, and a monthly `trend`.

## GET /api/super-admin/analytics/consultation-outcomes/

Super Admin only. Paginated, read-only comparison of the on-device AI
prediction with the veterinarian's primary diagnosis. Claude image-review
results are not included. Linked consultations with an image and a saved
comparison are returned. `disease_code` may be `ALLERGIC_DERMATITIS`,
`BACTERIAL`, `FUNGAL`, `HOTSPOT`, `MANGE`, or `OTHER`. `OTHER` includes primary
vet diagnoses outside the five supported classifier classes and appears only
under `not_matched`. Query params: `clinic_id`, `disease_code`, `outcome`
(`matched` or `not_matched`), `date_from` / `date_to` (consultation creation
date), `page`, `page_size`.

## POST /api/super-admin/analytics/consultation-outcomes/

Super Admin only. Downloads a ZIP for the requested `disease_code` and
`outcome`, with screening images and a `manifest.csv` containing consultation
and prediction metadata. Accepts the same clinic/date filters. Exports are
limited to 50 images and 50 MB, and each export is audit-logged.

---

# 11. User Management Endpoints (Clinic Admin)

## GET /api/staff/

Clinic Admin.

Returns staff members within the admin's own clinic.

Responses include `profile_picture` — the staff member's uploaded profile
picture URL (saved through `PUT /api/auth/profile/`), or `null` when no
picture has been uploaded. `GET /api/staff/{staff_id}/` returns the same
field.

Query parameters: `page`, `page_size`, `role`, `search`, `status`, and `sort`.
`sort` accepts `first_name` (default, A→Z) or `-first_name` (Z→A); unknown
values fall back to the default ordering. Ordering happens in SQL before
pagination.

## GET /api/veterinarians/

Clinic Admin.

Returns active veterinarians within the admin's own clinic (used to populate the
Clinic Admin appointments filter dropdown). Staff ids are `stf_id` values.

Query parameters: page, page_size (default page size applies; `page_size=100`
supported).

## POST /api/staff/

Clinic Admin.

Creates staff users (VETERINARIAN, RECEPTIONIST) within the admin's own clinic.

`license_number`, whenever provided, must be exactly 7 digits (e.g. `0123456`);
letters, hyphens, and other lengths are rejected with a validation error. The
rule applies to every staff write path: create, `PATCH /api/staff/{id}/`, and
`POST /api/staff/bulk-upload/`. Veterinarians must also provide a license number
and expiration date, as before.

The `201` response includes `temp_password` exactly once (it is also emailed to
the staff member via the welcome email). It is never returned again — the
`reset-password` and `resend-welcome` actions deliver a new temporary password by
email only.

Related endpoints: `GET /api/staff/stats/`, `GET`/`PATCH /api/staff/{id}/`,
`GET /api/staff/{id}/activity/`, `POST /api/staff/{id}/{action}/`
(activate | deactivate | reset-password | resend-welcome),
`POST /api/staff/bulk-upload/`.

## GET /api/staff/{staff_id}/activity/

Clinic Admin.

Returns the current-month activity counters for one staff member (the
Activity Summary card, which the web app renders only for veterinarians).
`staff_id` is the same id used by `GET /api/staff/{id}/`; staff from another
clinic receive the usual `404`. Non-veterinarian staff return `0` for all
three fields.

The window is the current calendar month in the clinic's local timezone
(`ClinicSettings.cls_timezone`, default `Asia/Manila`): the first of the
month up to, but not including, the first of the next month.

| Field | Definition |
|---|---|
| `appointments_this_month` | Non-deleted appointments assigned to this staff member scheduled inside the window, excluding `CANCELLED` and `NO_SHOW` (the canonical patient rule). |
| `patients_seen_this_month` | Distinct pets with at least one `COMPLETED` appointment from the same filtered set; never greater than `appointments_this_month`. |
| `screenings_reviewed_this_month` | Screenings whose review (`ais_compared_at`) falls inside the window and that are credited to this vet through the consultation recorded at review time (`con_id → Consultation.stf_id`). |

Screening credit rule: a review is only ever recorded through a consultation
on the booking that carries the screening (`record_comparison` writes
`screening.con_id`), and consultations are restricted to the appointment's
veterinarian — so the consultation's vet is the vet who reviewed. A screening
never attached to a booking is never marked reviewed, and a review not linked
to a consultation (`con_id` NULL) is not credited to any vet.

```json
{
  "appointments_this_month": 12,
  "patients_seen_this_month": 8,
  "screenings_reviewed_this_month": 5
}
```

---

# 12. Audit Log Endpoints (Clinic Admin)

## GET /api/audit-logs/

Clinic Admin only.

Returns the clinic's recent administrative activity, filtered to staff, clinic, and cancellation events, newest first.

Query parameters:

- limit (optional): integer, default 10, max 50

Response 200:

[
  {
    "id": "8f1c0a2e-5d4b-4a6c-9e1f-2a3b4c5d6e7f",
    "title": "Staff member deactivated: maria@test.com",
    "subtitle": "by Ada Admin",
    "category": "staff",
    "timestamp": "2026-10-01T00:35:35+08:00"
  }
]

category is one of: staff | clinic | cancellation

---

# 13. General API Rules

All list endpoints support pagination.

Default page size: 20

All responses include:

{
  "success": true|false,
  "data": { ... } or [ ... ],
  "error": null or { "code": "string", "detail": "string" }
}

Error response (non-field errors):

{
  "success": false,
  "data": null,
  "error": {
    "code": "VALIDATION_ERROR",
    "detail": "string",
    "fields": {
      "field_name": ["error message"]
    }
  }
}

HTTP Status Codes:

- 200: Success
- 201: Created
- 204: No Content
- 400: Bad Request
- 401: Unauthorized
- 403: Forbidden
- 404: Not Found
- 409: Conflict
- 422: Unprocessable Entity
- 429: Too Many Requests
- 500: Internal Server Error

---

# 14. Mobile API Integration

The mobile application consumes the same API as the web application.

Mobile-specific endpoints:

- POST /api/auth/register/ (public, owner registration)

Mobile-exclusive features:

- AI screening image upload from device camera/gallery
- Push notification registration

Mobile-accessible endpoints for owners:

- GET /api/consultations/ (read-only)
- GET /api/prescriptions/ (read-only)
- GET /api/vaccinations/ and POST /api/vaccinations/
- PUT /api/vaccinations/{id}/ and DELETE /api/vaccinations/{id}/
  (owner-reported records only, see section 8)

Notification endpoints (in-app notifications, see section 14):

- GET /api/notifications/
- DELETE /api/notifications/ (clear all of the caller's notifications)
- GET /api/notifications/unread-count/
- PATCH /api/notifications/{ntf_id}/read/
- PATCH /api/notifications/read-all/

All other endpoints are shared between web and mobile.

---

# 14. Notification Endpoints

Requires authentication. Allowed roles: Owner, Receptionist, Veterinarian,
Clinic Admin. Users can only read or modify their own notifications
(foreign ids return 404).

Assigned veterinarians receive `APPOINTMENT_CONFIRMED` notifications when an
appointment is confirmed and `CONSULTATION_AVAILABLE` notifications when a
patient checks in. Both reference the appointment through
`ntf_reference_table = "APPOINTMENT"` and `ntf_reference_id`.

`ntf_type` values: APPOINTMENT_CREATED, APPOINTMENT_CONFIRMED, APPOINTMENT_CANCELLED,
APPOINTMENT_RESCHEDULED, APPOINTMENT_REMINDER, CONSULTATION_AVAILABLE,
PRESCRIPTION_AVAILABLE, VACCINATION_REMINDER, AI_SCREENING_COMPLETED,
AI_SCREENING_REVIEWED, PAYMENT_COMPLETED, PAYMENT_EXPIRED, PAYMENT_REFUNDED,
SYSTEM.

`PAYMENT_REFUNDED` is sent to the owner when an appointment cancellation (owner
or receptionist) refunds a `PAID` consultation fee, and its
`ntf_reference_table` is `PAYMENT`.

`VACCINATION_REMINDER` reaches the owner when their pet's latest vaccination
dose per series falls due (within 14 days) or is up to 90 days overdue, in
clinic-local (Asia/Manila) time. Two kinds exist:

- The automatic scan (lazy, when the owner opens the notification list or
  unread count) creates title `Vaccination Due Soon` / `Vaccination Overdue`
  with the recorded-due-date message, deduplicated on owner, type, reference,
  title, and message so each stage is sent exactly once and a Due soon notice
  never blocks the later Overdue one. It is in-app only.
- The receptionist action `POST /api/receptionist/vaccinations/{id}/remind/`
  creates title `Clinic reminder` naming the clinic, deduplicated per
  (vaccination, stage) among clinic-sent reminders, and also emails the same
  text to the owner after the transaction commits. Email failures are logged
  and never fail the request; a failed email is not retried for that stage
  because the in-app notification already exists.

Both reference `ntf_reference_table = "VACCINATION"` with the vaccination id
and may coexist for the same vaccination and stage. No push is sent.

`APPOINTMENT_RESCHEDULED` notifications are sent to the owner when the clinic
moves an appointment. Only the notification for the latest move carries
`reschedule_approval_pending = true`; older notices become informational when a
second reschedule occurs.

Clinic admins receive `SYSTEM` notifications for: vet reschedule/cancel request
submission (neutral body, reason text never included), veterinary license expiry
warnings (T-30 `License Expiring Soon` / T-7 `License Expiring This Week`, active
vets only, absolute dates), staff account activated/deactivated (actor excluded),
and failed staff credentials emails (staff name only — never credentials).

For clinic-admin callers, the list and unread-count endpoints lazily run an
idempotent license-expiry scan first (clinic-local "today", guarded by a clinic
row lock) so warnings are always present when the bell is opened; a scan failure
never fails the request.

## GET /api/notifications/

Query parameters:

- unread_only ("true" to return only unread notifications)
- page, page_size (default 20)

Response:

{
  "total": 3,
  "page": 1,
  "page_size": 20,
  "total_pages": 1,
  "results": [
    {
      "ntf_id": "uuid",
      "ntf_title": "Appointment confirmed",
      "ntf_message": "Your appointment has been confirmed.",
      "ntf_type": "APPOINTMENT_CONFIRMED",
      "ntf_is_read": false,
      "ntf_reference_table": "APPOINTMENT",
      "ntf_reference_id": "uuid or null",
      "ntf_created_at": "...",
      "ntf_read_at": null,
      "pet_name": "Max | null",
      "pet_profile_image": "url | null",
      "appointment_scheduled_at": "... | null",
      "appointment_status": "CONFIRMED | null",
      "reschedule_approval_pending": false
    }
  ]
}

For notifications whose `ntf_reference_table` is `APPOINTMENT` and whose
reference resolves to an appointment, the response also includes the pet's
name, the pet's profile image, the appointment's scheduled time, the current
appointment status, and whether the owner still needs to act on a reschedule.
These fields are `null`/`false` for every other notification type (or when the
referenced appointment no longer exists). `reschedule_approval_pending` is true
only for a future `PENDING`/`CONFIRMED` appointment whose latest reschedule has
not been acknowledged.

## DELETE /api/notifications/

Deletes every notification owned by the caller. Notifications belonging to other
users are never touched.

Response:

{ "detail": "All notifications cleared." }

## GET /api/notifications/unread-count/

Response:

{ "unread_count": 2 }

## PATCH /api/notifications/{ntf_id}/read/

Marks a single notification as read (idempotent; `ntf_read_at` is not overwritten).
Returns the serialized notification. 404 if unknown or owned by another user.

## PATCH /api/notifications/read-all/

Marks all of the caller's unread notifications as read.

Response:

{ "detail": "All notifications marked as read." }

---

# 15. Clinic Admin Reports Endpoints (Web)

All six endpoints are Clinic Admin only, `GET` only (`IsClinicAdminReadOnly`).
Any write method returns `403`; unauthenticated requests return `401`. The
clinic scope always comes from the caller's own staff profile, never from the
request, so one clinic's admin cannot read another clinic's numbers.

Reports are strictly read-only: they never run past-due reconciliation
(BUSINESS_RULES section 23), so a stale PENDING appointment counts as
not-completed until the next dashboard or appointment-list reconciliation.

## Shared query parameters (all optional)

- `date_from`, `date_to` — `YYYY-MM-DD`, clinic-local calendar days.
  Omitting both defaults to the last 30 clinic-local days ending today;
  omitting one end fills only that end.
- `vet_id` — a `stf_id`. Malformed UUID returns `400 {"detail": "Invalid 'vet_id'."}`;
  an id outside the caller's clinic returns
  `400 {"detail": "'vet_id' does not belong to this clinic."}` (no data leak).

Validation errors (all `400` with `{"detail": "..."}`):

- `Invalid 'date_from'; expected YYYY-MM-DD.` (same for `date_to`)
- `'date_from' cannot be after 'date_to'.`
- `'date_from' and 'date_to' must span at most 366 days.`

Comparison period (`previous` in responses) is the equal-length window
immediately before the requested one: Oct 1-8 compares against Sep 23-30,
never against "last month". The Reports UI labels that baseline from the
active range preset, always in day counts because the baseline is
equal-length rather than a calendar period: "vs yesterday" for Today, and
"vs previous N days" for This month / This year / Last 30 days / Custom
(N = the selected window's day count, e.g. "vs previous 13 days" on the
13th of the month) — never "vs previous month/year".

Rate denominators: `completion_rate` and `no_show_rate` use elapsed,
non-cancelled appointments in the window (scheduled time already passed) as
the denominator; `cancellation_rate` uses all appointments in the window.
Rates are rounded to one decimal. An empty denominator yields `0`, never an
error.

## GET /api/reports/summary/

Query parameters: shared parameters above.

Response 200:

```json
{
  "total_appointments": 10,
  "completion_rate": 33.3,
  "no_show_rate": 50.0,
  "cancellation_rate": 40.0,
  "new_patients": 1,
  "previous": {
    "total_appointments": 0,
    "completion_rate": 0.0,
    "no_show_rate": 0.0,
    "cancellation_rate": 0.0,
    "new_patients": 0
  }
}
```

`new_patients` counts pets whose first qualifying (non-cancelled, non-no-show,
non-deleted) appointment at this clinic falls inside the window. It is always
clinic-wide, even when `vet_id` is supplied; the UI labels it "(all vets)"
in that case.

## GET /api/reports/appointments/

Query parameters: shared parameters above.

Response 200:

```json
{
  "series": [
    { "date": "2026-10-20", "count": 4 },
    { "date": "2026-10-21", "count": 2 }
  ],
  "by_status": [
    { "status": "PENDING", "count": 0 },
    { "status": "CONFIRMED", "count": 0 },
    { "status": "CHECKED_IN", "count": 0 },
    { "status": "IN_PROGRESS", "count": 1 },
    { "status": "COMPLETED", "count": 2 },
    { "status": "CANCELLED", "count": 4 },
    { "status": "NO_SHOW", "count": 3 }
  ]
}
```

`series` is zero-filled for every day in the window and bucketed by
clinic-local calendar day. `by_status` always returns all seven statuses
(zero-filled) so the chart legend stays stable between periods.

## GET /api/reports/vet-workload/

Query parameters: shared parameters above.

Response 200:

```json
{
  "results": [
    {
      "vet_id": "01520dfe-3ba0-41a3-a7c0-d5dda3889ebb",
      "vet_name": "Hey Sister",
      "total": 10,
      "completed": 2,
      "no_shows": 3,
      "revenue": "4500.00",
      "avg_per_day": 1.7
    }
  ],
  "days": 6
}
```

`avg_per_day` divides each vet's totals by `days`, the number of clinic
**open days** (`ClinicOperatingHours`, `is_closed = false`) inside the window,
falling back to the calendar-day count when the clinic has no open hours
configured. With `vet_id` supplied the list contains at most that vet.

`revenue` attributes the revenue KPI to the vet through the payment's
appointment: `PAID` payments inside the window grouped by
`PAYMENT.APT_ID → APPOINTMENT.STF_ID`, on `PAY_PAID_AT` (the appointment's
own date is irrelevant). Fixed two-decimal string, `"0.00"` when none.
Payments with no appointment link never appear under any vet — they count
only in the unfiltered revenue KPI — so the rows sum to at most the
clinic-wide `revenue` of `/api/reports/revenue/` for the same window.

## GET /api/reports/screenings/

Query parameters: shared parameters above.

Response 200:

```json
{
  "by_condition": [
    { "disease": "Bacterial", "count": 11 },
    { "disease": "Mange", "count": 11 }
  ],
  "avg_confidence": 82.8,
  "reviewed": 1,
  "pending_review": 36,
  "vet_confirmed": 1,
  "vet_changed": 0
}
```

Scoping notes:

- Clinic scope uses a pet-level semi-join under the canonical patient rule
  (the pet has at least one non-deleted appointment at this clinic whose
  status is neither CANCELLED nor NO_SHOW), so a screening still counts even
  when it was not attached to a booking — but never for pets whose only
  appointments here were cancelled or no-shows. One row per screening
  regardless of how many appointments the pet has.
- With `vet_id` supplied, only screenings referenced by a qualifying
  (non-cancelled, non-no-show) appointment of that vet (in this clinic) are
  counted; unbooked screenings and cancelled bookings drop out. Clinic-wide
  figures include screenings not linked to a booking — the UI shows this
  caveat next to the filter.
- `ais_confidence` is stored as a 0-100 percentage and returned as-is;
  `avg_confidence` is `0.0` when there are no screenings.
- "Reviewed" is derived: `ais_compared_at` is set or the status moved off
  `PENDING_REVIEW`. `vet_confirmed` / `vet_changed` come from
  `ais_is_correct` on reviewed rows (true / false / null = not yet judged).

## GET /api/reports/patients/

Query parameters: shared parameters above.

Response 200:

```json
{
  "total": 42,
  "by_breed": [
    { "breed": "Shih Tzu", "count": 11 },
    { "breed": "Unknown", "count": 4 }
  ],
  "by_sex": [
    { "sex": "MALE", "count": 22 },
    { "sex": "FEMALE", "count": 20 }
  ],
  "age_buckets": [
    { "bucket": "<1 yr", "count": 6 },
    { "bucket": "1–6 yrs", "count": 25 },
    { "bucket": "7+ yrs", "count": 11 },
    { "bucket": "Unknown", "count": 0 }
  ]
}
```

Scoping notes:

- `total` counts distinct pets with at least one qualifying appointment
  (non-deleted, never CANCELLED/NO_SHOW) scheduled inside the window at this
  clinic — the canonical patient rule — restricted to active, non-deleted
  pets. A pet with several visits in the window still counts once.
- `by_sex` always returns both sexes and `age_buckets` all four buckets
  (zero-filled) so the card layout stays stable between periods. Breed rows
  appear only when present, sorted by count (ties broken by name); pets with
  no breed are reported as `Unknown`.
- Age is measured in whole clinic-local years against today: `<1 yr`
  (under 1 year), `1–6 yrs`, `7+ yrs`; pets without `pet_birth_date`
  land in `Unknown`.
- `vet_id` is accepted and validated like every other report but does not
  narrow these demographics (they describe the clinic's patients, not one
  vet's); the UI shows the "(all vets)" caveat next to the filter.

Frontend: `frontend/React/src/features/clinic-admin/reports/` (page route
`/clinic/reports`). Exports are client-side: one multi-section CSV covering
every loaded panel (KPIs, revenue, status breakdown, daily series, workload
with a per-vet Revenue column, screenings, demographics) named
`xpawsure-report_{date_from}_{date_to}.csv`, plus a
print action (`window.print()`). The "Vet Agreement Rate" KPI is derived in
the UI as `vet_confirmed / (vet_confirmed + vet_changed)` (null when nothing
is judged → shown as "—"); its previous-period baseline is fetched with a
second call to this endpoint using the previous window, since the payload has
no `previous` block. The appointments chart supports a client-side
daily/weekly/monthly granularity toggle (calendar-aligned buckets), and the
status legend / workload rows deep-link to
`/clinic/appointments?status&vet_id&date_from&date_to` — the appointments page
initializes its filters from those URL params (changes written with
`replace`).

The page offers range presets — Today, This month (default), This year,
Last 30 days, Custom — resolved in the clinic timezone, so Today/This
month/This year end on the clinic's current calendar day and never include
future days (This month/This year are month-to-date / year-to-date). Every
query, the comparison label, and the deep links re-resolve from the active
preset; editing a date input switches to Custom seeded from the visible
range. The revenue panel renders `series` as an "Revenue Over Time" area
chart (daily or monthly buckets exactly as returned, light fill, dots
always visible) whose "View payments" link deep-links to
`/clinic/payments?paid_from&paid_to&status=PAID`; the payments page
initializes those three filters from its URL — dates must be real
`YYYY-MM-DD` values and `status` is whitelisted, anything invalid falls
back to the unfiltered default — with changes written using `replace`. The
workload table shows a Revenue column formatted with the same `formatPeso`
as the revenue KPI card.

## GET /api/reports/revenue/

Query parameters: shared parameters above.

Response 200:

```json
{
  "revenue": "12345.60",
  "currency": "PHP",
  "payment_count": 42,
  "previous_revenue": "11000.00",
  "date_from": "2026-10-01",
  "date_to": "2026-10-30",
  "series": [
    { "date": "2026-10-01", "amount": "1200.00" },
    { "date": "2026-10-02", "amount": "0.00" }
  ]
}
```

Scoping notes:

- Sums `PAYMENT.PAY_AMOUNT` for payments whose `PAY_STATUS` is `PAID` at the
  caller's clinic (`PAYMENT.CLN_ID` — the clinic foreign key on the payment
  itself, so payments not yet linked to an appointment still count) inside the
  window `[date_from 00:00, date_to + 1 day 00:00)` in the clinic's timezone,
  on `PAY_PAID_AT` (the moment the money was confirmed: cash recorded at
  checkout, or the provider webhook/mocked confirmation). `PENDING`, `FAILED`,
  `EXPIRED`, `REFUNDED`, and `VOID` never count; a payment collected but never
  booked still counts. Refunding a payment flips its status, so its amount
  leaves the revenue of the original `PAY_PAID_AT` period; no negative
  adjustment is written on the refund date.
- `vet_id` narrows the sum to payments linked to that veterinarian's
  appointments (`PAYMENT.APT_ID → APPOINTMENT.STF_ID`); payments without an
  appointment link are excluded only under `vet_id`, never in the unfiltered
  view. The UI states this caveat when a vet is selected.
- `revenue` and `previous_revenue` are fixed two-decimal strings (never
  floats) and `previous_revenue` covers the equal-length prior window used by
  every other report. An empty window returns `"0.00"`, never `null`.
  `currency` is the recorded payment currency (`PHP`). `payment_count` counts
  the `PAID` payments summed — one payment per consultation-fee collection.
- `series` breaks that same sum down across the window: one bucket per
  clinic-local calendar day when the range spans at most 31 days (keys
  `YYYY-MM-DD`), otherwise one per clinic-local month (keys `YYYY-MM`),
  zero-filled (`"0.00"`) and ordered oldest to newest. Each `amount` is a
  fixed two-decimal string and the buckets always sum exactly to `revenue`
  (same queryset as the KPI; +1 constant query). The UI derives its axis
  labels and daily/monthly subtitle from the key shape.
- This endpoint is read-only and never triggers payment expiry or
  reconciliation side effects.

---

# 16. Veterinarian Appointment Analytics Endpoints (Web)

Both endpoints are Veterinarian only and `GET` only
(`IsVeterinarianReadOnly`). Any write method returns `403`; unauthenticated
requests return `401`; clinic admins, receptionists, and owners receive `403`.
Clinic and veterinarian scope always come from the caller's staff profile, so a
veterinarian can only read appointments assigned to them. A client-supplied
`vet_id` is ignored on these endpoints.

Date parameters, validation errors, default window, and comparison window
are identical to section 15. Rate denominators differ: see below.

## GET /api/veterinarian/reports/summary/

Response 200:

```json
{
  "total_appointments": 10,
  "completion_rate": 33.3,
  "no_show_rate": 50.0,
  "cancellation_rate": 40.0,
  "previous": {
    "total_appointments": 4,
    "completion_rate": 0.0,
    "no_show_rate": 100.0,
    "cancellation_rate": 25.0
  }
}
```

Unlike `/api/reports/summary/`, this payload has no `new_patients` key:
new-patient counts are clinic-wide and are not part of a veterinarian's
appointment analytics.

Vet Analytics uses `total_appointments` as the denominator for
`completion_rate`, `no_show_rate`, and `cancellation_rate`, including
upcoming and cancelled appointments. The KPIs therefore reconcile with the
status breakdown: a future-scheduled `COMPLETED` visit still counts, and an
early completion can never push a rate above 100%.

## GET /api/veterinarian/reports/appointments/

Response 200 has the same `series` and `by_status` shape as
`/api/reports/appointments/`, zero-filled across every day and all seven
statuses, but every figure is restricted to appointments assigned to the
caller.

Frontend: `frontend/React/src/features/veterinarian/analytics/` (page route
`/veterinarian/analytics`). The page reuses the clinic report appointment and
status charts, shows Total Appointments, Completion Rate, No-Show Rate, and
Cancellation Rate, and deliberately omits the vet selector, new patients,
demographics, screenings, revenue, workload, CSV export, and print.

Its "This month" preset spans the full calendar month (the 1st through the
last day), matching the Consultations month filter, so a cancellation
scheduled later in the month is included. This differs from Clinic Admin
Reports, whose This month and This year presets are month-to-date and
year-to-date. Vet Analytics keeps This year as year-to-date. Completion,
no-show, and cancellation rates all divide by every appointment in the
range, including upcoming and cancelled ones.

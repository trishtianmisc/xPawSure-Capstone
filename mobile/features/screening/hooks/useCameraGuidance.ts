/**
 * Live capture guidance: samples tiny frames from the in-app camera while the
 * preview is open, measures framing/sharpness locally, and exposes a
 * flicker-stabilized display state for the guidance banner.
 *
 * Design constraints:
 * - No backend/Claude calls; analysis runs entirely on-device.
 * - Sampling is serialized and mutexed against the user's shutter so
 *   `takePictureAsync` is never invoked concurrently.
 * - After repeated sample failures the loop stops and the banner reports
 *   UNAVAILABLE — capture itself keeps working.
 */

import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'

import { useCameraPermissions, type CameraPictureOptions, type CameraView } from 'expo-camera'
import type { CameraCapturedPicture } from 'expo-camera'
import { File } from 'expo-file-system'
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator'
import { decodeJpeg } from '@tensorflow/tfjs-react-native'

import { analyzeFrame } from '../frameAnalysis'
import {
  classifyFrame,
  createGuidanceStabilizer,
  markGuidanceUnavailable,
  updateGuidance,
  type GuidanceDisplayState,
  type GuidanceStabilizer,
} from '../cameraGuidance'

/** Target delay between guidance samples. Analysis time is subtracted from the next wait. */
const SAMPLE_INTERVAL_MS = 500

/** Samples are resized to this width (aspect preserved) before decoding. */
const SAMPLE_MAX_WIDTH = 160

/** Low JPEG quality for analysis-only snapshots. */
const SAMPLE_QUALITY = 0.15

/** Compression of the resized analysis copy. */
const SAMPLE_COMPRESS = 0.6

/** Consecutive sample failures before guidance is marked UNAVAILABLE (loop stops). */
const MAX_CONSECUTIVE_FAILURES = 3

/** Poll interval while the shutter waits for an in-flight sample to finish. */
const CAPTURE_WAIT_POLL_MS = 40

type CameraPermission = ReturnType<typeof useCameraPermissions>[0]
type RequestCameraPermission = ReturnType<typeof useCameraPermissions>[1]

export interface CameraGuidance {
  /** Attach to `<CameraView ref={...}>`. */
  cameraRef: RefObject<CameraView | null>
  permission: CameraPermission
  requestPermission: RequestCameraPermission
  /** Banner state: ANALYZING until the first stable classification. */
  displayState: GuidanceDisplayState
  /** True once `onCameraReady` has fired — the shutter stays disabled until then. */
  cameraReady: boolean
  handleCameraReady: () => void
  /**
   * Captures the user's real photo at full quality. Waits for any in-flight
   * guidance sample so the two never race; returns null if the camera is gone.
   */
  takePicture: (options?: CameraPictureOptions) => Promise<CameraCapturedPicture | null>
}

/** Resizes a snapshot to a tiny JPEG and returns its decoded RGB metrics. */
async function analyzeSample(uri: string) {
  const context = ImageManipulator.manipulate(uri)
  context.resize({ width: SAMPLE_MAX_WIDTH, height: null })
  const rendered = await context.renderAsync()
  const saved = await rendered.saveAsync({ compress: SAMPLE_COMPRESS, format: SaveFormat.JPEG })

  try {
    const bytes = await new File(saved.uri).bytes()
    const tensor = decodeJpeg(bytes, 3)
    try {
      const [height, width] = tensor.shape
      const data = await tensor.data()
      return analyzeFrame(data, width, height)
    } finally {
      tensor.dispose()
    }
  } finally {
    // Best-effort cleanup of the resized analysis copy.
    try {
      new File(saved.uri).delete()
    } catch {
      // Cache cleanup is non-critical.
    }
  }
}

const delay = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))

export function useCameraGuidance(active: boolean): CameraGuidance {
  const cameraRef = useRef<CameraView | null>(null)
  const [permission, requestPermission] = useCameraPermissions()

  const [displayState, setDisplayState] = useState<GuidanceDisplayState>('ANALYZING')
  const [cameraReady, setCameraReady] = useState(false)

  const stabilizerRef = useRef<GuidanceStabilizer>(createGuidanceStabilizer())
  const readyRef = useRef(false)
  const loopBusyRef = useRef(false)
  const captureLockRef = useRef(false)
  const failureCountRef = useRef(0)

  // Fires once the native camera session is ready to capture.
  const handleCameraReady = useCallback(() => {
    readyRef.current = true
    setCameraReady(true)
  }, [])

  /**
   * User-facing capture. Sets the capture lock first (so a tick starting
   * afterwards skips itself), waits for any in-flight sample, then captures.
   */
  const takePicture = useCallback(async (options?: CameraPictureOptions) => {
    captureLockRef.current = true
    try {
      while (loopBusyRef.current) {
        await delay(CAPTURE_WAIT_POLL_MS)
      }
      const camera = cameraRef.current
      if (!camera) return null
      return await camera.takePictureAsync(options)
    } finally {
      captureLockRef.current = false
    }
  }, [])

  // Sampling loop — only runs while the modal is open.
  useEffect(() => {
    if (!active) return

    // Fresh session: neutral banner, cleared counters.
    stabilizerRef.current = createGuidanceStabilizer()
    failureCountRef.current = 0
    setDisplayState('ANALYZING')

    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | null = null

    const schedule = (delayMs = SAMPLE_INTERVAL_MS) => {
      if (!cancelled) timer = setTimeout(() => void tick(), Math.max(0, delayMs))
    }

    const tick = async () => {
      if (cancelled) return

      // Skip while the user is capturing or another sample is still running.
      if (captureLockRef.current || loopBusyRef.current) {
        schedule()
        return
      }

      const camera = cameraRef.current
      if (!readyRef.current || !camera) {
        schedule()
        return
      }

      const sampleStartedAt = Date.now()
      loopBusyRef.current = true
      try {
        const picture = await camera.takePictureAsync({
          quality: SAMPLE_QUALITY,
          exif: false,
          shutterSound: false,
        })

        // Session ended while capturing: cleanup already ran; touch nothing.
        if (cancelled) return
        if (!picture?.uri) throw new Error('sample produced no image')

        let metrics
        try {
          metrics = await analyzeSample(picture.uri)
        } finally {
          // Best-effort cleanup of the full snapshot file.
          try {
            new File(picture.uri).delete()
          } catch {
            // Cache cleanup is non-critical.
          }
        }

        if (cancelled) return

        const raw = classifyFrame(metrics)
        stabilizerRef.current = updateGuidance(stabilizerRef.current, raw)
        const next = stabilizerRef.current.displayed
        setDisplayState((prev) => (prev === next ? prev : next))
        failureCountRef.current = 0
      } catch {
        if (cancelled) return
        failureCountRef.current += 1
        if (failureCountRef.current >= MAX_CONSECUTIVE_FAILURES) {
          stabilizerRef.current = markGuidanceUnavailable(stabilizerRef.current)
          setDisplayState('UNAVAILABLE')
          loopBusyRef.current = false
          return // Stop sampling; capture remains available.
        }
      }
      loopBusyRef.current = false
      schedule(SAMPLE_INTERVAL_MS - (Date.now() - sampleStartedAt))
    }

    schedule()

    return () => {
      cancelled = true
      if (timer) clearTimeout(timer)
      loopBusyRef.current = false
    }
  }, [active])

  // Leaving the camera resets readiness for the next open.
  useEffect(() => {
    if (active) return
    readyRef.current = false
    setCameraReady(false)
    setDisplayState('ANALYZING')
  }, [active])

  return {
    cameraRef,
    permission,
    requestPermission,
    displayState,
    cameraReady,
    handleCameraReady,
    takePicture,
  }
}

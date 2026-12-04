/**
 * Guidance state machine for the in-app capture camera.
 *
 * Raw classifications come from `classifyFrame` on every sampled frame; the
 * stabilizer only switches the displayed message after the same raw state is
 * seen on consecutive samples, so the banner does not flicker while the user
 * moves the camera. TOO_FAR is the one exception: it appears immediately and
 * uses hysteresis when leaving, so the distance warning is responsive without
 * becoming a one-frame flicker.
 *
 * The thresholds below are initial values for on-device tuning. The
 * classification is an approximate framing heuristic, not a dog detector or
 * skin-lesion detector.
 */

import type { FrameMetrics } from './frameAnalysis'

/** Raw classification of one sampled frame. */
export type GuidanceRawState =
  | 'TOO_FAR'
  | 'GETTING_CLOSER'
  | 'GOOD'
  | 'TOO_CLOSE'
  | 'POOR_FRAMING'
  | 'BLURRY'
  | 'SUBJECT_NOT_DETECTED'
  | 'POOR_LIGHTING'

/** What the banner can show, including transient states. */
export type GuidanceDisplayState = 'ANALYZING' | 'UNAVAILABLE' | GuidanceRawState

/** One banner rendering: text, accent color, and icon name. */
export interface GuidanceMessage {
  text: string
  color: string
  icon: string
}

/** Tunable thresholds — initial values, calibrated on-device; unit tests stay away from edges. */
export const GUIDANCE_THRESHOLDS = {
  /** Laplacian variance below this marks the frame as blurry. */
  MIN_LAPLACIAN_VARIANCE: 60,
  /** Dominant-subject coverage below this means the subject is too small/far. */
  MIN_SUBJECT_COVERAGE: 0.02,
  /** Dominant-subject coverage at or above this is a good distance. */
  GOOD_SUBJECT_COVERAGE: 0.06,
  /** Coverage at or above this means the subject is excessively close. */
  TOO_CLOSE_SUBJECT_COVERAGE: 0.8,
  /** A subject filling both dimensions this completely is excessively close. */
  TOO_CLOSE_DIMENSION_FRACTION: 0.98,
  /** Dominant-subject centre offset above this means off-frame. */
  MAX_SUBJECT_CENTER_OFFSET: 0.35,
  /** Mean luminance below this means the frame is too dark. */
  MIN_MEAN_LUMA: 50,
  /** Fraction of very dark pixels above this means poor lighting. */
  MAX_DARK_FRACTION: 0.75,
  /** Fraction of clipped-bright pixels above this means poor lighting. */
  MAX_CLIPPED_BRIGHT_FRACTION: 0.6,
  /** Consecutive samples a raw state must hold before the banner switches. */
  STABLE_SAMPLES: 2,
} as const

/** Exact spec messages, mapped to palette-consistent colors and icons. */
export const GUIDANCE_MESSAGES: Record<GuidanceRawState, GuidanceMessage> = {
  TOO_FAR: {
    text: "Move closer to your dog's affected skin area.",
    color: '#E74C3C',
    icon: 'arrow-expand',
  },
  GETTING_CLOSER: {
    text: 'Getting closer...',
    color: '#2E86DE',
    icon: 'trending-up',
  },
  GOOD: {
    text: 'Good distance! Keep the affected skin area in focus.',
    color: '#27AE60',
    icon: 'check-circle',
  },
  TOO_CLOSE: {
    text: 'Move slightly farther away.',
    color: '#F39C12',
    icon: 'arrow-collapse',
  },
  POOR_FRAMING: {
    text: 'Position the affected skin area within the camera frame.',
    color: '#F39C12',
    icon: 'crop',
  },
  BLURRY: {
    text: 'Hold your camera steady and focus on the affected area.',
    color: '#E67E22',
    icon: 'blur',
  },
  SUBJECT_NOT_DETECTED: {
    text: "Point your camera toward your dog's affected skin area.",
    color: '#E74C3C',
    icon: 'crosshairs-gps',
  },
  POOR_LIGHTING: {
    text: 'Improve the lighting so the affected area is visible.',
    color: '#F39C12',
    icon: 'lightbulb-on-outline',
  },
}

const ANALYZING_MESSAGE: GuidanceMessage = {
  text: 'Analyzing your view\u2026',
  color: '#A89A91',
  icon: 'eye',
}

const UNAVAILABLE_MESSAGE: GuidanceMessage = {
  text: 'Live guidance unavailable. You can still capture a photo.',
  color: '#A89A91',
  icon: 'information',
}

/**
 * Classifies one frame's metrics into a raw guidance state.
 *
 * Priority: poor lighting → no subject → too far → too close → framing →
 * blurry → getting closer → good. Distance is checked before blur so a small,
 * far-away subject still gets the actionable "move closer" message.
 */
export function classifyFrame(metrics: FrameMetrics): GuidanceRawState {
  const poorLighting =
    metrics.meanLuma < GUIDANCE_THRESHOLDS.MIN_MEAN_LUMA ||
    metrics.darkFraction > GUIDANCE_THRESHOLDS.MAX_DARK_FRACTION ||
    metrics.clippedBrightFraction > GUIDANCE_THRESHOLDS.MAX_CLIPPED_BRIGHT_FRACTION
  if (poorLighting) return 'POOR_LIGHTING'

  if (metrics.subjectCoverage <= 0) return 'SUBJECT_NOT_DETECTED'
  if (metrics.subjectCoverage < GUIDANCE_THRESHOLDS.MIN_SUBJECT_COVERAGE) return 'TOO_FAR'

  const tooClose =
    metrics.subjectCoverage >= GUIDANCE_THRESHOLDS.TOO_CLOSE_SUBJECT_COVERAGE ||
    (metrics.subjectWidthFraction >= GUIDANCE_THRESHOLDS.TOO_CLOSE_DIMENSION_FRACTION &&
      metrics.subjectHeightFraction >= GUIDANCE_THRESHOLDS.TOO_CLOSE_DIMENSION_FRACTION)
  if (tooClose) return 'TOO_CLOSE'

  if (metrics.subjectCenterOffset > GUIDANCE_THRESHOLDS.MAX_SUBJECT_CENTER_OFFSET) {
    return 'POOR_FRAMING'
  }

  if (metrics.laplacianVariance < GUIDANCE_THRESHOLDS.MIN_LAPLACIAN_VARIANCE) return 'BLURRY'

  if (metrics.subjectCoverage < GUIDANCE_THRESHOLDS.GOOD_SUBJECT_COVERAGE) return 'GETTING_CLOSER'

  return 'GOOD'
}

/** Anti-flicker state: displayed state plus the candidate being confirmed. */
export interface GuidanceStabilizer {
  displayed: GuidanceDisplayState
  candidate: GuidanceRawState | null
  candidateCount: number
}

/** Fresh stabilizer: the banner starts in the neutral "analyzing" state. */
export function createGuidanceStabilizer(): GuidanceStabilizer {
  return { displayed: 'ANALYZING', candidate: null, candidateCount: 0 }
}

/**
 * Feeds one raw classification into the stabilizer.
 *
 * TOO_FAR is displayed immediately. Leaving TOO_FAR still requires
 * `STABLE_SAMPLES` consecutive non-TOO_FAR samples, which gives hysteresis
 * without delaying the initial distance warning. All other states use the
 * normal two-sample confirmation.
 */
export function updateGuidance(
  stabilizer: GuidanceStabilizer,
  raw: GuidanceRawState,
): GuidanceStabilizer {
  if (raw === 'TOO_FAR') {
    if (stabilizer.displayed === 'TOO_FAR') {
      return { ...stabilizer, candidate: null, candidateCount: 0 }
    }
    return { displayed: 'TOO_FAR', candidate: null, candidateCount: 0 }
  }

  if (raw === stabilizer.displayed) {
    return { ...stabilizer, candidate: null, candidateCount: 0 }
  }

  if (raw === stabilizer.candidate) {
    const candidateCount = stabilizer.candidateCount + 1
    if (candidateCount >= GUIDANCE_THRESHOLDS.STABLE_SAMPLES) {
      return { displayed: raw, candidate: null, candidateCount: 0 }
    }
    return { ...stabilizer, candidateCount }
  }

  return { ...stabilizer, candidate: raw, candidateCount: 1 }
}

/** Marks sampling as unavailable (repeated capture failures). */
export function markGuidanceUnavailable(stabilizer: GuidanceStabilizer): GuidanceStabilizer {
  return { displayed: 'UNAVAILABLE', candidate: null, candidateCount: 0 }
}

/** Resolves the banner content for any display state. */
export function guidanceMessage(state: GuidanceDisplayState): GuidanceMessage {
  if (state === 'ANALYZING') return ANALYZING_MESSAGE
  if (state === 'UNAVAILABLE') return UNAVAILABLE_MESSAGE
  return GUIDANCE_MESSAGES[state]
}

/**
 * True when the current banner is a real warning — the shutter then asks for
 * confirmation first. Guidance is advisory: capture is never blocked.
 * GETTING_CLOSER is progress feedback, not a warning.
 */
export function captureNeedsConfirmation(state: GuidanceDisplayState): boolean {
  return (
    state !== 'ANALYZING' &&
    state !== 'UNAVAILABLE' &&
    state !== 'GOOD' &&
    state !== 'GETTING_CLOSER'
  )
}

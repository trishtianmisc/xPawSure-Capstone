/**
 * Guidance state machine for the in-app capture camera.
 *
 * Raw classifications come from `classifyFrame` on every sampled frame; the
 * stabilizer only switches the displayed message after the same raw state is
 * seen on consecutive samples, so the banner does not flicker while the user
 * moves the camera. All thresholds live here for easy on-device tuning.
 */

import type { FrameMetrics } from './frameAnalysis'

/** Raw classification of one sampled frame. */
export type GuidanceRawState = 'TOO_FAR' | 'GOOD' | 'TOO_CLOSE' | 'POOR_FRAMING' | 'BLURRY'

/** What the banner can show, including transient states. */
export type GuidanceDisplayState = 'ANALYZING' | 'UNAVAILABLE' | GuidanceRawState

/** One banner rendering: text, accent color, and icon name. */
export interface GuidanceMessage {
  text: string
  color: string
  icon: string
}

/** Tunable thresholds — calibrated on-device; unit tests stay away from edges. */
export const GUIDANCE_THRESHOLDS = {
  /** Laplacian variance below this marks the frame as blurry. */
  MIN_LAPLACIAN_VARIANCE: 60,
  /** Centre-region coverage below this means the subject is too small/far. */
  MIN_CENTER_COVERAGE: 0.08,
  /** Coverage at or above this means the subject is excessively close. */
  TOO_CLOSE_COVERAGE: 0.85,
  /** Centroid offset above this (normalised to half-diagonal) means off-frame. */
  MAX_CENTER_OFFSET: 0.35,
  /** Consecutive samples a raw state must hold before the banner switches. */
  STABLE_SAMPLES: 2,
} as const

/** Exact spec messages, mapped to palette-consistent colors and icons. */
export const GUIDANCE_MESSAGES: Record<GuidanceRawState, GuidanceMessage> = {
  TOO_FAR: {
    text: 'Move closer to the affected skin area.',
    color: '#E74C3C',
    icon: 'arrow-expand',
  },
  GOOD: {
    text: 'Good distance! Keep the affected area in focus.',
    color: '#27AE60',
    icon: 'check-circle',
  },
  TOO_CLOSE: {
    text: 'Move slightly farther away to capture the complete affected area.',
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
 * Priority: blur first (framing cannot be judged on a blurry frame),
 * then off-centre/absent subject, then excessive closeness, then distance.
 */
export function classifyFrame(metrics: FrameMetrics): GuidanceRawState {
  if (metrics.laplacianVariance < GUIDANCE_THRESHOLDS.MIN_LAPLACIAN_VARIANCE) return 'BLURRY'
  if (metrics.coverage === 0) return 'POOR_FRAMING'
  if (metrics.centroidOffset > GUIDANCE_THRESHOLDS.MAX_CENTER_OFFSET) return 'POOR_FRAMING'
  if (metrics.coverage >= GUIDANCE_THRESHOLDS.TOO_CLOSE_COVERAGE || metrics.edgeTouch) {
    return 'TOO_CLOSE'
  }
  if (metrics.centerCoverage < GUIDANCE_THRESHOLDS.MIN_CENTER_COVERAGE) return 'TOO_FAR'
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
 * Feeds one raw classification into the stabilizer. The displayed state only
 * changes after `STABLE_SAMPLES` consecutive samples of the same raw state;
 * a single flicker frame resets the candidate without changing the banner.
 */
export function updateGuidance(
  stabilizer: GuidanceStabilizer,
  raw: GuidanceRawState,
): GuidanceStabilizer {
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
 */
export function captureNeedsConfirmation(state: GuidanceDisplayState): boolean {
  return state !== 'ANALYZING' && state !== 'UNAVAILABLE' && state !== 'GOOD'
}

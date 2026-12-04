import { MAX_SCREENING_IMAGES, MIN_VALID_IMAGES } from '../../ai/constants/screening'

/**
 * Pure submission-gate logic for the multi-image capture screen.
 *
 * Rules (AI_MODULE / BUSINESS_RULES):
 * - 5 or 4 valid images: allow screening, no notice.
 * - Exactly MIN_VALID_IMAGES (3) valid images: allow screening with an
 *   informational notice.
 * - 2, 1, or 0 valid images: block submission and ask for more images.
 * - Any image that failed on-device analysis must be explicitly removed or
 *   replaced first — it is never silently excluded from the run.
 *
 * Kept out of the screen component so the matrix is unit-testable.
 */
export type RunGateResult =
  | { canRun: true; notice: string | null }
  | { canRun: false; reason: string }

const NOTICE_AT_MINIMUM =
  'Screening will run with 3 valid images. For best results, add more photos of the affected area.'

export function evaluateRunGate(
  validImageCount: number,
  attentionImageIndices: readonly number[],
): RunGateResult {
  if (attentionImageIndices.length > 0) {
    const label = attentionImageIndices.length === 1 ? 'Image' : 'Images'
    const numbers = attentionImageIndices.map((i) => i + 1).join(', ')
    return {
      canRun: false,
      reason: `${label} ${numbers} could not be analyzed. Remove or replace ${attentionImageIndices.length === 1 ? 'it' : 'them'}, then run screening again.`,
    }
  }

  if (validImageCount < MIN_VALID_IMAGES) {
    const remaining = MIN_VALID_IMAGES - validImageCount
    return {
      canRun: false,
      reason:
        validImageCount === 0
          ? 'Add at least 3 clear, validated photos of your dog’s affected skin to run screening.'
          : `Add ${remaining} more valid ${remaining === 1 ? 'photo' : 'photos'} to run screening (minimum ${MIN_VALID_IMAGES}).`,
    }
  }

  if (validImageCount === MIN_VALID_IMAGES) {
    return { canRun: true, notice: NOTICE_AT_MINIMUM }
  }

  return { canRun: true, notice: null }
}

/** Clamps a requested slot count to the allowed session size (1..MAX). */
export function clampImageCount(count: number): number {
  if (count < 0) return 0
  return Math.min(count, MAX_SCREENING_IMAGES)
}

import type { ClaudeAnalysisStatus } from './types'

export type ReviewOutcome = 'run-gate' | 'abort'

/**
 * Maps a backend photo-review response to the screening flow branch.
 *
 * - 'run-gate': review succeeded with findings — validate them, then decide
 *   whether the classifier may run (approved) or the flow stops (rejected).
 * - 'abort': any other response, including NOT_CONFIGURED — no Claude gate
 *   means no screening. The classifier must never run without the gate and
 *   a photo can never become valid without a review.
 */
export function classifyReviewOutcome(
  status: ClaudeAnalysisStatus,
  hasResult: boolean,
): ReviewOutcome {
  if (status === 'OK' && hasResult) {
    return 'run-gate'
  }
  return 'abort'
}

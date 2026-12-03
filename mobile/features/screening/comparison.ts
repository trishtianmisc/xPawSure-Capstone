import type { ClaudeAnalysisResponse, ClaudeFindings } from './types'

export function isClaudeValidationApproved(
  response: ClaudeAnalysisResponse | null,
): response is ClaudeAnalysisResponse & { result: ClaudeFindings } {
  return (
    response?.status === 'OK' &&
    response.result?.image_suitability === 'SUITABLE' &&
    response.result.screening_eligibility === 'ELIGIBLE' &&
    (response.result.subject_scale === 'CLOSE_UP' ||
      response.result.subject_scale === 'MID_RANGE') &&
    response.result.lesion_visibility === 'CLEAR' &&
    response.result.abnormality_visible === true
  )
}

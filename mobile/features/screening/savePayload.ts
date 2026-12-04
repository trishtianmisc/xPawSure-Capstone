import type { Prediction } from '../../ai/types/ai.types'
import type { CreateScreeningPayload } from './types'

export interface SaveScreeningContext {
  petId: string
  modelVersion?: string
  inferenceTimeMs?: string
  imageUri?: string
  claudeToken?: string
  device?: string
  /** Display-ready supplementary rows shown on the result/details screens. */
  symptomAnswers?: { question: string; answer: string }[]
  /** Multi-image session: analyzed photo URIs, cover first. */
  imageUris?: string[]
  /** Per-image Claude tokens aligned with `imageUris` ("" when no review). */
  claudeTokens?: string[]
  /** Per-image percent score vectors aligned with `imageUris`. */
  imageScores?: number[][]
  /** Consolidated mean scores in percent, index-aligned with class order. */
  aggregatedScores?: number[]
  /** Photos present in the session when the run started. */
  imageCount?: number
  /** Photos actually analyzed for this consolidated result. */
  validImageCount?: number
}

/**
 * Builds the screening save payload from the raw AI top prediction.
 *
 * Contract: `prediction` and `confidence` come exclusively from the on-device
 * classifier output. `symptomAnswers` is stored only as supplementary
 * display data on the server and can never influence the persisted
 * prediction, confidence, ranking, review status, or booking.
 *
 * Multi-image sessions (2+ analyzed photos) additionally carry the per-image
 * reports and the consolidated aggregates; single-photo sessions keep the
 * original payload shape for the legacy create endpoint.
 */
export function buildScreeningSavePayload(
  top: Prediction,
  ctx: SaveScreeningContext,
): CreateScreeningPayload {
  const hasSymptomAnswers = !!ctx.symptomAnswers && ctx.symptomAnswers.length > 0
  const isMultiImage = !!ctx.imageUris && ctx.imageUris.length > 1
  return {
    pet_id: ctx.petId,
    source: 'DEVICE',
    prediction: top.disease,
    confidence: Math.round(top.confidence),
    model_version: ctx.modelVersion || 'unknown',
    inference_time_ms: Number(ctx.inferenceTimeMs) || undefined,
    device: ctx.device,
    image_uri: ctx.imageUri,
    claude_token: ctx.claudeToken,
    ...(hasSymptomAnswers ? { symptom_answers: ctx.symptomAnswers } : {}),
    ...(isMultiImage
      ? {
          image_uris: ctx.imageUris,
          claude_tokens: ctx.claudeTokens ?? [],
          image_scores: ctx.imageScores ?? [],
          aggregated_scores: ctx.aggregatedScores,
          image_count: ctx.imageCount ?? ctx.imageUris?.length,
          valid_image_count: ctx.validImageCount ?? ctx.imageUris?.length,
        }
      : {}),
  }
}

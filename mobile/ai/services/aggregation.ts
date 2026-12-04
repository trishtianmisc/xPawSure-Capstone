import type { Prediction } from '../types/ai.types'

/**
 * Pure multi-image score aggregation.
 *
 * Contract (AI_MODULE): the consolidated screening result is produced by
 * averaging the COMPLETE class-score vectors of all valid images — never by
 * averaging Top-1 labels and never by majority voting:
 *
 *   S(c) = (1 / N) * SUM( P(i, c) )   over the N valid images
 *
 * The denominator N is the actual number of images supplied, so callers must
 * only pass images that passed suitability validation. Each input vector must
 * be index-aligned with SCREENING_CLASS_ORDER (the trained EfficientNetB0
 * output order). The result is an image-level score aggregation, not a
 * calibrated disease probability and not a multi-image-trained classifier.
 *
 * No TensorFlow import: unit-testable without model assets.
 */

/** Converts a 0..1 probability to the percent scale used everywhere else (2 dp). */
export function toPercentScore(probability: number): number {
  return Math.round(probability * 10000) / 100
}

export interface AggregationResult {
  /**
   * Aggregated scores in percent (0-100), index-aligned with the class order
   * used by the model (same order as SCREENING_CLASS_ORDER).
   */
  aggregatedScores: number[]
  /** Predictions sorted descending — Top-1 first — with percent confidence. */
  predictions: Prediction[]
}

/**
 * Averages per-image class-score vectors.
 *
 * @param perImageScores raw score vectors (0..1), one per valid image,
 *   each index-aligned with `labels`.
 * @param labels class keys in model output order.
 * @throws Error when no images are supplied or a vector length mismatches.
 */
export function aggregateClassScores(
  perImageScores: readonly (readonly number[])[],
  labels: readonly string[],
): AggregationResult {
  if (perImageScores.length === 0) {
    throw new Error('aggregateClassScores requires at least one image score vector.')
  }
  if (labels.length === 0) {
    throw new Error('aggregateClassScores requires at least one class label.')
  }

  for (const vector of perImageScores) {
    if (vector.length !== labels.length) {
      throw new Error(
        `aggregateClassScores: score vector length ${vector.length} does not match class count ${labels.length}.`,
      )
    }
  }

  const classCount = labels.length
  const sums = new Array<number>(classCount).fill(0)
  for (const vector of perImageScores) {
    for (let i = 0; i < classCount; i++) {
      sums[i] += vector[i]
    }
  }

  const n = perImageScores.length
  const aggregatedScores = sums.map((sum) => toPercentScore(sum / n))

  const predictions: Prediction[] = aggregatedScores.map((confidence, i) => ({
    disease: labels[i] as Prediction['disease'],
    confidence,
    label: labels[i],
  }))
  predictions.sort((a, b) => b.confidence - a.confidence)

  return { aggregatedScores, predictions }
}

/**
 * Arithmetic mean of a numeric list (used for mean feature similarity across
 * the valid images of one screening session).
 */
export function meanOf(values: readonly number[]): number {
  if (values.length === 0) {
    throw new Error('meanOf requires at least one value.')
  }
  return values.reduce((sum, v) => sum + v, 0) / values.length
}

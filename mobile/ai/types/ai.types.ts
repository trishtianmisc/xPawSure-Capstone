export type DiseaseType =
  | 'ALLERGIC_DERMATITIS'
  | 'BACTERIAL'
  | 'FUNGAL'
  | 'HOTSPOT'
  | 'MANGE'

export type ScreeningResultState = 'DISEASE_DETECTED' | 'NOT_SKIN_IMAGE' | 'UNCERTAIN' | 'INVALID_IMAGE'

export interface Prediction {
  disease: DiseaseType
  confidence: number
  label: string
}

/**
 * Result of running the classifier over one image: the raw class-score vector
 * (index-aligned with SCREENING_CLASS_ORDER, values 0..1), the display-ready
 * predictions sorted descending, and the image's feature similarity.
 */
export interface ImageInferenceDetail {
  scores: number[]
  predictions: Prediction[]
  featureSimilarity: number
  inferenceTimeMs: number
}

/** Per-image record kept for traceability on a consolidated multi-image result. */
export interface ScreeningImageReport {
  uri: string
  /** Raw class scores (0..1), index-aligned with SCREENING_CLASS_ORDER. */
  scores: number[]
  featureSimilarity: number
}

export interface ScreeningResult {
  predictions: Prediction[]
  topPrediction?: Prediction
  inferenceTimeMs: number
  modelVersion: string
  state: ScreeningResultState
  stateMessage: string
  /**
   * Aggregated class scores in percent (0-100), index-aligned with
   * SCREENING_CLASS_ORDER. For a single image this equals that image's
   * scores; for multi-image results it is the arithmetic mean over the
   * valid images (denominator = actual number of valid images).
   */
  aggregatedScores?: number[]
  /** Mean feature similarity across the images that produced this result. */
  meanFeatureSimilarity?: number
  /** Individual per-image scores kept for traceability (multi-image runs). */
  imageReports?: ScreeningImageReport[]
  /** Number of images actually analyzed for this result (1 for single runs). */
  validImageCount?: number
}

/**
 * Thrown when an individual image cannot be analyzed on-device (local
 * brightness/variance gate failure, decode error, or inference error).
 * The multi-image flow surfaces it so the affected slot can be retried or
 * removed instead of being silently excluded (see mobile/AGENTS error rules).
 */
export class ScreeningImageAnalysisError extends Error {
  /** Zero-based index of the failing image within the submitted list. */
  readonly imageIndex: number
  readonly reason: 'quality' | 'inference'

  constructor(imageIndex: number, reason: 'quality' | 'inference', cause?: unknown) {
    super(
      reason === 'quality'
        ? `Image ${imageIndex + 1} failed the local image-quality check.`
        : `Image ${imageIndex + 1} could not be analyzed on-device.`,
    )
    this.name = 'ScreeningImageAnalysisError'
    this.imageIndex = imageIndex
    this.reason = reason
    if (cause !== undefined) this.cause = cause
  }
}

export interface ModelInfo {
  version: string
  path: string
  inputSize: number
  labels: string[]
}

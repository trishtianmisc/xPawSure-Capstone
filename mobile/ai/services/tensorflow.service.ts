import * as tf from '@tensorflow/tfjs'
import { decodeJpeg } from '@tensorflow/tfjs-react-native'
import { Asset } from 'expo-asset'
import { File } from 'expo-file-system'

import { MODEL_INFO } from '../constants/diseases'
import type {
  ImageInferenceDetail,
  ModelInfo,
  Prediction,
  ScreeningImageReport,
  ScreeningResult,
} from '../types/ai.types'
import { ScreeningImageAnalysisError } from '../types/ai.types'
import { SCREENING_THRESHOLDS, SCREENING_STATE_MESSAGES } from '../constants/diseases'
import { Normalization, Rescaling } from './customLayers'
import { aggregateClassScores, meanOf, toPercentScore } from './aggregation'
import { determineScreeningState } from './screeningState'
import { validateWeightsSize } from './weightsValidation'

tf.serialization.registerClass(Normalization)
tf.serialization.registerClass(Rescaling)

let model: tf.LayersModel | null = null
let combinedModel: tf.LayersModel | null = null
let trainingMeanVector: Float32Array | null = null
let isModelLoaded = false
let modelLoadPromise: Promise<void> | null = null

export async function loadModel(): Promise<void> {
  if (isModelLoaded) return
  if (modelLoadPromise) return modelLoadPromise

  modelLoadPromise = (async () => {
    try {
      const loadStart = Date.now()

      const backendStart = Date.now()
      try {
        await tf.setBackend('rn-webgl')
      } catch (error) {
        console.log(`[TF] rn-webgl unavailable (${error})`)
        await tf.setBackend('cpu')
      }
      await tf.ready()
      console.log(`[TF] backend=${tf.getBackend()} in ${Date.now() - backendStart}ms`)

      const modelJSON = require('../../assets/model/model.json')

      const weightsStart = Date.now()
      const weightsAsset = await Asset.loadAsync(
        require('../../assets/model/weights.bin'),
      )

      const weightsUri = weightsAsset[0].localUri
      const weightsFile = new File(weightsUri!)
      const weightsBytes = await weightsFile.bytes()
      validateWeightsSize(weightsBytes.byteLength)
      console.log(`[TF] weights loaded in ${Date.now() - weightsStart}ms`)

      const parseStart = Date.now()
      model = await tf.loadLayersModel(
        tf.io.fromMemory({
          modelTopology: modelJSON.modelTopology,
          weightSpecs: modelJSON.weightsManifest[0].weights,
          weightData: weightsBytes.buffer,
        })
      )
      console.log(`[TF] model parsed in ${Date.now() - parseStart}ms`)

      const warmupStart = Date.now()
      if (tf.getBackend() !== 'cpu') {
        const zeroTensor = tf.zeros([1, 224, 224, 3])
        const warmup = model.predict(zeroTensor) as tf.Tensor
        await warmup.data()
        warmup.dispose()
        zeroTensor.dispose()
        console.log(`[TF] warmup in ${Date.now() - warmupStart}ms`)
      } else {
        console.log(`[TF] warmup skipped (cpu backend)`)
      }

      const trainingRef = require('../../assets/model/training_reference.json')
      trainingMeanVector = new Float32Array(trainingRef.mean_feature)
      console.log(`[TF] Loaded training reference: ${trainingRef.num_images} images, ${trainingRef.feature_dim} features`)

      const gapLayer = model.getLayer('global_average_pooling2d')
      combinedModel = tf.model({
        inputs: model.inputs,
        outputs: [model.outputs[0], gapLayer.output as tf.SymbolicTensor],
      })
      console.log(`[TF] Single-pass model created: class + feature outputs`)

      isModelLoaded = true
      console.log(`[TF] model ready in ${Date.now() - loadStart}ms total`)
    } catch (error) {
      modelLoadPromise = null
      throw new Error(`Failed to load TensorFlow model: ${error}`)
    }
  })()

  return modelLoadPromise
}

export function preloadModel(): void {
  loadModel().catch(() => {})
}

export function isReady(): boolean {
  return isModelLoaded
}

export async function preprocessImage(
  uri: string,
  inputSize: number = MODEL_INFO.inputSize,
): Promise<tf.Tensor4D> {
  const file = new File(uri)
  const imageBytes = await file.bytes()
  const imageTensor = decodeJpeg(imageBytes, 3)

  const resized = tf.image.resizeBilinear(imageTensor, [inputSize, inputSize])
  const expanded = tf.expandDims(resized, 0) as tf.Tensor4D

  imageTensor.dispose()
  resized.dispose()

  return expanded
}

function cosineSimilarity(a: Float32Array, b: Float32Array): number {
  let dotProduct = 0
  let normA = 0
  let normB = 0
  for (let i = 0; i < a.length; i++) {
    dotProduct += a[i] * b[i]
    normA += a[i] * a[i]
    normB += b[i] * b[i]
  }
  return dotProduct / (Math.sqrt(normA) * Math.sqrt(normB))
}

/**
 * Runs the classifier on one preprocessed image and returns the raw outputs.
 * Shared by the single-image and multi-image paths so preprocessing,
 * normalization, class ordering, and score interpretation stay identical.
 */
export async function inferImageDetail(
  imageTensor: tf.Tensor4D,
  modelInfo?: ModelInfo,
): Promise<ImageInferenceDetail> {
  if (!model || !combinedModel) {
    throw new Error('Model not loaded. Call loadModel() first.')
  }

  const startTime = Date.now()
  const outputs = combinedModel.predict(imageTensor) as tf.Tensor[]
  const probabilities = (await outputs[0].data()) as Float32Array
  const featureData = await outputs[1].data()
  const inferenceTimeMs = Date.now() - startTime
  outputs[0].dispose()
  outputs[1].dispose()

  let featureSimilarity = 1.0
  if (trainingMeanVector) {
    featureSimilarity = cosineSimilarity(new Float32Array(featureData), trainingMeanVector)
    console.log(`[TF SCREENING] Feature similarity: ${featureSimilarity.toFixed(4)}`)
  }

  const scores = Array.from(probabilities)

  const predictions: Prediction[] = scores.map((prob, i) => ({
    disease: modelInfo?.labels[i] ?? (`CLASS_${i}` as any),
    confidence: toPercentScore(prob),
    label: modelInfo?.labels[i] ?? `Class ${i}`,
  }))

  predictions.sort((a, b) => b.confidence - a.confidence)

  return { scores, predictions, featureSimilarity, inferenceTimeMs }
}

export async function runInference(
  imageTensor: tf.Tensor4D,
  modelInfo?: ModelInfo,
): Promise<ScreeningResult> {
  const detail = await inferImageDetail(imageTensor, modelInfo)

  const { state, stateMessage } = determineScreeningState(
    detail.predictions,
    detail.featureSimilarity,
  )

  console.log(`[TF SCREENING] RESULT: sim=${detail.featureSimilarity.toFixed(3)} state=${state} top=${detail.predictions[0]?.label ?? '-'} ${detail.predictions[0]?.confidence ?? 0}% inference=${detail.inferenceTimeMs}ms`)

  return {
    predictions: detail.predictions,
    topPrediction: detail.predictions[0],
    inferenceTimeMs: detail.inferenceTimeMs,
    modelVersion: modelInfo?.version ?? 'unknown',
    state,
    stateMessage,
    aggregatedScores: detail.scores.map(toPercentScore),
    meanFeatureSimilarity: detail.featureSimilarity,
    validImageCount: 1,
    imageReports: [],
  }
}

interface ImageQualityStats {
  mean: number
  variance: number
  ok: boolean
}

/** Local brightness/variance quality check — the pre-existing single-image gates. */
async function measureImageQuality(imageTensor: tf.Tensor4D): Promise<ImageQualityStats> {
  const moments = tf.moments(imageTensor)
  const meanVal = (await moments.mean.data())[0]
  const variance = (await moments.variance.data())[0]
  moments.mean.dispose()
  moments.variance.dispose()

  const ok =
    meanVal >= SCREENING_THRESHOLDS.IMAGE_MIN_BRIGHTNESS &&
    meanVal <= SCREENING_THRESHOLDS.IMAGE_MAX_BRIGHTNESS &&
    variance >= SCREENING_THRESHOLDS.IMAGE_MIN_VARIANCE

  return { mean: meanVal, variance, ok }
}

export async function runScreening(
  imageUri: string,
  modelInfo: ModelInfo = MODEL_INFO,
): Promise<ScreeningResult> {
  if (!isModelLoaded) {
    await loadModel()
  }

  const imageTensor = await preprocessImage(imageUri, modelInfo.inputSize)

  try {
    const quality = await measureImageQuality(imageTensor)
    console.log(`[TF SCREENING] Image quality: mean=${quality.mean.toFixed(1)} variance=${quality.variance.toFixed(1)}`)

    if (!quality.ok) {
      console.log(`[TF SCREENING] INVALID_IMAGE: mean=${quality.mean.toFixed(1)} variance=${quality.variance.toFixed(1)}`)
      return {
        predictions: [],
        inferenceTimeMs: 0,
        modelVersion: modelInfo.version,
        state: 'INVALID_IMAGE',
        stateMessage: SCREENING_STATE_MESSAGES.INVALID_IMAGE.message,
        aggregatedScores: [],
        validImageCount: 1,
        imageReports: [],
      }
    }

    return await runInference(imageTensor, modelInfo)
  } finally {
    imageTensor.dispose()
  }
}

/**
 * Multi-image screening: runs EVERY submitted image through the exact same
 * preprocessing, quality gates, and EfficientNetB0 inference as the
 * single-image path, then averages the complete class-score vectors.
 *
 * Only images that already passed suitability validation may be passed in —
 * this function does not perform (and never replaces) the backend Claude
 * eligibility review. It never performs classification itself beyond the
 * on-device EfficientNet model.
 *
 * If any individual image fails the local quality gates or inference throws,
 * the whole run aborts with ScreeningImageAnalysisError carrying the failing
 * index — the caller must surface it so the user can remove or replace that
 * image (the image is never silently dropped from the aggregation).
 */
export async function runMultiScreening(
  imageUris: readonly string[],
  modelInfo: ModelInfo = MODEL_INFO,
): Promise<ScreeningResult> {
  if (imageUris.length === 0) {
    throw new Error('runMultiScreening requires at least one image.')
  }
  if (!isModelLoaded) {
    await loadModel()
  }

  const details: ImageInferenceDetail[] = []
  const reports: ScreeningImageReport[] = []
  let totalInferenceMs = 0

  for (let index = 0; index < imageUris.length; index++) {
    const uri = imageUris[index]
    let imageTensor: tf.Tensor4D | null = null
    try {
      imageTensor = await preprocessImage(uri, modelInfo.inputSize)

      const quality = await measureImageQuality(imageTensor)
      console.log(`[TF SCREENING] image ${index + 1}/${imageUris.length}: mean=${quality.mean.toFixed(1)} variance=${quality.variance.toFixed(1)}`)
      if (!quality.ok) {
        throw new ScreeningImageAnalysisError(index, 'quality')
      }

      const detail = await inferImageDetail(imageTensor, modelInfo)
      details.push(detail)
      reports.push({
        uri,
        scores: detail.scores,
        featureSimilarity: detail.featureSimilarity,
      })
      totalInferenceMs += detail.inferenceTimeMs
    } catch (error) {
      if (error instanceof ScreeningImageAnalysisError) throw error
      throw new ScreeningImageAnalysisError(index, 'inference', error)
    } finally {
      imageTensor?.dispose()
    }
  }

  const { aggregatedScores, predictions } = aggregateClassScores(
    details.map((d) => d.scores),
    modelInfo.labels,
  )
  const meanFeatureSimilarity = meanOf(reports.map((r) => r.featureSimilarity))
  const { state, stateMessage } = determineScreeningState(predictions, meanFeatureSimilarity)

  console.log(
    `[TF SCREENING] MULTI RESULT: n=${reports.length} sim=${meanFeatureSimilarity.toFixed(3)} ` +
      `state=${state} top=${predictions[0]?.label ?? '-'} ${predictions[0]?.confidence ?? 0}% ` +
      `inference=${totalInferenceMs}ms`,
  )

  return {
    predictions,
    topPrediction: predictions[0],
    inferenceTimeMs: totalInferenceMs,
    modelVersion: modelInfo.version,
    state,
    stateMessage,
    aggregatedScores,
    meanFeatureSimilarity,
    imageReports: reports,
    validImageCount: reports.length,
  }
}

export function disposeModel(): void {
  if (combinedModel) {
    combinedModel.dispose()
    combinedModel = null
  }
  if (model) {
    model.dispose()
    model = null
    isModelLoaded = false
    modelLoadPromise = null
  }
}

export async function warmUpModel(): Promise<void> {
  if (!model) return
  try {
    const zeroTensor = tf.zeros([1, 224, 224, 3]) as tf.Tensor4D
    console.log('[TF] warmup running...')
    const output = model.predict(zeroTensor) as tf.Tensor
    const outData = await output.data()
    console.log('[TF] warmup output:', Array.from(outData).map(v => v.toFixed(6)))
    output.dispose()
    zeroTensor.dispose()
  } catch (e) {
    console.error('[TF] warmup failed:', e)
  }
}



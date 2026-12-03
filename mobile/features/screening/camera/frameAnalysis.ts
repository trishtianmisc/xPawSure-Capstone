import * as tf from '@tensorflow/tfjs'
import { decodeJpeg } from '@tensorflow/tfjs-react-native'
import { File } from 'expo-file-system'

import {
  GUIDANCE_FRAME_SIZE,
  analyzeLumaFrame,
  computeLuma,
  type GuidanceFrameMetrics,
} from './guidance'

export interface CameraFrameAnalysis {
  metrics: GuidanceFrameMetrics
  decodeMs: number
  resizeMs: number
  analyzeMs: number
  totalMs: number
}

export async function analyzeCameraFrame(uri: string): Promise<CameraFrameAnalysis> {
  const startedAt = Date.now()
  await tf.ready()

  const file = new File(uri)
  const bytes = await file.bytes()

  let decoded: tf.Tensor3D | null = null
  let resized: tf.Tensor3D | null = null
  try {
    const decodeStart = Date.now()
    decoded = decodeJpeg(bytes, 3)
    const decodeMs = Date.now() - decodeStart

    const resizeStart = Date.now()
    resized = tf.image.resizeBilinear(
      decoded,
      [GUIDANCE_FRAME_SIZE, GUIDANCE_FRAME_SIZE],
    ) as tf.Tensor3D
    const values = await resized.data()
    const resizeMs = Date.now() - resizeStart

    const analyzeStart = Date.now()
    const luma = computeLuma(values, GUIDANCE_FRAME_SIZE, GUIDANCE_FRAME_SIZE)
    const metrics = analyzeLumaFrame(luma, GUIDANCE_FRAME_SIZE, GUIDANCE_FRAME_SIZE)
    const analyzeMs = Date.now() - analyzeStart

    return {
      metrics,
      decodeMs,
      resizeMs,
      analyzeMs,
      totalMs: Date.now() - startedAt,
    }
  } finally {
    resized?.dispose()
    decoded?.dispose()
  }
}

export type CameraGuidanceState =
  | 'TOO_FAR'
  | 'APPROACHING'
  | 'GOOD'
  | 'TOO_CLOSE'
  | 'BLURRY'
  | 'NOT_DETECTED'
  | 'POOR_LIGHT'

export type CameraGuidanceTone = 'guide' | 'success' | 'warning'

export interface CameraGuidanceCopy {
  message: string
  icon: string
  tone: CameraGuidanceTone
}

export const CAMERA_GUIDANCE_COPY: Record<CameraGuidanceState, CameraGuidanceCopy> = {
  TOO_FAR: {
    message: "Move closer to your dog's affected skin area.",
    icon: 'arrow-expand-horizontal',
    tone: 'warning',
  },
  APPROACHING: {
    message: 'Getting closer...',
    icon: 'trending-up',
    tone: 'guide',
  },
  GOOD: {
    message: 'Good distance! Keep the affected skin area in focus.',
    icon: 'check-circle-outline',
    tone: 'success',
  },
  TOO_CLOSE: {
    message: 'Move slightly farther away.',
    icon: 'arrow-collapse-horizontal',
    tone: 'warning',
  },
  BLURRY: {
    message: 'Hold your camera steady and focus on the affected area.',
    icon: 'blur',
    tone: 'warning',
  },
  NOT_DETECTED: {
    message: 'Point your camera toward your dog\'s affected skin area.',
    icon: 'crosshairs-gps',
    tone: 'guide',
  },
  POOR_LIGHT: {
    message: 'Improve the lighting so the affected area is visible.',
    icon: 'lightbulb-on-outline',
    tone: 'warning',
  },
}

export const GUIDANCE_FRAME_SIZE = 96

export const GUIDANCE_THRESHOLDS = {
  minMeanLuma: 42,
  maxMeanLuma: 218,
  minLumaStdDev: 8,
  minGradientThreshold: 9,
  maxGradientThreshold: 55,
  adaptiveGradientRatio: 1.35,
  centerInsetRatio: 0.2,
  blurLaplacianVariance: 90,
  notDetectedCoverage: 0.06,
  tooFarCoverage: 0.28,
  tooCloseCoverage: 0.9,
  approachingCoverageDelta: 0.025,
  detailCoverageScale: 1.35,
} as const

export interface GuidanceFrameMetrics {
  width: number
  height: number
  meanLuma: number
  lumaStdDev: number
  meanGradient: number
  laplacianVariance: number
  centerDetailStrength: number
  centerActiveRatio: number
  borderActiveRatio: number
  centerDetailCoverage: number
}

export function computeLuma(
  rgb: ArrayLike<number>,
  width: number,
  height: number,
): Float32Array {
  const luma = new Float32Array(width * height)
  for (let i = 0, pixel = 0; i < luma.length; i += 1, pixel += 3) {
    luma[i] = rgb[pixel] * 0.299 + rgb[pixel + 1] * 0.587 + rgb[pixel + 2] * 0.114
  }
  return luma
}

function clamp01(value: number): number {
  return Math.min(1, Math.max(0, value))
}

export function analyzeLumaFrame(
  luma: Float32Array,
  width: number,
  height: number,
): GuidanceFrameMetrics {
  const total = width * height
  let sum = 0
  for (let i = 0; i < total; i += 1) sum += luma[i]
  const meanLuma = total > 0 ? sum / total : 0

  let squaredDiffSum = 0
  for (let i = 0; i < total; i += 1) {
    const diff = luma[i] - meanLuma
    squaredDiffSum += diff * diff
  }
  const lumaStdDev = total > 0 ? Math.sqrt(squaredDiffSum / total) : 0

  const gradients = new Float32Array(total)
  let gradientSum = 0
  let gradientCount = 0
  let laplacianSum = 0
  let laplacianSquaredSum = 0
  let laplacianCount = 0
  if (width > 2 && height > 2) {
    for (let y = 1; y < height - 1; y += 1) {
      for (let x = 1; x < width - 1; x += 1) {
        const index = y * width + x
        const gx = luma[index + 1] - luma[index - 1]
        const gy = luma[index + width] - luma[index - width]
        const gradient = (Math.abs(gx) + Math.abs(gy)) * 0.5
        gradients[index] = gradient
        gradientSum += gradient
        gradientCount += 1

        const laplacian =
          luma[index] * 4 -
          luma[index - 1] -
          luma[index + 1] -
          luma[index - width] -
          luma[index + width]
        laplacianSum += laplacian
        laplacianSquaredSum += laplacian * laplacian
        laplacianCount += 1
      }
    }
  }
  const meanGradient = gradientCount > 0 ? gradientSum / gradientCount : 0
  const laplacianMean = laplacianCount > 0 ? laplacianSum / laplacianCount : 0
  const laplacianVariance =
    laplacianCount > 0
      ? Math.max(0, laplacianSquaredSum / laplacianCount - laplacianMean * laplacianMean)
      : 0

  const activeThreshold = Math.max(
    GUIDANCE_THRESHOLDS.minGradientThreshold,
    Math.min(
      GUIDANCE_THRESHOLDS.maxGradientThreshold,
      meanGradient * GUIDANCE_THRESHOLDS.adaptiveGradientRatio,
    ),
  )

  const active = new Uint8Array(total)
  for (let i = 0; i < total; i += 1) {
    if (gradients[i] >= activeThreshold) active[i] = 1
  }

  const left = Math.floor(width * GUIDANCE_THRESHOLDS.centerInsetRatio)
  const right = Math.ceil(width * (1 - GUIDANCE_THRESHOLDS.centerInsetRatio))
  const top = Math.floor(height * GUIDANCE_THRESHOLDS.centerInsetRatio)
  const bottom = Math.ceil(height * (1 - GUIDANCE_THRESHOLDS.centerInsetRatio))

  let centerActive = 0
  let centerGradientSum = 0
  let centerCount = 0
  let borderActive = 0
  let borderCount = 0
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      const i = y * width + x
      const isCenter = x >= left && x < right && y >= top && y < bottom
      if (isCenter) {
        centerCount += 1
        centerGradientSum += gradients[i]
        if (active[i]) centerActive += 1
      } else {
        borderCount += 1
        if (active[i]) borderActive += 1
      }
    }
  }

  const centerActiveRatio = centerCount > 0 ? centerActive / centerCount : 0
  const borderActiveRatio = borderCount > 0 ? borderActive / borderCount : 0
  const centerDetailStrength = centerCount > 0 ? centerGradientSum / centerCount : 0

  const centerDetailCoverage = clamp01(
    centerActiveRatio * GUIDANCE_THRESHOLDS.detailCoverageScale,
  )

  return {
    width,
    height,
    meanLuma,
    lumaStdDev,
    meanGradient,
    laplacianVariance,
    centerDetailStrength,
    centerActiveRatio,
    borderActiveRatio,
    centerDetailCoverage,
  }
}

export function classifyGuidance(
  metrics: GuidanceFrameMetrics,
  previous?: GuidanceFrameMetrics | null,
): CameraGuidanceState {
  if (
    metrics.meanLuma < GUIDANCE_THRESHOLDS.minMeanLuma ||
    metrics.meanLuma > GUIDANCE_THRESHOLDS.maxMeanLuma
  ) {
    return 'POOR_LIGHT'
  }

  const weakDetail =
    metrics.centerActiveRatio < 0.02 &&
    metrics.centerDetailCoverage < GUIDANCE_THRESHOLDS.notDetectedCoverage
  if (weakDetail && metrics.lumaStdDev < GUIDANCE_THRESHOLDS.minLumaStdDev) {
    return 'NOT_DETECTED'
  }

  if (
    metrics.laplacianVariance < GUIDANCE_THRESHOLDS.blurLaplacianVariance &&
    metrics.lumaStdDev >= GUIDANCE_THRESHOLDS.minLumaStdDev
  ) {
    return 'BLURRY'
  }

  if (metrics.centerDetailCoverage < GUIDANCE_THRESHOLDS.notDetectedCoverage) {
    return 'NOT_DETECTED'
  }

  if (metrics.centerDetailCoverage > GUIDANCE_THRESHOLDS.tooCloseCoverage) {
    return 'TOO_CLOSE'
  }

  if (metrics.centerDetailCoverage < GUIDANCE_THRESHOLDS.tooFarCoverage) {
    const isApproaching =
      previous !== null &&
      previous !== undefined &&
      previous.centerDetailCoverage < GUIDANCE_THRESHOLDS.tooFarCoverage &&
      metrics.centerDetailCoverage - previous.centerDetailCoverage >=
        GUIDANCE_THRESHOLDS.approachingCoverageDelta
    return isApproaching ? 'APPROACHING' : 'TOO_FAR'
  }

  return 'GOOD'
}

export interface GuidanceStabilizerOptions {
  holdMs?: number
  confirmFrames?: number
}

export class GuidanceStabilizer {
  private readonly holdMs: number
  private readonly confirmFrames: number
  private current: CameraGuidanceState | null = null
  private shownAt = 0
  private pending: CameraGuidanceState | null = null
  private pendingCount = 0

  constructor(options: GuidanceStabilizerOptions = {}) {
    this.holdMs = options.holdMs ?? 1800
    this.confirmFrames = options.confirmFrames ?? 2
  }

  update(next: CameraGuidanceState, now: number = Date.now()): CameraGuidanceState {
    if (this.current === null) {
      this.current = next
      this.shownAt = now
      return this.current
    }

    if (next === this.current) {
      this.pending = null
      this.pendingCount = 0
      return this.current
    }

    if (next === 'TOO_FAR' || next === 'NOT_DETECTED') {
      this.current = next
      this.shownAt = now
      this.pending = null
      this.pendingCount = 0
      return this.current
    }

    if (next === this.pending) {
      this.pendingCount += 1
    } else {
      this.pending = next
      this.pendingCount = 1
    }

    if (
      this.pendingCount >= this.confirmFrames &&
      now - this.shownAt >= this.holdMs
    ) {
      this.current = next
      this.shownAt = now
      this.pending = null
      this.pendingCount = 0
    }

    return this.current
  }

  reset(): void {
    this.current = null
    this.shownAt = 0
    this.pending = null
    this.pendingCount = 0
  }
}

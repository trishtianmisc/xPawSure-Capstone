/**
 * Pure pixel metrics for real-time capture guidance.
 *
 * Everything here is deterministic, dependency-free math on raw RGB bytes so
 * it can be unit-tested with synthetic frames and run on a down-scaled
 * snapshot in a few milliseconds. These metrics describe framing and image
 * quality only — they do NOT detect skin lesions, and they never feed the
 * classifier or the backend.
 */

/** Measurements extracted from one down-scaled camera frame. */
export interface FrameMetrics {
  width: number
  height: number
  /** Variance of the 4-neighbour Laplacian on luminance (0-255 scale). */
  laplacianVariance: number
  /** Fraction of all pixels matching the skin/fur tone heuristic (0..1). */
  coverage: number
  /** Fraction of pixels inside the central 60% box matching the heuristic (0..1). */
  centerCoverage: number
  /**
   * Distance of the warm-pixel centroid from the frame centre, normalised to
   * the half-diagonal (0 = centred, 1 = corner). 1 when no warm pixels exist.
   */
  centroidOffset: number
  /** True when warm pixels line all four border strips (subject fills frame). */
  edgeTouch: boolean
}

/** Central 60% of the frame is treated as the intended subject area. */
const CENTER_BOX_FRACTION = 0.6

/** Border strips used for the edge-touch test, in pixels. */
const EDGE_STRIP_PX = 2

/** Share of a border strip that must be warm before the edge counts. */
const EDGE_WARM_FRACTION = 0.6

/**
 * Skin/fur tone heuristic: union of a Kovac-style RGB rule and the classic
 * YCbCr skin range. It intentionally errs toward inclusiveness (tan, brown,
 * and pink tones) and is documented as approximate guidance — black/white
 * coats and unusual lighting fall outside it.
 */
function isWarmTone(r: number, g: number, b: number): boolean {
  const rgbRule =
    r > 95 &&
    g > 40 &&
    b > 20 &&
    Math.max(r, g, b) - Math.min(r, g, b) > 15 &&
    Math.abs(r - g) > 15 &&
    r > g &&
    r > b

  const cb = 128 - 0.168736 * r - 0.331264 * g + 0.5 * b
  const cr = 128 + 0.5 * r - 0.418688 * g - 0.081312 * b
  const ycbcrRule = cb >= 77 && cb <= 127 && cr >= 133 && cr <= 173

  return rgbRule || ycbcrRule
}

/**
 * Computes all framing/sharpness metrics for one RGB frame.
 *
 * @param rgb Interleaved RGB bytes (length must be width * height * 3).
 * @param width Frame width in pixels.
 * @param height Frame height in pixels.
 */
export function analyzeFrame(rgb: ArrayLike<number>, width: number, height: number): FrameMetrics {
  if (width <= 0 || height <= 0 || rgb.length !== width * height * 3) {
    throw new Error(
      `analyzeFrame: expected ${width * height * 3} RGB bytes, got ${rgb.length}`,
    )
  }

  // Luminance pass (0-255) used by the sharpness metric.
  const luma = new Float32Array(width * height)
  for (let i = 0, p = 0; i < luma.length; i++, p += 3) {
    luma[i] = 0.299 * rgb[p] + 0.587 * rgb[p + 1] + 0.114 * rgb[p + 2]
  }

  // Variance of the 4-neighbour Laplacian over interior pixels. A sharp
  // frame has strong local contrast (high variance); a blurry or flat
  // frame collapses toward zero.
  let lapSum = 0
  let lapSumSq = 0
  let lapCount = 0
  for (let y = 1; y < height - 1; y++) {
    for (let x = 1; x < width - 1; x++) {
      const i = y * width + x
      const lap = 4 * luma[i] - luma[i - 1] - luma[i + 1] - luma[i - width] - luma[i + width]
      lapSum += lap
      lapSumSq += lap * lap
      lapCount++
    }
  }
  const lapMean = lapCount > 0 ? lapSum / lapCount : 0
  const laplacianVariance = lapCount > 0 ? lapSumSq / lapCount - lapMean * lapMean : 0

  // Warm-tone statistics: coverage, centre coverage, centroid, edge touch.
  const x0 = Math.floor(width * (1 - CENTER_BOX_FRACTION) * 0.5)
  const x1 = Math.ceil(width * (1 + CENTER_BOX_FRACTION) * 0.5)
  const y0 = Math.floor(height * (1 - CENTER_BOX_FRACTION) * 0.5)
  const y1 = Math.ceil(height * (1 + CENTER_BOX_FRACTION) * 0.5)
  const centerArea = Math.max(1, (x1 - x0) * (y1 - y0))
  const totalArea = width * height

  let warmCount = 0
  let centerWarmCount = 0
  let sumX = 0
  let sumY = 0

  let topWarm = 0
  let bottomWarm = 0
  let leftWarm = 0
  let rightWarm = 0
  const edgeLenH = width
  const edgeLenV = height

  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const p = (y * width + x) * 3
      if (!isWarmTone(rgb[p], rgb[p + 1], rgb[p + 2])) continue

      warmCount++
      sumX += x
      sumY += y
      if (x >= x0 && x < x1 && y >= y0 && y < y1) centerWarmCount++
      if (y < EDGE_STRIP_PX) topWarm++
      if (y >= height - EDGE_STRIP_PX) bottomWarm++
      if (x < EDGE_STRIP_PX) leftWarm++
      if (x >= width - EDGE_STRIP_PX) rightWarm++
    }
  }

  const coverage = warmCount / totalArea
  const centerCoverage = centerWarmCount / centerArea

  let centroidOffset = 1
  if (warmCount > 0) {
    // Pixel centres run 0..w-1, so the frame centre sits at (w-1)/2.
    const centerX = (width - 1) / 2
    const centerY = (height - 1) / 2
    const cx = sumX / warmCount
    const cy = sumY / warmCount
    const halfDiagonal = Math.sqrt(centerX ** 2 + centerY ** 2)
    centroidOffset = Math.min(1, Math.sqrt((cx - centerX) ** 2 + (cy - centerY) ** 2) / halfDiagonal)
  }

  const stripH = EDGE_STRIP_PX * edgeLenH
  const stripV = EDGE_STRIP_PX * edgeLenV
  const edgeTouch =
    warmCount > 0 &&
    topWarm / stripH >= EDGE_WARM_FRACTION &&
    bottomWarm / stripH >= EDGE_WARM_FRACTION &&
    leftWarm / stripV >= EDGE_WARM_FRACTION &&
    rightWarm / stripV >= EDGE_WARM_FRACTION

  return {
    width,
    height,
    laplacianVariance,
    coverage,
    centerCoverage,
    centroidOffset,
    edgeTouch,
  }
}

/**
 * Pure pixel metrics for real-time capture guidance.
 *
 * Everything here is deterministic, dependency-free math on raw RGB bytes so
 * it can be unit-tested with synthetic frames and run on a down-scaled
 * snapshot in a few milliseconds.
 *
 * IMPORTANT: the warm-tone mask and connected-component measurements are an
 * approximate framing heuristic. They estimate where a warm skin/fur region
 * is and how large it appears; they do NOT detect a dog, identify a skin
 * lesion, or judge image suitability. The final captured photo is still
 * validated by the backend before the classifier runs.
 */

/** Measurements extracted from one down-scaled camera frame. */
export interface FrameMetrics {
  width: number
  height: number
  /** Variance of the 4-neighbour Laplacian on luminance (0-255 scale). */
  laplacianVariance: number
  /** Mean luminance across the whole frame (0-255). */
  meanLuma: number
  /** Fraction of pixels below the dark-luma cutoff (0..1). */
  darkFraction: number
  /** Fraction of pixels above the clipped-bright cutoff (0..1). */
  clippedBrightFraction: number
  /** Fraction of all pixels matching the skin/fur tone heuristic (0..1). */
  coverage: number
  /** Fraction of pixels inside the central 60% box matching the heuristic (0..1). */
  centerCoverage: number
  /**
   * Distance of the warm-pixel centroid from the frame centre, normalised to
   * the half-diagonal (0 = centred, 1 = corner). 1 when no warm pixels exist.
   */
  centroidOffset: number
  /** True when warm pixels line all four border strips (diagnostic only). */
  edgeTouch: boolean
  /**
   * Fraction of the frame covered by the dominant connected warm region.
   * Approximate subject-size estimate, not a dog/skin detector (0..1).
   */
  subjectCoverage: number
  /**
   * Distance of the dominant warm region's bounding-box centre from the frame
   * centre, normalised to the half-diagonal (0 = centred, 1 = corner).
   */
  subjectCenterOffset: number
  /** Dominant region's bounding-box width as a fraction of frame width (0..1). */
  subjectWidthFraction: number
  /** Dominant region's bounding-box height as a fraction of frame height (0..1). */
  subjectHeightFraction: number
  /** True when the dominant region spans opposite edges or touches 3+ edges. */
  subjectTouchesEdge: boolean
}

/** Central 60% of the frame is treated as the intended subject area. */
const CENTER_BOX_FRACTION = 0.6

/** Border strips used for the edge-touch diagnostic, in pixels. */
const EDGE_STRIP_PX = 2

/** Share of a border strip that must be warm before the edge counts. */
const EDGE_WARM_FRACTION = 0.6

/** Luma cutoffs used for the lighting metrics. */
const DARK_LUMA = 35
const CLIPPED_BRIGHT_LUMA = 245

/** Components smaller than this share of the frame are treated as noise. */
const MIN_COMPONENT_FRACTION = 0.0005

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

interface ComponentStats {
  count: number
  minX: number
  maxX: number
  minY: number
  maxY: number
}

/**
 * Finds the dominant connected warm region using 4-neighbour connectivity.
 * The component is scored by area with a centre bias so a large warm region
 * at the edge of the frame does not automatically beat the intended subject.
 */
function findDominantComponent(
  mask: Uint8Array,
  width: number,
  height: number,
  minComponentPx: number,
): ComponentStats | null {
  const total = width * height
  const stack = new Int32Array(total)
  const centerX = (width - 1) / 2
  const centerY = (height - 1) / 2
  const halfDiagonal = Math.sqrt(centerX * centerX + centerY * centerY) || 1

  let best: ComponentStats | null = null
  let bestScore = 0

  for (let start = 0; start < total; start++) {
    if (mask[start] !== 1) continue

    let stackPointer = 0
    stack[stackPointer++] = start
    mask[start] = 2

    let count = 0
    let minX = width
    let maxX = -1
    let minY = height
    let maxY = -1

    while (stackPointer > 0) {
      const index = stack[--stackPointer]
      const y = (index / width) | 0
      const x = index - y * width

      count++
      if (x < minX) minX = x
      if (x > maxX) maxX = x
      if (y < minY) minY = y
      if (y > maxY) maxY = y

      if (x > 0 && mask[index - 1] === 1) {
        mask[index - 1] = 2
        stack[stackPointer++] = index - 1
      }
      if (x + 1 < width && mask[index + 1] === 1) {
        mask[index + 1] = 2
        stack[stackPointer++] = index + 1
      }
      if (y > 0 && mask[index - width] === 1) {
        mask[index - width] = 2
        stack[stackPointer++] = index - width
      }
      if (y + 1 < height && mask[index + width] === 1) {
        mask[index + width] = 2
        stack[stackPointer++] = index + width
      }
    }

    if (count < minComponentPx) continue

    const bboxCenterX = (minX + maxX) / 2
    const bboxCenterY = (minY + maxY) / 2
    const offset =
      Math.sqrt(
        (bboxCenterX - centerX) * (bboxCenterX - centerX) +
          (bboxCenterY - centerY) * (bboxCenterY - centerY),
      ) / halfDiagonal
    const centerWeight = 1 - 0.5 * Math.min(1, offset)
    const score = count * centerWeight

    if (score > bestScore) {
      bestScore = score
      best = { count, minX, maxX, minY, maxY }
    }
  }

  return best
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

  const totalArea = width * height
  const luma = new Float32Array(totalArea)
  const warmMask = new Uint8Array(totalArea)

  let lumaSum = 0
  let darkCount = 0
  let clippedBrightCount = 0

  for (let i = 0, p = 0; i < totalArea; i++, p += 3) {
    const value = 0.299 * rgb[p] + 0.587 * rgb[p + 1] + 0.114 * rgb[p + 2]
    luma[i] = value
    lumaSum += value
    if (value < DARK_LUMA) darkCount++
    if (value > CLIPPED_BRIGHT_LUMA) clippedBrightCount++
  }

  const meanLuma = lumaSum / totalArea
  const darkFraction = darkCount / totalArea
  const clippedBrightFraction = clippedBrightCount / totalArea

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
      const index = y * width + x
      const p = index * 3
      if (!isWarmTone(rgb[p], rgb[p + 1], rgb[p + 2])) continue

      warmMask[index] = 1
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

  const centerX = (width - 1) / 2
  const centerY = (height - 1) / 2
  const halfDiagonal = Math.sqrt(centerX * centerX + centerY * centerY) || 1

  let centroidOffset = 1
  if (warmCount > 0) {
    const cx = sumX / warmCount
    const cy = sumY / warmCount
    centroidOffset = Math.min(
      1,
      Math.sqrt((cx - centerX) * (cx - centerX) + (cy - centerY) * (cy - centerY)) /
        halfDiagonal,
    )
  }

  const stripH = EDGE_STRIP_PX * edgeLenH
  const stripV = EDGE_STRIP_PX * edgeLenV
  const edgeTouch =
    warmCount > 0 &&
    topWarm / stripH >= EDGE_WARM_FRACTION &&
    bottomWarm / stripH >= EDGE_WARM_FRACTION &&
    leftWarm / stripV >= EDGE_WARM_FRACTION &&
    rightWarm / stripV >= EDGE_WARM_FRACTION

  const minComponentPx = Math.max(4, Math.round(totalArea * MIN_COMPONENT_FRACTION))
  const subject = findDominantComponent(warmMask, width, height, minComponentPx)

  let subjectCoverage = 0
  let subjectCenterOffset = 1
  let subjectWidthFraction = 0
  let subjectHeightFraction = 0
  let subjectTouchesEdge = false

  if (subject) {
    subjectCoverage = subject.count / totalArea
    subjectWidthFraction = (subject.maxX - subject.minX + 1) / width
    subjectHeightFraction = (subject.maxY - subject.minY + 1) / height

    const bboxCenterX = (subject.minX + subject.maxX) / 2
    const bboxCenterY = (subject.minY + subject.maxY) / 2
    subjectCenterOffset = Math.min(
      1,
      Math.sqrt(
        (bboxCenterX - centerX) * (bboxCenterX - centerX) +
          (bboxCenterY - centerY) * (bboxCenterY - centerY),
      ) / halfDiagonal,
    )

    const touchesLeft = subject.minX === 0
    const touchesRight = subject.maxX === width - 1
    const touchesTop = subject.minY === 0
    const touchesBottom = subject.maxY === height - 1
    const edgeCount = [touchesLeft, touchesRight, touchesTop, touchesBottom].filter(Boolean).length
    subjectTouchesEdge =
      (touchesLeft && touchesRight) || (touchesTop && touchesBottom) || edgeCount >= 3
  }

  return {
    width,
    height,
    laplacianVariance,
    meanLuma,
    darkFraction,
    clippedBrightFraction,
    coverage,
    centerCoverage,
    centroidOffset,
    edgeTouch,
    subjectCoverage,
    subjectCenterOffset,
    subjectWidthFraction,
    subjectHeightFraction,
    subjectTouchesEdge,
  }
}

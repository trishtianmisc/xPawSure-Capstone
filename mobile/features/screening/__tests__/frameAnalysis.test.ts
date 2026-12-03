import assert from 'node:assert/strict'
import { describe, it } from 'node:test'

import { analyzeFrame } from '../frameAnalysis.ts'

type Pixel = [number, number, number]

const WARM: Pixel = [200, 140, 110]
const COOL: Pixel = [60, 90, 140]
const GRAY: Pixel = [128, 128, 128]

function makeFrame(width: number, height: number, fill: Pixel): Uint8Array {
  const rgb = new Uint8Array(width * height * 3)
  for (let i = 0; i < width * height; i++) {
    rgb[i * 3] = fill[0]
    rgb[i * 3 + 1] = fill[1]
    rgb[i * 3 + 2] = fill[2]
  }
  return rgb
}

function fillRect(
  rgb: Uint8Array,
  width: number,
  x0: number,
  y0: number,
  rectWidth: number,
  rectHeight: number,
  color: Pixel,
): void {
  for (let y = y0; y < y0 + rectHeight; y++) {
    for (let x = x0; x < x0 + rectWidth; x++) {
      const p = (y * width + x) * 3
      rgb[p] = color[0]
      rgb[p + 1] = color[1]
      rgb[p + 2] = color[2]
    }
  }
}

/** Sharp checkerboard texture so the frame is not blur-classified. */
function checkerboard(width: number, height: number): Uint8Array {
  const rgb = new Uint8Array(width * height * 3)
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const v = (x + y) % 2 === 0 ? 255 : 0
      const p = (y * width + x) * 3
      rgb[p] = v
      rgb[p + 1] = v
      rgb[p + 2] = v
    }
  }
  return rgb
}

describe('analyzeFrame', () => {
  it('rejects an RGB buffer whose length does not match the dimensions', () => {
    assert.throws(() => analyzeFrame(new Uint8Array(10), 4, 4), /expected 48 RGB bytes/)
  })

  it('reports full coverage and centred offset for an all-warm sharp frame', () => {
    const rgb = makeFrame(80, 60, WARM)
    fillRect(rgb, 80, 0, 0, 80, 60, WARM)
    const metrics = analyzeFrame(rgb, 80, 60)

    assert.ok(Math.abs(metrics.coverage - 1) < 1e-9)
    assert.ok(Math.abs(metrics.centerCoverage - 1) < 1e-9)
    assert.ok(metrics.centroidOffset < 1e-9)
    assert.equal(metrics.edgeTouch, true)
  })

  it('measures a small centred blob as low total and centre coverage', () => {
    const rgb = makeFrame(100, 100, COOL)
    fillRect(rgb, 100, 45, 45, 10, 10, WARM)
    const metrics = analyzeFrame(rgb, 100, 100)

    // 100 warm pixels of 10 000 total; centre box is 60 x 60 = 3 600.
    assert.ok(Math.abs(metrics.coverage - 0.01) < 1e-9)
    assert.ok(Math.abs(metrics.centerCoverage - 100 / 3600) < 1e-9)
    assert.ok(metrics.centroidOffset < 0.01)
    assert.equal(metrics.edgeTouch, false)
  })

  it('reports zero coverage and maximum offset when no warm pixels exist', () => {
    const rgb = makeFrame(60, 60, GRAY)
    const metrics = analyzeFrame(rgb, 60, 60)

    assert.equal(metrics.coverage, 0)
    assert.equal(metrics.centerCoverage, 0)
    assert.equal(metrics.centroidOffset, 1)
    assert.equal(metrics.edgeTouch, false)
  })

  it('places a corner blob far from the centre', () => {
    const rgb = makeFrame(100, 100, COOL)
    fillRect(rgb, 100, 0, 0, 30, 30, WARM)
    const metrics = analyzeFrame(rgb, 100, 100)

    // Centroid ≈ (14.5, 14.5); half-diagonal ≈ 70.71 → offset ≈ 0.71.
    assert.ok(metrics.centroidOffset > 0.6)
    assert.equal(metrics.edgeTouch, false)
  })

  it('gives a sharp checkerboard a far higher Laplacian variance than a flat frame', () => {
    const sharp = analyzeFrame(checkerboard(64, 64), 64, 64)
    const flat = analyzeFrame(makeFrame(64, 64, GRAY), 64, 64)

    assert.ok(sharp.laplacianVariance > 10000)
    assert.equal(flat.laplacianVariance, 0)
  })

  it('keeps orientation-safe metrics: rotating a blob does not change coverage', () => {
    const centred = makeFrame(100, 100, COOL)
    fillRect(centred, 100, 40, 40, 20, 20, WARM)
    const corner = makeFrame(100, 100, COOL)
    fillRect(corner, 100, 70, 70, 20, 20, WARM)

    const a = analyzeFrame(centred, 100, 100)
    const b = analyzeFrame(corner, 100, 100)

    assert.ok(Math.abs(a.coverage - b.coverage) < 1e-9)
    assert.ok(a.centroidOffset < 0.05)
    assert.ok(b.centroidOffset > 0.35)
  })
})

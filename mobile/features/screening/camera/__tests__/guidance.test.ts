import assert from 'node:assert/strict'
import { describe, it } from 'node:test'

import {
  CAMERA_GUIDANCE_COPY,
  GuidanceStabilizer,
  analyzeLumaFrame,
  classifyGuidance,
  computeLuma,
} from '../guidance.ts'

const SIZE = 96

function uniformFrame(value: number): Float32Array {
  return new Float32Array(SIZE * SIZE).fill(value)
}

function paintRect(
  frame: Float32Array,
  x0: number,
  y0: number,
  x1: number,
  y1: number,
  value: number,
): void {
  for (let y = y0; y < y1; y += 1) {
    for (let x = x0; x < x1; x += 1) {
      frame[y * SIZE + x] = value
    }
  }
}

function checkerboardFrame(step: number, amplitude: number): Float32Array {
  const frame = new Float32Array(SIZE * SIZE).fill(128 - amplitude / 2)
  for (let y = 0; y < SIZE; y += 1) {
    for (let x = 0; x < SIZE; x += 1) {
      if ((Math.floor(x / step) + Math.floor(y / step)) % 2 === 0) {
        frame[y * SIZE + x] = 128 + amplitude / 2
      }
    }
  }
  return frame
}

function centeredPattern(
  frame: Float32Array,
  width: number,
  height: number,
  pattern: Float32Array,
): void {
  const startX = Math.floor((SIZE - width) / 2)
  const startY = Math.floor((SIZE - height) / 2)
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      frame[(startY + y) * SIZE + startX + x] = pattern[y * width + x]
    }
  }
}

describe('camera guidance messages', () => {
  it('includes every required guidance state with the expected copy', () => {
    assert.equal(
      CAMERA_GUIDANCE_COPY.TOO_FAR.message,
      "Move closer to your dog's affected skin area.",
    )
    assert.equal(CAMERA_GUIDANCE_COPY.APPROACHING.message, 'Getting closer...')
    assert.equal(
      CAMERA_GUIDANCE_COPY.GOOD.message,
      'Good distance! Keep the affected skin area in focus.',
    )
    assert.equal(CAMERA_GUIDANCE_COPY.TOO_CLOSE.message, 'Move slightly farther away.')
    assert.equal(
      CAMERA_GUIDANCE_COPY.BLURRY.message,
      'Hold your camera steady and focus on the affected area.',
    )
    assert.equal(
      CAMERA_GUIDANCE_COPY.NOT_DETECTED.message,
      "Point your camera toward your dog's affected skin area.",
    )
    assert.equal(
      CAMERA_GUIDANCE_COPY.POOR_LIGHT.message,
      'Improve the lighting so the affected area is visible.',
    )
  })
})

describe('computeLuma', () => {
  it('converts RGB pixels to luma', () => {
    const luma = computeLuma([255, 255, 255, 0, 0, 0, 255, 0, 0], 3, 1)
    assert.ok(Math.abs(luma[0] - 255) < 0.001)
    assert.ok(Math.abs(luma[1]) < 0.001)
    assert.ok(Math.abs(luma[2] - 76.245) < 0.001)
  })
})

describe('analyzeLumaFrame and classifyGuidance', () => {
  it('flags dark and bright frames as poor lighting', () => {
    const dark = analyzeLumaFrame(uniformFrame(10), SIZE, SIZE)
    assert.equal(classifyGuidance(dark), 'POOR_LIGHT')

    const bright = analyzeLumaFrame(uniformFrame(240), SIZE, SIZE)
    assert.equal(classifyGuidance(bright), 'POOR_LIGHT')
  })

  it('asks the owner to point the camera when no detail is visible', () => {
    const frame = uniformFrame(128)
    const metrics = analyzeLumaFrame(frame, SIZE, SIZE)
    assert.equal(classifyGuidance(metrics), 'NOT_DETECTED')
  })

  it('detects a small centered subject as too far away', () => {
    const frame = uniformFrame(128)
    const pattern = checkerboardFrame(4, 80)
    centeredPattern(frame, 24, 24, pattern)

    const metrics = analyzeLumaFrame(frame, SIZE, SIZE)
    assert.ok(metrics.centerDetailCoverage < 0.28)
    assert.equal(classifyGuidance(metrics), 'TOO_FAR')
  })

  it('accepts a subject that fills a useful part of the center', () => {
    const frame = uniformFrame(128)
    const pattern = checkerboardFrame(4, 80)
    centeredPattern(frame, 40, 40, pattern)

    const metrics = analyzeLumaFrame(frame, SIZE, SIZE)
    assert.ok(metrics.centerDetailCoverage >= 0.28)
    assert.ok(metrics.centerDetailCoverage <= 0.9)
    assert.equal(classifyGuidance(metrics), 'GOOD')
  })

  it('detects a centered subject that fills the frame as too close', () => {
    const frame = uniformFrame(128)
    const pattern = checkerboardFrame(4, 80)
    centeredPattern(frame, 64, 64, pattern)

    const metrics = analyzeLumaFrame(frame, SIZE, SIZE)
    assert.ok(metrics.centerDetailCoverage > 0.9)
    assert.equal(classifyGuidance(metrics), 'TOO_CLOSE')
  })

  it('reports approaching when a too-far subject improves', () => {
    const before = analyzeLumaFrame(
      (() => {
        const frame = uniformFrame(128)
        centeredPattern(frame, 16, 16, checkerboardFrame(4, 80))
        return frame
      })(),
      SIZE,
      SIZE,
    )
    const after = analyzeLumaFrame(
      (() => {
        const frame = uniformFrame(128)
        centeredPattern(frame, 22, 22, checkerboardFrame(4, 80))
        return frame
      })(),
      SIZE,
      SIZE,
    )

    assert.equal(classifyGuidance(before), 'TOO_FAR')
    assert.equal(classifyGuidance(after, before), 'APPROACHING')
  })

  it('reports blur for a low-detail textured frame', () => {
    const frame = new Float32Array(SIZE * SIZE)
    for (let y = 0; y < SIZE; y += 1) {
      for (let x = 0; x < SIZE; x += 1) {
        frame[y * SIZE + x] = 128 + 12 * Math.sin(x / 3) + 12 * Math.cos(y / 4)
      }
    }

    const metrics = analyzeLumaFrame(frame, SIZE, SIZE)
    assert.ok(metrics.laplacianVariance < 90)
    assert.equal(classifyGuidance(metrics), 'BLURRY')
  })
})

describe('GuidanceStabilizer', () => {
  it('holds a readable message before switching to a non-urgent state', () => {
    const stabilizer = new GuidanceStabilizer({ holdMs: 1800, confirmFrames: 2 })

    assert.equal(stabilizer.update('TOO_FAR', 0), 'TOO_FAR')
    assert.equal(stabilizer.update('GOOD', 1000), 'TOO_FAR')
    assert.equal(stabilizer.update('GOOD', 1500), 'TOO_FAR')
    assert.equal(stabilizer.update('GOOD', 2100), 'GOOD')
  })

  it('switches immediately to too far so the owner gets the instruction', () => {
    const stabilizer = new GuidanceStabilizer({ holdMs: 1800, confirmFrames: 2 })

    assert.equal(stabilizer.update('GOOD', 0), 'GOOD')
    assert.equal(stabilizer.update('TOO_FAR', 200), 'TOO_FAR')
  })

  it('requires confirmation for approaching before replacing a held message', () => {
    const stabilizer = new GuidanceStabilizer({ holdMs: 1800, confirmFrames: 2 })

    assert.equal(stabilizer.update('TOO_FAR', 0), 'TOO_FAR')
    assert.equal(stabilizer.update('APPROACHING', 1000), 'TOO_FAR')
    assert.equal(stabilizer.update('APPROACHING', 2000), 'APPROACHING')
  })

  it('does not confirm a state from alternating unconfirmed states', () => {
    const stabilizer = new GuidanceStabilizer({ holdMs: 1800, confirmFrames: 2 })

    assert.equal(stabilizer.update('GOOD', 0), 'GOOD')
    assert.equal(stabilizer.update('BLURRY', 1000), 'GOOD')
    assert.equal(stabilizer.update('POOR_LIGHT', 1100), 'GOOD')
    assert.equal(stabilizer.update('BLURRY', 2000), 'GOOD')
    assert.equal(stabilizer.update('POOR_LIGHT', 2100), 'GOOD')
  })
})

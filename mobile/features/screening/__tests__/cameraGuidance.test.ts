import assert from 'node:assert/strict'
import { describe, it } from 'node:test'

import {
  GUIDANCE_MESSAGES,
  GUIDANCE_THRESHOLDS,
  captureNeedsConfirmation,
  classifyFrame,
  createGuidanceStabilizer,
  guidanceMessage,
  markGuidanceUnavailable,
  updateGuidance,
  type GuidanceRawState,
} from '../cameraGuidance.ts'
import type { FrameMetrics } from '../frameAnalysis.ts'

function metrics(overrides: Partial<FrameMetrics>): FrameMetrics {
  return {
    width: 160,
    height: 120,
    laplacianVariance: 500,
    coverage: 0.3,
    centerCoverage: 0.3,
    centroidOffset: 0.1,
    edgeTouch: false,
    ...overrides,
  }
}

describe('classifyFrame', () => {
  it('classifies a sharp, centred, moderate-coverage frame as GOOD', () => {
    assert.equal(classifyFrame(metrics({})), 'GOOD')
  })

  it('classifies a tiny centre region as TOO_FAR', () => {
    assert.equal(classifyFrame(metrics({ centerCoverage: 0.03, coverage: 0.02 })), 'TOO_FAR')
  })

  it('classifies near-full-frame coverage as TOO_CLOSE', () => {
    assert.equal(classifyFrame(metrics({ coverage: 0.9, centerCoverage: 0.7 })), 'TOO_CLOSE')
  })

  it('classifies an all-edge subject as TOO_CLOSE even below the coverage cutoff', () => {
    assert.equal(classifyFrame(metrics({ coverage: 0.5, edgeTouch: true })), 'TOO_CLOSE')
  })

  it('classifies an off-centre subject as POOR_FRAMING', () => {
    assert.equal(classifyFrame(metrics({ centroidOffset: 0.6 })), 'POOR_FRAMING')
  })

  it('classifies a frame with no warm region as POOR_FRAMING', () => {
    assert.equal(
      classifyFrame(metrics({ coverage: 0, centerCoverage: 0, centroidOffset: 1 })),
      'POOR_FRAMING',
    )
  })

  it('classifies a low-variance frame as BLURRY', () => {
    assert.equal(
      classifyFrame(metrics({ laplacianVariance: GUIDANCE_THRESHOLDS.MIN_LAPLACIAN_VARIANCE - 1 })),
      'BLURRY',
    )
  })

  it('gives BLURRY priority over every framing/distance state', () => {
    const blurryTooFar = classifyFrame(
      metrics({ laplacianVariance: 5, centerCoverage: 0.01, coverage: 0.01, centroidOffset: 0.9 }),
    )
    assert.equal(blurryTooFar, 'BLURRY')
  })
})

describe('guidance stabilizer', () => {
  it('starts in the neutral ANALYZING state', () => {
    const stab = createGuidanceStabilizer()
    assert.equal(stab.displayed, 'ANALYZING')
  })

  it('does not switch the banner on the first sample', () => {
    let stab = createGuidanceStabilizer()
    stab = updateGuidance(stab, 'GOOD')
    assert.equal(stab.displayed, 'ANALYZING')
  })

  it('switches after the same raw state is seen on consecutive samples', () => {
    let stab = createGuidanceStabilizer()
    stab = updateGuidance(stab, 'GOOD')
    stab = updateGuidance(stab, 'GOOD')
    assert.equal(stab.displayed, 'GOOD')
  })

  it('ignores a single flicker frame between stable states', () => {
    let stab = createGuidanceStabilizer()
    stab = updateGuidance(stab, 'GOOD')
    stab = updateGuidance(stab, 'GOOD')
    stab = updateGuidance(stab, 'TOO_FAR') // one noisy frame
    assert.equal(stab.displayed, 'GOOD')
    stab = updateGuidance(stab, 'GOOD') // returns to stable state
    assert.equal(stab.displayed, 'GOOD')
    assert.equal(stab.candidate, null)
  })

  it('requires two consecutive warning samples before displaying the warning', () => {
    let stab = createGuidanceStabilizer()
    stab = updateGuidance(stab, 'BLURRY')
    stab = updateGuidance(stab, 'BLURRY')
    assert.equal(stab.displayed, 'BLURRY')

    stab = updateGuidance(stab, 'TOO_FAR')
    assert.equal(stab.displayed, 'BLURRY')
    stab = updateGuidance(stab, 'TOO_FAR')
    assert.equal(stab.displayed, 'TOO_FAR')
  })

  it('resets the candidate when the raw state repeats the displayed state', () => {
    let stab = createGuidanceStabilizer()
    stab = updateGuidance(stab, 'GOOD')
    stab = updateGuidance(stab, 'GOOD')
    stab = updateGuidance(stab, 'GOOD')
    assert.equal(stab.displayed, 'GOOD')
    assert.equal(stab.candidateCount, 0)
  })

  it('switches to UNAVAILABLE on repeated sampling failures', () => {
    let stab = createGuidanceStabilizer()
    stab = updateGuidance(stab, 'GOOD')
    stab = updateGuidance(stab, 'GOOD')
    stab = markGuidanceUnavailable(stab)
    assert.equal(stab.displayed, 'UNAVAILABLE')
  })
})

describe('guidance messages', () => {
  const expected: Record<GuidanceRawState, string> = {
    TOO_FAR: 'Move closer to the affected skin area.',
    GOOD: 'Good distance! Keep the affected area in focus.',
    TOO_CLOSE: 'Move slightly farther away to capture the complete affected area.',
    POOR_FRAMING: 'Position the affected skin area within the camera frame.',
    BLURRY: 'Hold your camera steady and focus on the affected area.',
  }

  it('maps every raw state to its exact spec message', () => {
    for (const [state, text] of Object.entries(expected)) {
      assert.equal(GUIDANCE_MESSAGES[state as GuidanceRawState].text, text)
      assert.equal(guidanceMessage(state as GuidanceRawState).text, text)
    }
  })

  it('gives every raw state a non-empty color and icon', () => {
    for (const message of Object.values(GUIDANCE_MESSAGES)) {
      assert.ok(message.color.startsWith('#') && message.color.length === 7)
      assert.ok(message.icon.length > 0)
    }
  })

  it('provides neutral messages for transient states', () => {
    assert.ok(guidanceMessage('ANALYZING').text.includes('Analyzing'))
    assert.ok(guidanceMessage('UNAVAILABLE').text.includes('unavailable'))
  })
})

describe('captureNeedsConfirmation', () => {
  it('warns before capture for every warning state', () => {
    for (const state of ['TOO_FAR', 'TOO_CLOSE', 'POOR_FRAMING', 'BLURRY'] as const) {
      assert.equal(captureNeedsConfirmation(state), true)
    }
  })

  it('captures directly when the view is good or guidance is not judgeable', () => {
    assert.equal(captureNeedsConfirmation('GOOD'), false)
    assert.equal(captureNeedsConfirmation('ANALYZING'), false)
    assert.equal(captureNeedsConfirmation('UNAVAILABLE'), false)
  })
})

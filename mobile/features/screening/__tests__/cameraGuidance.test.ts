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
    meanLuma: 120,
    darkFraction: 0,
    clippedBrightFraction: 0,
    coverage: 0.3,
    centerCoverage: 0.3,
    centroidOffset: 0.1,
    edgeTouch: false,
    subjectCoverage: 0.3,
    subjectCenterOffset: 0.1,
    subjectWidthFraction: 0.6,
    subjectHeightFraction: 0.6,
    subjectTouchesEdge: false,
    ...overrides,
  }
}

describe('classifyFrame', () => {
  it('classifies a sharp, centred, moderate-coverage frame as GOOD', () => {
    assert.equal(classifyFrame(metrics({})), 'GOOD')
  })

  it('classifies a tiny centre region as TOO_FAR', () => {
    assert.equal(
      classifyFrame(
        metrics({
          subjectCoverage: 0.01,
          coverage: 0.01,
          centerCoverage: 0.02,
          subjectWidthFraction: 0.1,
          subjectHeightFraction: 0.1,
        }),
      ),
      'TOO_FAR',
    )
  })

  it('classifies an intermediate subject size as GETTING_CLOSER', () => {
    assert.equal(
      classifyFrame(
        metrics({
          subjectCoverage: 0.04,
          subjectWidthFraction: 0.25,
          subjectHeightFraction: 0.25,
        }),
      ),
      'GETTING_CLOSER',
    )
  })

  it('classifies near-full-frame coverage as TOO_CLOSE', () => {
    assert.equal(classifyFrame(metrics({ subjectCoverage: 0.9 })), 'TOO_CLOSE')
  })

  it('classifies a subject filling both dimensions as TOO_CLOSE without edge touch', () => {
    assert.equal(
      classifyFrame(
        metrics({
          subjectCoverage: 0.5,
          subjectWidthFraction: 1,
          subjectHeightFraction: 1,
          subjectTouchesEdge: false,
        }),
      ),
      'TOO_CLOSE',
    )
  })

  it('does not warn solely because a close-up touches the frame boundaries', () => {
    assert.equal(
      classifyFrame(
        metrics({
          subjectCoverage: 0.4,
          subjectWidthFraction: 1,
          subjectHeightFraction: 0.5,
          subjectTouchesEdge: true,
        }),
      ),
      'GOOD',
    )
  })

  it('classifies an off-centre subject as POOR_FRAMING', () => {
    assert.equal(classifyFrame(metrics({ subjectCenterOffset: 0.6 })), 'POOR_FRAMING')
  })

  it('classifies a frame with no warm region as SUBJECT_NOT_DETECTED', () => {
    assert.equal(
      classifyFrame(
        metrics({
          subjectCoverage: 0,
          coverage: 0,
          centerCoverage: 0,
          subjectCenterOffset: 1,
          subjectWidthFraction: 0,
          subjectHeightFraction: 0,
        }),
      ),
      'SUBJECT_NOT_DETECTED',
    )
  })

  it('classifies a low-variance frame as BLURRY', () => {
    assert.equal(
      classifyFrame(metrics({ laplacianVariance: GUIDANCE_THRESHOLDS.MIN_LAPLACIAN_VARIANCE - 1 })),
      'BLURRY',
    )
  })

  it('classifies a dark frame as POOR_LIGHTING', () => {
    assert.equal(classifyFrame(metrics({ meanLuma: 40 })), 'POOR_LIGHTING')
  })

  it('classifies a mostly-dark frame as POOR_LIGHTING', () => {
    assert.equal(classifyFrame(metrics({ darkFraction: 0.8 })), 'POOR_LIGHTING')
  })

  it('classifies a mostly-clipped-bright frame as POOR_LIGHTING', () => {
    assert.equal(classifyFrame(metrics({ clippedBrightFraction: 0.7 })), 'POOR_LIGHTING')
  })

  it('gives POOR_LIGHTING priority over missing-subject/distance states', () => {
    assert.equal(
      classifyFrame(metrics({ meanLuma: 40, subjectCoverage: 0, subjectCenterOffset: 1 })),
      'POOR_LIGHTING',
    )
  })

  it('gives TOO_FAR priority over blur and framing warnings', () => {
    assert.equal(
      classifyFrame(
        metrics({ laplacianVariance: 5, subjectCoverage: 0.01, subjectCenterOffset: 0.9 }),
      ),
      'TOO_FAR',
    )
  })

  it('gives TOO_CLOSE priority over blur', () => {
    assert.equal(classifyFrame(metrics({ laplacianVariance: 5, subjectCoverage: 0.9 })), 'TOO_CLOSE')
  })

  it('gives POOR_FRAMING priority over blur', () => {
    assert.equal(
      classifyFrame(metrics({ laplacianVariance: 5, subjectCenterOffset: 0.6 })),
      'POOR_FRAMING',
    )
  })

  it('gives BLURRY priority over GETTING_CLOSER', () => {
    assert.equal(
      classifyFrame(metrics({ laplacianVariance: 5, subjectCoverage: 0.04 })),
      'BLURRY',
    )
  })

  it('accepts the good-coverage boundary as GOOD', () => {
    assert.equal(
      classifyFrame(metrics({ subjectCoverage: GUIDANCE_THRESHOLDS.GOOD_SUBJECT_COVERAGE })),
      'GOOD',
    )
  })
})

describe('guidance stabilizer', () => {
  it('starts in the neutral ANALYZING state', () => {
    const stab = createGuidanceStabilizer()
    assert.equal(stab.displayed, 'ANALYZING')
  })

  it('does not switch the banner on the first GOOD sample', () => {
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

  it('displays TOO_FAR immediately on the first sample', () => {
    let stab = createGuidanceStabilizer()
    stab = updateGuidance(stab, 'TOO_FAR')
    assert.equal(stab.displayed, 'TOO_FAR')
  })

  it('keeps TOO_FAR until two non-TOO_FAR samples confirm the exit', () => {
    let stab = createGuidanceStabilizer()
    stab = updateGuidance(stab, 'TOO_FAR')
    assert.equal(stab.displayed, 'TOO_FAR')

    stab = updateGuidance(stab, 'GOOD')
    assert.equal(stab.displayed, 'TOO_FAR')
    stab = updateGuidance(stab, 'GOOD')
    assert.equal(stab.displayed, 'GOOD')
  })

  it('ignores a single flicker frame between stable states', () => {
    let stab = createGuidanceStabilizer()
    stab = updateGuidance(stab, 'GOOD')
    stab = updateGuidance(stab, 'GOOD')
    stab = updateGuidance(stab, 'BLURRY') // one noisy frame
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

    stab = updateGuidance(stab, 'POOR_LIGHTING')
    assert.equal(stab.displayed, 'BLURRY')
    stab = updateGuidance(stab, 'POOR_LIGHTING')
    assert.equal(stab.displayed, 'POOR_LIGHTING')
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
    TOO_FAR: "Move closer to your dog's affected skin area.",
    GETTING_CLOSER: 'Getting closer...',
    GOOD: 'Good distance! Keep the affected skin area in focus.',
    TOO_CLOSE: 'Move slightly farther away.',
    POOR_FRAMING: 'Position the affected skin area within the camera frame.',
    BLURRY: 'Hold your camera steady and focus on the affected area.',
    SUBJECT_NOT_DETECTED: "Point your camera toward your dog's affected skin area.",
    POOR_LIGHTING: 'Improve the lighting so the affected area is visible.',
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
    for (const state of [
      'TOO_FAR',
      'TOO_CLOSE',
      'POOR_FRAMING',
      'BLURRY',
      'SUBJECT_NOT_DETECTED',
      'POOR_LIGHTING',
    ] as const) {
      assert.equal(captureNeedsConfirmation(state), true)
    }
  })

  it('captures directly when the view is good, improving, or not judgeable', () => {
    assert.equal(captureNeedsConfirmation('GOOD'), false)
    assert.equal(captureNeedsConfirmation('GETTING_CLOSER'), false)
    assert.equal(captureNeedsConfirmation('ANALYZING'), false)
    assert.equal(captureNeedsConfirmation('UNAVAILABLE'), false)
  })
})

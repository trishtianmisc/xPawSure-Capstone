import assert from 'node:assert/strict'
import { describe, it } from 'node:test'

import { evaluateRunGate, clampImageCount } from '../runGate.ts'
import { MAX_SCREENING_IMAGES, MIN_VALID_IMAGES } from '../../../ai/constants/screening.ts'

describe('evaluateRunGate', () => {
  it('allows screening with 5 valid images and no notice', () => {
    const result = evaluateRunGate(5, [])
    assert.equal(result.canRun, true)
    assert.equal(result.canRun && result.notice, null)
  })

  it('allows screening with 4 valid images and no notice', () => {
    const result = evaluateRunGate(4, [])
    assert.equal(result.canRun, true)
    assert.equal(result.canRun && result.notice, null)
  })

  it('allows screening with exactly 3 valid images plus an informational notice', () => {
    const result = evaluateRunGate(3, [])
    assert.equal(result.canRun, true)
    assert.ok(result.canRun)
    assert.ok(result.notice && result.notice.length > 0)
  })

  it('blocks screening with 2 valid images and asks for more', () => {
    const result = evaluateRunGate(2, [])
    assert.equal(result.canRun, false)
    assert.equal(result.canRun, false)
    assert.match(result.canRun === false ? result.reason : '', /1 more valid photo/)
  })

  it('blocks screening with 1 valid image', () => {
    const result = evaluateRunGate(1, [])
    assert.equal(result.canRun, false)
    assert.match(result.canRun === false ? result.reason : '', /2 more valid photos/)
  })

  it('blocks screening with 0 valid images', () => {
    const result = evaluateRunGate(0, [])
    assert.equal(result.canRun, false)
    assert.match(result.canRun === false ? result.reason : '', /at least 3/)
  })

  it('blocks while an image awaiting removal/replacement exists, even with enough valid images', () => {
    const result = evaluateRunGate(4, [2])
    assert.equal(result.canRun, false)
    const reason = result.canRun === false ? result.reason : ''
    assert.match(reason, /Image 3/)
    assert.match(reason, /Remove or replace/)
  })

  it('lists every failing image in the attention message', () => {
    const result = evaluateRunGate(5, [0, 4])
    assert.equal(result.canRun, false)
    const reason = result.canRun === false ? result.reason : ''
    assert.match(reason, /Images 1, 5/)
    assert.match(reason, /them/)
  })

  it('keeps the minimum at the documented constant', () => {
    assert.equal(MIN_VALID_IMAGES, 3)
    assert.equal(MAX_SCREENING_IMAGES, 5)
  })
})

describe('clampImageCount', () => {
  it('clamps into the 0..MAX range', () => {
    assert.equal(clampImageCount(0), 0)
    assert.equal(clampImageCount(3), 3)
    assert.equal(clampImageCount(9), MAX_SCREENING_IMAGES)
    assert.equal(clampImageCount(-2), 0)
  })
})

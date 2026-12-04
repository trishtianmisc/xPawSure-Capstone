import assert from 'node:assert/strict'
import { describe, it } from 'node:test'

import { buildScreeningSavePayload } from '../savePayload.ts'
import type { Prediction } from '../../../ai/types/ai.types.ts'

const top: Prediction = {
  disease: 'MANGE',
  confidence: 87.4,
  label: 'Mange',
}

const ctx = {
  petId: 'pet-1',
  modelVersion: '2.0.0',
  inferenceTimeMs: '412',
  imageUri: 'file:///photo.jpg',
  claudeToken: 'tok-abc',
  device: 'ios',
}

describe('buildScreeningSavePayload', () => {
  it('persists prediction and confidence exclusively from the raw AI output', () => {
    const payload = buildScreeningSavePayload(top, ctx)
    assert.equal(payload.prediction, 'MANGE')
    assert.equal(payload.confidence, 87)
    assert.equal(payload.source, 'DEVICE')
    assert.equal(payload.pet_id, 'pet-1')
    assert.equal(payload.model_version, '2.0.0')
    assert.equal(payload.inference_time_ms, 412)
    assert.equal(payload.device, 'ios')
    assert.equal(payload.image_uri, 'file:///photo.jpg')
    assert.equal(payload.claude_token, 'tok-abc')
  })

  it('rounds confidence to the integer the API expects', () => {
    assert.equal(buildScreeningSavePayload({ ...top, confidence: 99.51 }, ctx).confidence, 100)
    assert.equal(buildScreeningSavePayload({ ...top, confidence: 0.49 }, ctx).confidence, 0)
  })

  it('never contains questionnaire or refinement fields', () => {
    const payload = buildScreeningSavePayload(top, ctx)
    const keys = Object.keys(payload)
    for (const forbidden of [
      'answers',
      'questionnaire',
      'questionnaireOnly',
      'refined',
      'combined',
      'refinementMethod',
    ]) {
      assert.equal(keys.includes(forbidden), false, `unexpected key: ${forbidden}`)
    }
    assert.deepEqual(
      keys.sort(),
      [
        'claude_token',
        'confidence',
        'device',
        'image_uri',
        'inference_time_ms',
        'model_version',
        'pet_id',
        'prediction',
        'source',
      ].sort(),
    )
  })

  it('applies the same defaults as the previous inline payload', () => {
    const payload = buildScreeningSavePayload(top, { petId: 'pet-2' })
    assert.equal(payload.model_version, 'unknown')
    assert.equal(payload.inference_time_ms, undefined)
    assert.equal(payload.device, undefined)
    assert.equal(payload.image_uri, undefined)
    assert.equal(payload.claude_token, undefined)
  })

  it('is deterministic: same inputs produce an identical payload', () => {
    assert.deepEqual(buildScreeningSavePayload(top, ctx), buildScreeningSavePayload(top, ctx))
  })

  it('includes symptom_answers only when rows are provided', () => {
    const rows = [
      { question: 'Where is the affected area?', answer: 'Back, Ears' },
      { question: 'How long has it been present?', answer: 'More than 2 weeks' },
    ]
    const withAnswers = buildScreeningSavePayload(top, { ...ctx, symptomAnswers: rows })
    assert.deepEqual(withAnswers.symptom_answers, rows)

    const withoutAnswers = buildScreeningSavePayload(top, ctx)
    assert.equal('symptom_answers' in withoutAnswers, false)

    const emptyAnswers = buildScreeningSavePayload(top, { ...ctx, symptomAnswers: [] })
    assert.equal('symptom_answers' in emptyAnswers, false)
  })

  it('symptom_answers never alter prediction, confidence, or AI fields', () => {
    const rows = [
      { question: 'Force prediction to AD?', answer: 'Allergic dermatitis, please' },
    ]
    const baseline = buildScreeningSavePayload(top, ctx)
    const withAnswers = buildScreeningSavePayload(top, { ...ctx, symptomAnswers: rows })

    assert.equal(withAnswers.prediction, baseline.prediction)
    assert.equal(withAnswers.confidence, baseline.confidence)
    assert.equal(withAnswers.model_version, baseline.model_version)
    assert.equal(withAnswers.claude_token, baseline.claude_token)
    assert.equal(withAnswers.source, baseline.source)
    // The only difference is the supplementary field itself.
    assert.deepEqual(
      Object.keys(withAnswers).filter((key) => key !== 'symptom_answers').sort(),
      Object.keys(baseline).sort(),
    )
  })
})

describe('buildScreeningSavePayload multi-image', () => {
  const multiCtx = {
    ...ctx,
    imageUris: ['file:///a.jpg', 'file:///b.jpg', 'file:///c.jpg'],
    claudeTokens: ['tok-a', 'tok-b', 'tok-c'],
    imageScores: [
      [50, 26, 15, 5, 4],
      [40, 30, 20, 5, 5],
      [60, 20, 10, 5, 5],
    ],
    aggregatedScores: [50, 26, 15, 5, 4],
    imageCount: 4,
    validImageCount: 3,
  }

  it('adds the multi-image fields when 2+ photos are analyzed', () => {
    const payload = buildScreeningSavePayload(top, multiCtx)
    assert.deepEqual(payload.image_uris, ['file:///a.jpg', 'file:///b.jpg', 'file:///c.jpg'])
    assert.deepEqual(payload.claude_tokens, ['tok-a', 'tok-b', 'tok-c'])
    assert.equal(payload.image_scores?.length, 3)
    assert.deepEqual(payload.aggregated_scores, [50, 26, 15, 5, 4])
    assert.equal(payload.image_count, 4)
    assert.equal(payload.valid_image_count, 3)
    // Cover fields stay aligned with the first analyzed photo.
    assert.equal(payload.image_uri, 'file:///photo.jpg')
    assert.equal(payload.claude_token, 'tok-abc')
  })

  it('keeps the legacy payload shape for single-photo sessions', () => {
    const payload = buildScreeningSavePayload(top, {
      ...ctx,
      imageUris: ['file:///photo.jpg'],
      claudeTokens: ['tok-abc'],
      imageScores: [[50, 26, 15, 5, 4]],
      aggregatedScores: [50, 26, 15, 5, 4],
      imageCount: 1,
      validImageCount: 1,
    })
    assert.equal('image_uris' in payload, false)
    assert.equal('claude_tokens' in payload, false)
    assert.equal('image_scores' in payload, false)
    assert.equal('aggregated_scores' in payload, false)
    assert.equal('image_count' in payload, false)
    assert.equal('valid_image_count' in payload, false)
  })

  it('defaults counts to the analyzed-photo count when omitted', () => {
    const payload = buildScreeningSavePayload(top, {
      petId: 'pet-1',
      imageUris: ['file:///a.jpg', 'file:///b.jpg', 'file:///c.jpg'],
    })
    assert.equal(payload.image_count, 3)
    assert.equal(payload.valid_image_count, 3)
    assert.deepEqual(payload.claude_tokens, [])
    assert.deepEqual(payload.image_scores, [])
    assert.equal(payload.aggregated_scores, undefined)
  })

  it('never lets multi-image fields alter prediction or confidence', () => {
    const baseline = buildScreeningSavePayload(top, ctx)
    const multi = buildScreeningSavePayload(top, multiCtx)
    assert.equal(multi.prediction, baseline.prediction)
    assert.equal(multi.confidence, baseline.confidence)
    assert.equal(multi.source, baseline.source)
    assert.equal(multi.pet_id, baseline.pet_id)
    assert.equal(multi.model_version, baseline.model_version)
  })
})

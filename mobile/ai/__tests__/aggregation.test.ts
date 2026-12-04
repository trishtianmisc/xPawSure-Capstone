import assert from 'node:assert/strict'
import { describe, it } from 'node:test'

import { aggregateClassScores, meanOf, toPercentScore } from '../services/aggregation.ts'
import { SCREENING_CLASS_ORDER } from '../constants/classes.ts'

/**
 * Aggregation tests for the multi-image screening feature. These mirror the
 * verification matrix: five-class vector averaging, the denominator being the
 * actual number of valid images, and correct Top-3 ranking.
 */

const CLASS_ORDER = ['MANGE', 'BACTERIAL', 'FUNGAL']

describe('aggregateClassScores', () => {
  it('averages the five images from the spec example into the expected Top-3', () => {
    const perImage = [
      [0.60, 0.20, 0.10],
      [0.50, 0.25, 0.15],
      [0.40, 0.30, 0.20],
      [0.70, 0.15, 0.10],
      [0.30, 0.40, 0.20],
    ]

    const { aggregatedScores, predictions } = aggregateClassScores(perImage, CLASS_ORDER)

    assert.deepEqual(aggregatedScores, [50, 26, 15])
    assert.equal(predictions[0].disease, 'MANGE')
    assert.equal(predictions[0].confidence, 50)
    assert.equal(predictions[1].disease, 'BACTERIAL')
    assert.equal(predictions[1].confidence, 26)
    assert.equal(predictions[2].disease, 'FUNGAL')
    assert.equal(predictions[2].confidence, 15)
  })

  it('uses the actual number of valid images as the denominator (4 of 5)', () => {
    const four = [
      [0.60, 0.20, 0.10],
      [0.50, 0.25, 0.15],
      [0.40, 0.30, 0.20],
      [0.70, 0.15, 0.10],
    ]

    const { aggregatedScores } = aggregateClassScores(four, CLASS_ORDER)

    // Mange: (0.60+0.50+0.40+0.70)/4 = 0.55 — NOT divided by 5.
    assert.deepEqual(aggregatedScores, [55, 22.5, 13.75])
  })

  it('averages with a denominator of 3 when only three valid images exist', () => {
    const three = [
      [0.60, 0.20, 0.10],
      [0.50, 0.25, 0.15],
      [0.30, 0.45, 0.15],
    ]

    const { aggregatedScores } = aggregateClassScores(three, CLASS_ORDER)

    assert.equal(aggregatedScores[0], Math.round(((0.6 + 0.5 + 0.3) / 3) * 10000) / 100)
    assert.equal(aggregatedScores[1], Math.round(((0.2 + 0.25 + 0.45) / 3) * 10000) / 100)
    assert.equal(aggregatedScores[2], Math.round(((0.1 + 0.15 + 0.15) / 3) * 10000) / 100)
  })

  it('keeps every class score, not just the Top-1 label', () => {
    const perImage = [
      [0.7, 0.1, 0.1, 0.05, 0.05],
      [0.1, 0.7, 0.1, 0.05, 0.05],
    ]

    const { aggregatedScores, predictions } = aggregateClassScores(perImage, SCREENING_CLASS_ORDER)

    // Both averaged vectors keep all five classes; averaging never collapses
    // to a vote over Top-1 labels (which would have produced [50, 50, 0, 0, 0]
    // only coincidentally here — the assertion pins every class value).
    assert.equal(aggregatedScores.length, 5)
    assert.deepEqual(
      aggregatedScores,
      [40, 40, 10, 5, 5],
    )
    assert.equal(predictions.length, 5)
    assert.equal(predictions.filter((p) => p.confidence === 40).length, 2)
  })

  it('preserves the class index-to-name mapping of SCREENING_CLASS_ORDER', () => {
    const vector = [0.1, 0.2, 0.3, 0.25, 0.15]

    const { aggregatedScores } = aggregateClassScores([vector], SCREENING_CLASS_ORDER)

    assert.equal(aggregatedScores.length, SCREENING_CLASS_ORDER.length)
    SCREENING_CLASS_ORDER.forEach((label, index) => {
      assert.equal(aggregatedScores[index], toPercentScore(vector[index]), label)
    })
  })

  it('produces identical scores to a single image when only one image is supplied', () => {
    const single = [[0.42, 0.33, 0.25]]

    const { aggregatedScores, predictions } = aggregateClassScores(single, CLASS_ORDER)

    assert.deepEqual(aggregatedScores, [42, 33, 25])
    assert.equal(predictions[0].disease, 'MANGE')
    assert.equal(predictions[0].confidence, 42)
  })

  it('ranks the Top-3 in descending order regardless of class order', () => {
    const perImage = [
      [0.10, 0.55, 0.35],
      [0.15, 0.50, 0.35],
    ]

    const { predictions } = aggregateClassScores(perImage, CLASS_ORDER)

    const order = predictions.map((p) => p.disease)
    assert.deepEqual(order, ['BACTERIAL', 'FUNGAL', 'MANGE'])
    assert.ok(predictions[0].confidence >= predictions[1].confidence)
    assert.ok(predictions[1].confidence >= predictions[2].confidence)
  })

  it('sorts by aggregated score, never by a per-image ranking', () => {
    // Top-1 is MANGE in image 1 but BACTERIAL wins the overall average.
    const perImage = [
      [0.9, 0.05, 0.05],
      [0.1, 0.7, 0.2],
      [0.1, 0.6, 0.3],
    ]

    const { predictions } = aggregateClassScores(perImage, CLASS_ORDER)

    assert.equal(predictions[0].disease, 'BACTERIAL')
    assert.equal(predictions[1].disease, 'MANGE')
  })

  it('throws for an empty image list', () => {
    assert.throws(() => aggregateClassScores([], CLASS_ORDER), /at least one image/)
  })

  it('throws when a score vector does not match the class count', () => {
    assert.throws(
      () => aggregateClassScores([[0.5, 0.5]], CLASS_ORDER),
      /does not match class count/,
    )
  })
})

describe('meanOf', () => {
  it('returns the arithmetic mean', () => {
    // Floating-point tolerance: 0.2 + 0.4 + 0.6 is not exactly 1.2.
    assert.ok(Math.abs(meanOf([0.2, 0.4, 0.6]) - 0.4) < 1e-9)
    assert.equal(meanOf([1, 2, 3]), 2)
    assert.equal(meanOf([5]), 5)
  })

  it('throws for an empty list', () => {
    assert.throws(() => meanOf([]), /at least one value/)
  })
})

describe('toPercentScore', () => {
  it('rounds probabilities to two decimals on the percent scale', () => {
    assert.equal(toPercentScore(0.26), 26)
    assert.equal(toPercentScore(0.12345), 12.35)
    assert.equal(toPercentScore(1), 100)
  })
})

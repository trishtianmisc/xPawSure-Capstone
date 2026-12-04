import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { describe, it } from 'node:test'
import { fileURLToPath } from 'node:url'

import {
  imageValidationPrecaution,
  SCREENING_IMAGE_PRECAUTION_MESSAGE,
} from '../constants.ts'
import type { ClaudeImageSuitability } from '../types/index.ts'

const testsDir = dirname(fileURLToPath(import.meta.url))

function readSource(relativePath: string): string {
  return readFileSync(resolve(testsDir, relativePath), 'utf8')
}

const INVALID_SUITABILITIES: ClaudeImageSuitability[] = [
  'POOR_QUALITY',
  'NOT_DOG_SKIN',
  'SKIN_NOT_VISIBLE',
  'NO_VISIBLE_LESIONS',
  'WOUND_OR_INJURY',
  'UNCERTAIN',
]

describe('universal image precaution', () => {
  it('uses the exact owner-facing wording', () => {
    assert.equal(
      SCREENING_IMAGE_PRECAUTION_MESSAGE,
      "For best results, capture a clear, well-lit photo of your dog's skin. Keep the area centered and close enough to see the details.",
    )
  })

  it('maps every non-SUITABLE status to the same message', () => {
    for (const suitability of INVALID_SUITABILITIES) {
      assert.equal(
        imageValidationPrecaution(suitability),
        SCREENING_IMAGE_PRECAUTION_MESSAGE,
        `${suitability} must show the universal precaution`,
      )
    }
  })

  it('returns no precaution for a SUITABLE image', () => {
    assert.equal(imageValidationPrecaution('SUITABLE'), null)
  })
})

describe('screening screens use the shared precaution', () => {
  const captureScreen = readSource('../../../app/(owner)/pets/screening/index.tsx')
  const resultScreen = readSource('../../../app/(owner)/pets/screening/result.tsx')

  it('shows the universal message in Photo Tips and for invalid slots', () => {
    assert.match(captureScreen, /SCREENING_IMAGE_PRECAUTION_MESSAGE/)
    assert.match(captureScreen, /Photo Tips/)
    assert.doesNotMatch(captureScreen, /message:\s*gate\.screening_message/)
    assert.doesNotMatch(captureScreen, /Ensure good lighting on the affected area/)
    assert.doesNotMatch(captureScreen, /Take a close-up photo of the skin condition/)
    assert.doesNotMatch(captureScreen, /Blurred or poorly lit photos cannot be screened/)
  })

  it('keeps operational diagnostics separate from suitability feedback', () => {
    assert.match(captureScreen, /response\.detail/)
    assert.match(captureScreen, /Photo validation could not be completed/)
  })

  it('independently requires the abnormality, subject-scale, and lesion gate facts', () => {
    assert.match(captureScreen, /typeof gate\.abnormality_visible !== 'boolean'/)
    assert.match(captureScreen, /SUBJECT_SCALE_VALUES\.has\(gate\.subject_scale\)/)
    assert.match(captureScreen, /LESION_VISIBILITY_VALUES\.has\(gate\.lesion_visibility\)/)
  })

  it('renders the universal message in the result gate card', () => {
    assert.match(resultScreen, /imageValidationPrecaution/)
    assert.match(resultScreen, /SCREENING_IMAGE_PRECAUTION_MESSAGE/)
    assert.doesNotMatch(resultScreen, /No Dog Detected/)
    assert.doesNotMatch(resultScreen, /Skin Area Not Visible/)
    assert.doesNotMatch(resultScreen, />\{gateFindings\.screening_message\}</)
  })

  it('keeps valid-only inference and the valid/invalid indicators', () => {
    assert.match(captureScreen, /s\.status === 'valid'/)
    assert.match(captureScreen, /'Valid' : 'Invalid'/)
    assert.match(captureScreen, /validSlots\.length/)
  })
})

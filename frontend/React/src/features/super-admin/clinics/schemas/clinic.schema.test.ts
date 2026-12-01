import { clinicSchema } from './clinic.schema'

describe('clinicSchema', () => {
  it('does not include a clinic license number in create values', () => {
    const result = clinicSchema.safeParse({
      name: 'Happy Paws Veterinary Clinic',
      email: 'clinic@example.com',
      license_number: 'LDN-2026-001',
    })

    expect(result.success).toBe(true)
    if (result.success) {
      expect(result.data).not.toHaveProperty('license_number')
    }
  })
})

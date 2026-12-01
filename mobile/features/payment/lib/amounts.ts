/** Mirrors PaymentService.DOWN_PAYMENT_RATE (40%) on the backend. */
export const DOWN_PAYMENT_RATE = 0.4

/** 40% of the consultation fee, rounded to centavos. */
export function downPaymentAmount(fee: number): number {
  return Math.round(Number(fee || 0) * DOWN_PAYMENT_RATE * 100) / 100
}

/** The 60% the owner settles at the clinic. */
export function remainingBalance(fee: number): number {
  return Math.max(Number(fee || 0) - downPaymentAmount(fee), 0)
}

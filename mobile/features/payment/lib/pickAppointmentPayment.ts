import type { Payment } from '../types'

/**
 * The payment that represents an appointment's consultation fee.
 *
 * One appointment can own several payment records (a failed or expired
 * checkout followed by a retry), so a settled PAID record always wins; a
 * refunded fee is next (the appointment's money is no longer with the
 * clinic), then an in-flight PENDING checkout, and anything else as-is.
 */
export function pickAppointmentPayment(
  payments: readonly Payment[],
): Payment | null {
  // BALANCE rows are the 50% collected at check-in; receipts and payment
  // actions always describe the linked down/full fee payment instead.
  const fees = payments.filter((payment) => payment.kind !== 'BALANCE')

  const paid = fees.find((payment) => payment.status === 'PAID')
  if (paid) return paid

  const refunded = fees.find((payment) => payment.status === 'REFUNDED')
  if (refunded) return refunded

  const pending = fees.find((payment) => payment.status === 'PENDING')
  if (pending) return pending

  return fees[0] ?? null
}

/** Pick the balance receipt independently of the down/full-fee receipt. */
export function pickAppointmentBalancePayment(
  payments: readonly Payment[],
): Payment | null {
  const balances = payments.filter((payment) => payment.kind === 'BALANCE')
  return (
    balances.find((payment) => payment.status === 'PAID') ??
    balances.find((payment) => payment.status === 'PENDING') ??
    balances[0] ??
    null
  )
}

import { useState } from 'react'

import { Modal } from '../../../components/ui/Modal'
import type { PaymentMethod } from '../../payments/types/payment.types'

const METHODS: { value: PaymentMethod; label: string }[] = [
  { value: 'CASH', label: 'Cash' },
  { value: 'GCASH', label: 'GCash' },
  { value: 'CARD', label: 'Card' },
]

interface CheckInPaymentModalProps {
  open: boolean
  onClose: () => void
  onConfirm: (method: PaymentMethod) => void
  isPending?: boolean
  petName?: string
}

/** Asks the desk to confirm the visit is fully paid before check-in. */
export function CheckInPaymentModal({
  open,
  onClose,
  onConfirm,
  isPending = false,
  petName,
}: CheckInPaymentModalProps) {
  const [step, setStep] = useState<'ask' | 'method'>('ask')
  const [method, setMethod] = useState<PaymentMethod | null>(null)
  const [wasOpen, setWasOpen] = useState(open)

  if (open !== wasOpen) {
    setWasOpen(open)
    if (open) {
      setStep('ask')
      setMethod(null)
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="Check in patient" widthClassName="max-w-md">
      {step === 'ask' ? (
        <>
          <p className="text-sm text-stone-700 dark:text-stone-200">
            Has the pet owner paid the full amount{petName ? ` for ${petName}` : ''}?
          </p>
          <p className="mt-2 text-sm text-stone-500 dark:text-stone-400">
            Confirm the remaining balance has been collected before checking in.
          </p>
          <div className="mt-5 flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50 dark:border-stone-600 dark:text-stone-200 dark:hover:bg-stone-700"
            >
              No, not yet
            </button>
            <button
              type="button"
              onClick={() => setStep('method')}
              className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800"
            >
              Yes, paid in full
            </button>
          </div>
        </>
      ) : (
        <>
          <p className="text-sm text-stone-700 dark:text-stone-200">
            How was the payment made?
          </p>
          <div className="mt-3 grid gap-2">
            {METHODS.map((option) => (
              <label
                key={option.value}
                className={`flex cursor-pointer items-center gap-3 rounded-lg border px-3 py-2.5 text-sm font-medium transition ${
                  method === option.value
                    ? 'border-emerald-600 bg-emerald-50 text-emerald-800 dark:border-emerald-500 dark:bg-emerald-900/30 dark:text-emerald-300'
                    : 'border-stone-300 text-stone-700 hover:bg-stone-50 dark:border-stone-600 dark:text-stone-200 dark:hover:bg-stone-700'
                }`}
              >
                <input
                  type="radio"
                  name="balance-method"
                  value={option.value}
                  checked={method === option.value}
                  onChange={() => setMethod(option.value)}
                  className="accent-emerald-700"
                />
                {option.label}
              </label>
            ))}
          </div>
          <div className="mt-5 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setStep('ask')}
              className="rounded-lg border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50 dark:border-stone-600 dark:text-stone-200 dark:hover:bg-stone-700"
            >
              Back
            </button>
            <button
              type="button"
              disabled={!method || isPending}
              onClick={() => method && onConfirm(method)}
              className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
            >
              {isPending ? 'Checking in...' : 'Check in patient'}
            </button>
          </div>
        </>
      )}
    </Modal>
  )
}

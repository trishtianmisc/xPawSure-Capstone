import { Modal } from '../../../components/ui/Modal'

interface CheckInPaymentModalProps {
  open: boolean
  onClose: () => void
  onConfirm: () => void
  isPending?: boolean
  petName?: string
}

/** Confirms check-in after payment has already been recorded. */
export function CheckInPaymentModal({
  open,
  onClose,
  onConfirm,
  isPending = false,
  petName,
}: CheckInPaymentModalProps) {
  return (
    <Modal open={open} onClose={onClose} title="Check in patient" widthClassName="max-w-md">
      <p className="text-sm text-stone-700 dark:text-stone-200">
        Check in{petName ? ` ${petName}` : ' this patient'} now?
      </p>
      <p className="mt-2 text-sm text-stone-500 dark:text-stone-400">
        The appointment balance is recorded as paid.
      </p>
      <div className="mt-5 flex justify-end gap-2">
        <button
          type="button"
          onClick={onClose}
          disabled={isPending}
          className="rounded-lg border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50 disabled:opacity-50 dark:border-stone-600 dark:text-stone-200 dark:hover:bg-stone-700"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={onConfirm}
          disabled={isPending}
          className="rounded-lg bg-amber-700 px-4 py-2 text-sm font-semibold text-white hover:bg-amber-800 disabled:opacity-50"
        >
          {isPending ? 'Checking in…' : 'Check In'}
        </button>
      </div>
    </Modal>
  )
}

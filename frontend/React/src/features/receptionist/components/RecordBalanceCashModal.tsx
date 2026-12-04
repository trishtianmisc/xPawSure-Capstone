import { Modal } from '../../../components/ui/Modal'

interface RecordBalanceCashModalProps {
  open: boolean
  onClose: () => void
  onConfirm: () => void
  isPending?: boolean
  petName?: string
  amount?: number
}

export function RecordBalanceCashModal({
  open,
  onClose,
  onConfirm,
  isPending = false,
  petName,
  amount,
}: RecordBalanceCashModalProps) {
  return (
    <Modal open={open} onClose={onClose} title="Record cash payment" widthClassName="max-w-md">
      <p className="text-sm text-stone-700 dark:text-stone-200">
        Confirm that the remaining balance{petName ? ` for ${petName}` : ''} was collected in cash
        {amount !== undefined ? ` (₱${Number(amount).toFixed(2)})` : ''}.
      </p>
      <p className="mt-2 text-sm text-stone-500 dark:text-stone-400">
        This records the payment only. The patient will not be checked in yet.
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
          className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
        >
          {isPending ? 'Recording…' : 'Paid using Cash'}
        </button>
      </div>
    </Modal>
  )
}

import { MaterialCommunityIcons } from '@expo/vector-icons'
import { useEffect, useMemo, useState } from 'react'
import * as Linking from 'expo-linking'
import { useQueryClient } from '@tanstack/react-query'
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native'

import { apiErrorMessage } from '../../../src/utils/error'
import { useTheme, type AppColors } from '../../../src/context/ThemeContext'
import { font } from '../../../src/theme/typography'
import * as paymentService from '../../../src/services/payment'
import { useCancelPayment } from '../hooks/useCancelPayment'
import { usePayment } from '../hooks/usePayment'
import { formatMoney } from '../lib/format'
import { OWNER_METHODS } from '../lib/methods'
import { PAYMENT_PRESENTATION } from '../lib/presentation'
import type { OwnerPaymentMethod, Payment } from '../types'

interface BalancePaymentCardProps {
  appointmentId: string
  amount: number
  currency: string
  payment: Payment | null
  canPay: boolean
}

export function BalancePaymentCard({
  appointmentId,
  amount,
  currency,
  payment,
  canPay,
}: BalancePaymentCardProps) {
  const { colors } = useTheme()
  const styles = useMemo(() => createStyles(colors), [colors])
  const queryClient = useQueryClient()
  const [method, setMethod] = useState<OwnerPaymentMethod>('GCASH')
  const [checkout, setCheckout] = useState<Payment | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [isCreating, setIsCreating] = useState(false)
  const cancelPayment = useCancelPayment()
  const seeded = checkout ?? payment
  const { data: livePayment, refetch } = usePayment(seeded?.pay_id ?? null, seeded ?? undefined)
  const active = livePayment ?? seeded
  const isPaid = active?.status === 'PAID'
  const isPending = active?.status === 'PENDING'
  const settledReceipt = payment?.status === 'PAID' ? payment : active?.status === 'PAID' ? active : null

  useEffect(() => {
    if (!active || !['PAID', 'VOID', 'FAILED', 'EXPIRED', 'REFUNDED'].includes(active.status)) return
    if (active.status === 'PAID') {
      void queryClient.invalidateQueries({ queryKey: ['appointment'] })
    }
    void queryClient.invalidateQueries({ queryKey: ['payments', 'appointment', appointmentId] })
  }, [active, appointmentId, queryClient])

  async function openCheckout(url: string | null) {
    if (!url) {
      setError('The checkout link is not ready yet. Please try again.')
      return
    }
    try {
      await Linking.openURL(url)
    } catch {
      setError('Could not open checkout. Tap “Open checkout page” to retry.')
    }
  }

  async function pay() {
    setError(null)
    if (isPaid) return
    if (isPending && active?.checkout_url) {
      await openCheckout(active.checkout_url)
      return
    }
    setIsCreating(true)
    try {
      const created = await paymentService.createBalanceCheckout(appointmentId, method)
      setCheckout(created)
      await openCheckout(created.checkout_url)
      void queryClient.invalidateQueries({ queryKey: ['payments', 'appointment', appointmentId] })
    } catch (cause) {
      setError(apiErrorMessage(cause))
    } finally {
      setIsCreating(false)
    }
  }

  async function cancel() {
    if (!active || active.status !== 'PENDING') return
    try {
      await cancelPayment.mutateAsync(active.pay_id)
      setCheckout(null)
      void queryClient.invalidateQueries({ queryKey: ['payments', 'appointment', appointmentId] })
    } catch (cause) {
      setError(apiErrorMessage(cause))
    }
  }

  const status = settledReceipt?.status ?? active?.status
  const statusPresentation = status ? PAYMENT_PRESENTATION[status] : null

  return (
    <View style={styles.card}>
      <View style={styles.header}>
        <View style={styles.headerCopy}>
          <Text style={styles.eyebrow}>REMAINING BALANCE</Text>
          <Text style={styles.title}>{settledReceipt ? 'Balance paid' : 'Pay balance now (optional)'}</Text>
        </View>
        {statusPresentation ? (
          <View style={[styles.pill, { backgroundColor: statusPresentation.bg }]}>
            <Text style={[styles.pillText, { color: statusPresentation.text }]}>
              {statusPresentation.label}
            </Text>
          </View>
        ) : null}
      </View>

      <Text style={styles.amount}>{formatMoney(settledReceipt?.amount ?? active?.amount ?? amount, currency)}</Text>

      {settledReceipt ? (
        <View style={styles.receipt}>
          <View style={styles.receiptRow}>
            <Text style={styles.label}>Method</Text>
            <Text style={styles.value}>{settledReceipt.method}</Text>
          </View>
          <View style={styles.receiptRow}>
            <Text style={styles.label}>Reference</Text>
            <Text style={styles.value}>{settledReceipt.reference_no}</Text>
          </View>
          {settledReceipt.paid_at ? (
            <View style={styles.receiptRow}>
              <Text style={styles.label}>Paid</Text>
              <Text style={styles.value}>{new Date(settledReceipt.paid_at).toLocaleString()}</Text>
            </View>
          ) : null}
        </View>
      ) : payment?.status === 'REFUNDED' ? (
        <View style={styles.receipt}>
          <Text style={styles.note}>This balance payment was refunded.</Text>
          <View style={styles.receiptRow}>
            <Text style={styles.label}>Reference</Text>
            <Text style={styles.value}>{payment.reference_no}</Text>
          </View>
          {payment.refund_reference ? (
            <View style={styles.receiptRow}>
              <Text style={styles.label}>Refund reference</Text>
              <Text style={styles.value}>{payment.refund_reference}</Text>
            </View>
          ) : null}
        </View>
      ) : isPending ? (
        <View style={styles.actions}>
          <Text style={styles.note}>Checkout is pending. It will show as paid only after the provider confirms it.</Text>
          <View style={styles.receiptRow}>
            <Text style={styles.label}>Reference</Text>
            <Text style={styles.value}>{active?.reference_no}</Text>
          </View>
          <Pressable accessibilityRole="button" onPress={() => void pay()} style={styles.primaryButton}>
            <Text style={styles.primaryText}>Open checkout page</Text>
          </Pressable>
          <Pressable accessibilityRole="button" onPress={() => void refetch()} style={styles.secondaryButton}>
            <Text style={styles.secondaryText}>Check payment status</Text>
          </Pressable>
          <Pressable
            accessibilityRole="button"
            disabled={cancelPayment.isPending}
            onPress={() => void cancel()}
            style={styles.secondaryButton}
          >
            <Text style={styles.secondaryText}>{cancelPayment.isPending ? 'Cancelling…' : 'Cancel checkout'}</Text>
          </Pressable>
        </View>
      ) : canPay ? (
        <View style={styles.actions}>
          <Text style={styles.note}>Pay online now or pay the balance at the clinic.</Text>
          <View style={styles.methods}>
            {OWNER_METHODS.map((option) => (
              <Pressable
                key={option.value}
                accessibilityRole="button"
                accessibilityState={{ selected: method === option.value }}
                onPress={() => setMethod(option.value)}
                style={[styles.method, method === option.value && styles.methodSelected]}
              >
                <Text style={[styles.methodText, method === option.value && styles.methodTextSelected]}>
                  {option.label}
                </Text>
              </Pressable>
            ))}
          </View>
          <Pressable
            accessibilityRole="button"
            disabled={isCreating}
            onPress={() => void pay()}
            style={[styles.primaryButton, isCreating && styles.disabled]}
          >
            {isCreating ? <ActivityIndicator color="#FFFFFF" /> : <Text style={styles.primaryText}>Pay balance</Text>}
          </Pressable>
        </View>
      ) : (
        <Text style={styles.note}>No balance payment is currently available for this appointment.</Text>
      )}
      {error ? (
        <View style={styles.errorRow}>
          <MaterialCommunityIcons color={colors.error} name="alert-circle-outline" size={16} />
          <Text style={styles.error}>{error}</Text>
        </View>
      ) : null}
    </View>
  )
}

const createStyles = (colors: AppColors) => StyleSheet.create({
  card: { backgroundColor: colors.surface, borderColor: colors.border, borderRadius: 14, borderWidth: 1, gap: 12, padding: 16 },
  header: { alignItems: 'center', flexDirection: 'row', justifyContent: 'space-between', gap: 8 },
  headerCopy: { flex: 1, gap: 3 },
  eyebrow: { ...font.bold, color: colors.textMuted, fontSize: 11, letterSpacing: 0.6 },
  title: { ...font.extrabold, color: colors.text, fontSize: 15 },
  pill: { borderRadius: 999, paddingHorizontal: 10, paddingVertical: 5 },
  pillText: { ...font.bold, fontSize: 11 },
  amount: { ...font.extrabold, color: colors.text, fontSize: 24 },
  actions: { gap: 10 },
  note: { ...font.regular, color: colors.textSecondary, fontSize: 13, lineHeight: 18 },
  methods: { flexDirection: 'row', gap: 8 },
  method: { alignItems: 'center', borderColor: colors.border, borderRadius: 10, borderWidth: 1, flex: 1, padding: 10 },
  methodSelected: { backgroundColor: colors.primary, borderColor: colors.primary },
  methodText: { ...font.semibold, color: colors.text, fontSize: 13 },
  methodTextSelected: { color: '#FFFFFF' },
  primaryButton: { alignItems: 'center', backgroundColor: colors.primary, borderRadius: 10, justifyContent: 'center', minHeight: 44, paddingHorizontal: 14 },
  primaryText: { ...font.bold, color: '#FFFFFF', fontSize: 14 },
  secondaryButton: { alignItems: 'center', borderColor: colors.border, borderRadius: 10, borderWidth: 1, padding: 10 },
  secondaryText: { ...font.semibold, color: colors.text, fontSize: 13 },
  disabled: { opacity: 0.55 },
  receipt: { gap: 9 },
  receiptRow: { flexDirection: 'row', justifyContent: 'space-between', gap: 10 },
  label: { ...font.regular, color: colors.textSecondary, fontSize: 13 },
  value: { ...font.semibold, color: colors.text, flexShrink: 1, fontSize: 13, textAlign: 'right' },
  errorRow: { alignItems: 'center', flexDirection: 'row', gap: 6 },
  error: { ...font.regular, color: colors.error, flex: 1, fontSize: 12 },
})

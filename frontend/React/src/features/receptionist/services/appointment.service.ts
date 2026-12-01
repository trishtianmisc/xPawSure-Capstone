import http from '../../../services/http'
import type { PaymentMethod } from '../../payments/types/payment.types'
import type {
  AppointmentDetail,
  AppointmentListResponse,
} from '../types/receptionist.types'

export async function listAppointments(params: {
  date?: string
  date_from?: string
  date_to?: string
  status?: string
  vet_id?: string
  pet_id?: string
  search?: string
  overdue?: string
  has_request?: string
  sort?: string
  page?: number
  page_size?: number
}): Promise<AppointmentListResponse> {
  const { data } = await http.get('/appointments/', { params })
  return data
}

export async function getAppointmentDetail(aptId: string): Promise<AppointmentDetail> {
  const { data } = await http.get(`/appointments/${aptId}/`)
  return data
}

export async function updateAppointmentStatus(
  aptId: string,
  status: string,
  cancellationReason?: string,
  balanceConfirmed?: boolean,
  balanceMethod?: PaymentMethod,
): Promise<AppointmentDetail> {
  const payload: Record<string, string | boolean> = { apt_status: status }
  if (cancellationReason) {
    payload.cancellation_reason = cancellationReason
  }
  if (balanceConfirmed !== undefined) {
    payload.balance_confirmed = balanceConfirmed
  }
  if (balanceMethod) {
    payload.balance_method = balanceMethod
  }
  const { data } = await http.patch(`/appointments/${aptId}/`, payload)
  return data
}

export async function confirmFollowUp(
  aptId: string,
  slotId: string,
): Promise<AppointmentDetail> {
  const { data } = await http.post(`/appointments/${aptId}/confirm-follow-up/`, {
    slot_id: slotId,
  })
  return data
}

export async function declineVetRequest(
  aptId: string,
  note: string,
): Promise<AppointmentDetail> {
  const { data } = await http.post(`/appointments/${aptId}/request/decline/`, {
    note,
  })
  return data
}

export async function rescheduleAppointment(
  aptId: string,
  slotId: string,
): Promise<AppointmentDetail> {
  const { data } = await http.post(`/appointments/${aptId}/reschedule/`, {
    slot_id: slotId,
  })
  return data
}

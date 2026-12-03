import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { formatDateTime, formatPhone } from '../../../utils/format'
import { useClinicSettings } from '../../clinic-profile/hooks/useClinicSettings'
import {
  usePetDetail,
  usePetHistory,
  useRemindVaccination,
} from '../hooks/usePets'
import type {
  AppointmentHistoryItem,
  PetDetail,
  PetHistory,
  VaccinationRecord,
} from '../types/receptionist.types'
import { PetDetailPage } from './PetDetailPage'

vi.mock('../hooks/usePets', () => ({
  usePetDetail: vi.fn(),
  usePetHistory: vi.fn(),
  useRemindVaccination: vi.fn(),
}))

vi.mock('../../clinic-profile/hooks/useClinicSettings', () => ({
  useClinicSettings: vi.fn(),
}))

const TIME_ZONE = 'Asia/Manila'

function isoFromNow(days: number): string {
  return new Date(Date.now() + days * 86_400_000).toISOString()
}

const pet: PetDetail = {
  id: 'pet-1',
  name: 'Rex',
  sex: 'MALE',
  breed_id: 'breed-1',
  breed_name: 'Shih Tzu',
  date_of_birth: '2021-03-04',
  weight: 12.5,
  color: 'Cream',
  microchip_number: 'MC-1',
  profile_picture: null,
  qr_code: 'QR-1',
  qr_code_url: null,
  created_at: '2026-01-05T10:00:00+08:00',
  owner_name: 'Olga Owner',
  last_visit_date: '2026-10-01',
  next_appointment_date: null,
  owner: {
    name: 'Olga Owner',
    phone: '+639171234567',
    email: 'olga.owner@example.com',
  },
}

// Newest-first, as the API returns them: the far visit is stored before the
// nearer one, a cancelled visit is ahead of both, and a past visit trails.
const nearAppointment = isoFromNow(2)
const farAppointment = isoFromNow(9)

const appointments: AppointmentHistoryItem[] = [
  {
    apt_id: 'apt-far',
    apt_scheduled_at: farAppointment,
    apt_type: 'FOLLOW_UP',
    apt_status: 'CONFIRMED',
    vet_name: 'Vera Vet',
  },
  {
    apt_id: 'apt-cancelled',
    apt_scheduled_at: isoFromNow(4),
    apt_type: 'CONSULTATION',
    apt_status: 'CANCELLED',
    vet_name: 'Vera Vet',
  },
  {
    apt_id: 'apt-near',
    apt_scheduled_at: nearAppointment,
    apt_type: 'CONSULTATION',
    apt_status: 'PENDING',
    vet_name: 'Vince Vet',
  },
  {
    apt_id: 'apt-past',
    apt_scheduled_at: isoFromNow(-6),
    apt_type: 'CONSULTATION',
    apt_status: 'COMPLETED',
    vet_name: 'Vera Vet',
  },
]

const history: PetHistory = {
  vaccinations: [
    {
      id: 'vac-1',
      consultation_id: null,
      pet_id: 'pet-1',
      pet_name: 'Rex',
      veterinarian: 'Vera Vet',
      name: 'Rabies',
      brand: 'Nobivac',
      batch_no: null,
      series_id: 'series-1',
      is_latest_in_series: true,
      dose: '1 ml',
      route: 'SUBCUTANEOUS',
      date_given: '2026-01-15',
      next_due: '2027-01-15',
      notes: null,
      source: 'VET',
      created_at: '2026-01-15T10:00:00+08:00',
      due_status: null,
      owner_reminded: false,
    },
  ],
  appointments,
}

function historyWith(vaccinations: VaccinationRecord[]): PetHistory {
  return { ...history, vaccinations }
}

function vaccination(
  overrides: Partial<VaccinationRecord> = {},
): VaccinationRecord {
  return { ...history.vaccinations[0], ...overrides }
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/receptionist/pets/pet-1']}>
      <Routes>
        <Route element={<PetDetailPage />} path="/receptionist/pets/:id" />
        <Route element={<div>patients list</div>} path="/receptionist/pets" />
        <Route
          element={<div>appointment detail</div>}
          path="/receptionist/appointments/:id"
        />
      </Routes>
    </MemoryRouter>,
  )
}

describe('PetDetailPage', () => {
  beforeEach(() => {
    vi.mocked(usePetDetail).mockReturnValue({
      data: pet,
      isLoading: false,
      error: null,
      refetch: vi.fn(),
      isFetching: false,
    } as unknown as ReturnType<typeof usePetDetail>)
    vi.mocked(usePetHistory).mockReturnValue({
      data: history,
      isLoading: false,
      error: null,
      refetch: vi.fn(),
      isFetching: false,
    } as unknown as ReturnType<typeof usePetHistory>)
    vi.mocked(useClinicSettings).mockReturnValue({
      data: { timezone: TIME_ZONE },
    } as unknown as ReturnType<typeof useClinicSettings>)
    vi.mocked(useRemindVaccination).mockReturnValue({
      isPending: false,
      variables: undefined,
      mutate: vi.fn(),
    } as unknown as ReturnType<typeof useRemindVaccination>)
  })

  it('lays out summary tiles, owner contact, patient details, and history', () => {
    renderPage()

    for (const label of ['Appointments', 'Vaccinations', 'Next appointment']) {
      expect(screen.getByText(label)).toBeInTheDocument()
    }
    for (const heading of [
      'Owner',
      'Patient details',
      'Vaccination history',
      'Appointment history',
    ]) {
      expect(screen.getByRole('heading', { name: heading })).toBeInTheDocument()
    }
    expect(screen.getByText(formatPhone(pet.owner?.phone))).toBeInTheDocument()
    expect(screen.getByText('olga.owner@example.com')).toBeInTheDocument()
    expect(screen.getByText('Shih Tzu')).toBeInTheDocument()
    expect(screen.getByText('Rabies')).toBeInTheDocument()

    expect(
      screen.getByRole('link', { name: /back to patients/i }),
    ).toHaveAttribute('href', '/receptionist/pets')
  })

  it('drops the clinical sections the desk is not allowed to read', () => {
    renderPage()

    for (const hidden of [
      'Consultations',
      'Prescriptions',
      'AI Screenings',
      'AI Screening',
      'Diagnosis',
      'Subjective',
      'Prescription',
    ]) {
      expect(screen.queryByText(hidden)).toBeNull()
    }
  })

  it('shows the earliest upcoming appointment, not the newest in the array', () => {
    renderPage()

    const nearText = formatDateTime(nearAppointment, TIME_ZONE)
    const farText = formatDateTime(farAppointment, TIME_ZONE)

    // The earliest visit appears in the tile and its own history row; the far
    // one only ever appears in the history table.
    expect(screen.getAllByText(nearText)).toHaveLength(2)
    expect(screen.getAllByText(farText)).toHaveLength(1)
  })

  it('navigates to the appointment when a history row is clicked', () => {
    renderPage()

    fireEvent.click(screen.getAllByText('Completed')[0])

    expect(screen.getByText('appointment detail')).toBeInTheDocument()
  })

  it('offers Remind owner only on rows the server marks as due', () => {
    vi.mocked(usePetHistory).mockReturnValue({
      data: historyWith([
        vaccination({ id: 'vac-due', due_status: 'DUE_SOON' }),
        vaccination({ id: 'vac-ok', due_status: null }),
      ]),
      isLoading: false,
      error: null,
      refetch: vi.fn(),
      isFetching: false,
    } as unknown as ReturnType<typeof usePetHistory>)

    renderPage()

    expect(screen.getAllByRole('button', { name: 'Remind owner' })).toHaveLength(1)
  })

  it('shows Sent instead of the button once the owner has been reminded', () => {
    vi.mocked(usePetHistory).mockReturnValue({
      data: historyWith([
        vaccination({ id: 'vac-due', due_status: 'DUE_SOON', owner_reminded: true }),
      ]),
      isLoading: false,
      error: null,
      refetch: vi.fn(),
      isFetching: false,
    } as unknown as ReturnType<typeof usePetHistory>)

    renderPage()

    expect(screen.queryByRole('button', { name: 'Remind owner' })).toBeNull()
    expect(screen.getByText('Sent ✓')).toBeInTheDocument()
  })

  it('posts to the remind endpoint when the button is clicked', () => {
    const mutate = vi.fn()
    vi.mocked(useRemindVaccination).mockReturnValue({
      isPending: false,
      variables: undefined,
      mutate,
    } as unknown as ReturnType<typeof useRemindVaccination>)
    vi.mocked(usePetHistory).mockReturnValue({
      data: historyWith([
        vaccination({ id: 'vac-due', due_status: 'DUE_SOON' }),
      ]),
      isLoading: false,
      error: null,
      refetch: vi.fn(),
      isFetching: false,
    } as unknown as ReturnType<typeof usePetHistory>)

    renderPage()

    fireEvent.click(screen.getByRole('button', { name: 'Remind owner' }))

    expect(mutate).toHaveBeenCalledTimes(1)
    expect(mutate.mock.calls[0][0]).toEqual({ vacId: 'vac-due' })
  })

  it('renders badges from the server-computed due status', () => {
    vi.mocked(usePetHistory).mockReturnValue({
      data: historyWith([
        vaccination({ id: 'vac-soon', due_status: 'DUE_SOON', next_due: isoFromNow(5) }),
        vaccination({ id: 'vac-late', due_status: 'OVERDUE', next_due: isoFromNow(-3) }),
        vaccination({ id: 'vac-current', due_status: null, next_due: isoFromNow(60) }),
        vaccination({ id: 'vac-ancient', due_status: null, next_due: isoFromNow(-200) }),
      ]),
      isLoading: false,
      error: null,
      refetch: vi.fn(),
      isFetching: false,
    } as unknown as ReturnType<typeof usePetHistory>)

    renderPage()

    expect(screen.getByText('Due soon')).toBeInTheDocument()
    expect(screen.getAllByText('Overdue')).toHaveLength(2)
    expect(screen.getByText('Up to date')).toBeInTheDocument()
  })
})


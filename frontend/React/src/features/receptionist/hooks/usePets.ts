import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useToast } from '../../../components/ui/ToastContext'
import { apiErrorMessage } from '../../../utils/error'
import {
  listPets,
  getPetDetail,
  getPetHistory,
  remindVaccination,
  updatePet,
} from '../services/pet.service'

export function usePets(
  params: {
    search?: string
    owner_id?: string
    scope?: string
    page?: number
    page_size?: number
  },
  options?: { enabled?: boolean },
) {
  return useQuery({
    queryKey: ['receptionist', 'pets', params],
    queryFn: () => listPets(params),
    staleTime: 30_000,
    enabled: options?.enabled ?? true,
  })
}

export function usePetDetail(petId: string) {
  return useQuery({
    queryKey: ['receptionist', 'pet', petId],
    queryFn: () => getPetDetail(petId),
    enabled: !!petId,
  })
}

export function usePetHistory(petId: string) {
  return useQuery({
    queryKey: ['receptionist', 'pet-history', petId],
    queryFn: () => getPetHistory(petId),
    enabled: !!petId,
    staleTime: 30_000,
  })
}

export function useUpdatePet() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ petId, payload }: { petId: string; payload: Parameters<typeof updatePet>[1] }) =>
      updatePet(petId, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['receptionist', 'pets'] })
    },
  })
}

export function useRemindVaccination() {
  const queryClient = useQueryClient()
  const { showToast } = useToast()
  return useMutation({
    mutationFn: ({ vacId }: { vacId: string }) => remindVaccination(vacId),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['receptionist', 'pet-history'] })
      if (data.already_sent) {
        showToast('The owner has already been reminded for this dose.', 'info')
      } else if (data.email_sent === false) {
        showToast('Reminder sent in the app, but the email could not be delivered', 'error')
      } else {
        showToast('Owner reminded about this vaccination.')
      }
    },
    onError: (error) => {
      showToast(apiErrorMessage(error), 'error')
    },
  })
}

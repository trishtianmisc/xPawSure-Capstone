import http from '../../../services/http'
import type {
  Pet,
  PetDetail,
  PetHistory,
  PetListResponse,
  UpdatePetPayload,
} from '../types/receptionist.types'

export async function listPets(params: {
  search?: string
  owner_id?: string
  scope?: string
  page?: number
  page_size?: number
}): Promise<PetListResponse> {
  const { data } = await http.get('/receptionist/pets/', { params })
  return data
}

export async function getPetDetail(petId: string): Promise<PetDetail> {
  const { data } = await http.get(`/receptionist/pets/${petId}/`)
  return data
}

export async function getPetHistory(petId: string): Promise<PetHistory> {
  const { data } = await http.get(`/receptionist/pets/${petId}/history/`)
  return data
}

export async function updatePet(
  petId: string,
  payload: UpdatePetPayload,
): Promise<Pet> {
  const { data } = await http.patch(`/receptionist/pets/${petId}/`, payload)
  return data
}

export async function remindVaccination(
  vacId: string,
): Promise<{ already_sent: boolean; email_sent?: boolean }> {
  const { data } = await http.post(`/receptionist/vaccinations/${vacId}/remind/`)
  return data
}

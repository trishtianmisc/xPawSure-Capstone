// Icons used for navigation, photo actions, status messages, and visual indicators.
import { MaterialCommunityIcons } from '@expo/vector-icons'

// Expo Router hooks for reading route parameters and navigating between screens.
import { useLocalSearchParams, useRouter } from 'expo-router'

// React hooks for lifecycle effects, memoization, mutable guards, and component state.
import { useEffect, useMemo, useRef, useState } from 'react'

import {
  ActivityIndicator,
  Alert,
  Image,
  Modal,
  Pressable,
  ScrollView,
  StatusBar,
  StyleSheet,
  Text,
  View,
} from 'react-native'

import { SafeAreaView } from 'react-native-safe-area-context'

// Expo ImagePicker provides access to the device camera and photo library.
import * as ImagePicker from 'expo-image-picker'

// Retrieves the currently authenticated user.
import { useAuth } from '../../../../src/context/AuthContext'

// Supplies the active theme colors and light/dark mode setting.
import { useTheme, type AppColors } from '../../../../src/context/ThemeContext'
import { font } from '../../../../src/theme/typography'

// Loads the pets associated with the signed-in owner.
import { usePets } from '../../../../features/pet/hooks/usePets'
import type { ScreeningResult } from '../../../../ai/types/ai.types'
import { ScreeningImageAnalysisError } from '../../../../ai/types/ai.types'

// Calls the backend service that checks whether the submitted photo is suitable.
import { analyzeScreeningImage } from '../../../../src/services/screening'

// Checks whether the backend photo validation permits AI classification.
import { isClaudeValidationApproved } from '../../../../features/screening/comparison'

// Interprets the backend review status and determines whether screening can continue.
import { classifyReviewOutcome } from '../../../../features/screening/reviewOutcome'
import type { ClaudeAnalysisResponse } from '../../../../features/screening/types'

// Submission-gate rules: minimum validated images and attention-block logic.
import { evaluateRunGate } from '../../../../features/screening/runGate'

// In-app camera modal providing real-time distance/framing guidance.
import { CameraGuidanceModal } from '../../../../features/screening/components/CameraGuidanceModal'

// Provides the on-device image classifier and its current loading state.
import { useAIScreening } from '../../../../ai/hooks/useAIScreening'

// Prepares and normalizes an image before it is sent to the AI model.
import { prepareImageForInference } from '../../../../ai/services/imagePreprocess'

// Checks the TensorFlow model state and initializes the model when necessary.
import { isReady, loadModel } from '../../../../ai/services/tensorflow.service'

// Session image limit shared with the gate logic and the aggregation module.
import { MAX_SCREENING_IMAGES } from '../../../../ai/constants/screening'

// FEATURE 1: Screening state and response helpers

// Describes the current stage of the screening workflow for UI progress handling.
type AnalysisPhase = 'idle' | 'validating' | 'classifying'

/**
 * Lifecycle of one image slot in the session:
 * empty → pending → validating → valid | invalid.
 * Invalid slots can be removed or replaced; they never reach inference.
 */
type SlotStatus = 'empty' | 'pending' | 'validating' | 'valid' | 'invalid'

// One fixed position in the five-image session grid.
interface ImageSlot {
  status: SlotStatus
  /** Prepared (normalized JPEG) URI used for preview, validation, and inference. */
  uri: string | null
  /** Validation message shown on invalid slots (Claude's screening_message, etc.). */
  message: string | null
  /** Full backend validation response (includes the signed save token when OK). */
  response: ClaudeAnalysisResponse | null
  /**
   * Cheap duplicate-selection key derived from the original picker asset
   * (file size when available, otherwise the picker URI).
   */
  sourceKey: string | null
  /** Set when on-device analysis failed for this image — blocks the run until removed/replaced. */
  failedAnalysis: boolean
}

const emptySlot = (): ImageSlot => ({
  status: 'empty',
  uri: null,
  message: null,
  response: null,
  sourceKey: null,
  failedAnalysis: false,
})

const createEmptySlots = (): ImageSlot[] =>
  Array.from({ length: MAX_SCREENING_IMAGES }, emptySlot)

// Accepted image-suitability values from the backend validation response.
const IMAGE_SUITABILITY_VALUES = new Set<string>([
  'SUITABLE',
  'POOR_QUALITY',
  'NOT_DOG_SKIN',
  'NO_VISIBLE_LESIONS',
  'WOUND_OR_INJURY',
  'UNCERTAIN',
])

// Accepted screening-eligibility values from the backend validation response.
const SCREENING_ELIGIBILITY_VALUES = new Set<string>(['ELIGIBLE', 'NOT_ELIGIBLE'])

// Extracts a readable error detail from an API response when one is provided.
function requestErrorDetail(error: unknown): string | null {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  return typeof detail === 'string' && detail.trim() ? detail : null
}

// FEATURE 2: Capture screen state and initialization

// Main capture screen: connects owner/pet selection, image capture, validation, and AI screening.
export default function CaptureScreen() {
  // Used to return to the previous screen or open the appropriate result screen.
  const router = useRouter()

  // Theme settings keep the screen appearance consistent with the rest of the app.
  const { colors, isDark } = useTheme()

  // The authenticated user's ID is used to retrieve only that owner's pets.
  const { user } = useAuth()

  // Optional pet ID passed by the previous screen to preselect a pet.
  const { petId: petIdParam } = useLocalSearchParams<{ petId?: string }>()

  // Pet records and loading state used by the pet selector and empty/loading states.
  const { data: pets, isLoading: petsLoading } = usePets(user?.id)

  // screenImages runs the consolidated multi-image inference; isScreening reports whether it is active.
  const { screenImages, isScreening } = useAIScreening()

  // Recreates theme-dependent styles only when the active colors change.
  const styles = useMemo(() => createStyles(colors), [colors])

  // ID of the pet that will be associated with the screening result.
  const [selectedPetId, setSelectedPetId] = useState<string | null>(null)

  // Fixed grid of five image slots; only slots with status 'valid' are analyzed.
  const [slots, setSlots] = useState<ImageSlot[]>(createEmptySlots)

  // Indicates that the image picker or image-preparation step is running.
  const [pickerLoading, setPickerLoading] = useState(false)

  // Whether the in-app guidance camera modal is open.
  const [cameraOpen, setCameraOpen] = useState(false)

  // Slot the guidance camera was opened for (undefined = next empty slot).
  const [cameraTargetIndex, setCameraTargetIndex] = useState<number | undefined>(undefined)

  // Tracks whether the workflow is idle, validating, or classifying the image.
  const [analysisPhase, setAnalysisPhase] = useState<AnalysisPhase>('idle')

  // Synchronous guard that prevents multiple screening runs from starting at once.
  const screeningRunRef = useRef(false)

  // Indicates whether initialization of the on-device AI model has completed.
  const [isModelPrepared, setIsModelPrepared] = useState(isReady())

  // Stores a model-loading error so the owner can be informed on screen.
  const [modelLoadError, setModelLoadError] = useState<string | null>(null)

  // Stores photo preparation or validation errors for display to the owner.
  const [analysisError, setAnalysisError] = useState<string | null>(null)

  // Finds the complete pet object corresponding to the selected pet ID.
  const selectedPet = pets?.find((p) => p.id === selectedPetId)

  // True once the pet query has returned data, including an empty list.
  const petsLoaded = pets !== undefined

  // Checks whether the owner has at least one pet available for screening.
  const hasPets = (pets?.length ?? 0) > 0

  // Combines all active operations to control disabled buttons and the progress overlay.
  const isBusy = analysisPhase !== 'idle' || pickerLoading || isScreening

  // Slots that already hold a prepared photo (any status except empty).
  const usedSlots = slots.filter((s) => s.status !== 'empty')

  // Slots that passed suitability validation — the only ones eligible for inference.
  const validSlots = slots.filter((s) => s.status === 'valid' && s.uri !== null)

  // Slots still waiting for the backend review.
  const validatingCount = slots.filter((s) => s.status === 'validating').length

  // Indices of slots whose on-device analysis failed and must be removed/replaced.
  const attentionIndices = slots
    .map((s, i) => (s.failedAnalysis ? i : -1))
    .filter((i) => i >= 0)

  // Pure submission-gate: minimum valid images + attention blocking + 3-image notice.
  const runGate = evaluateRunGate(validSlots.length, attentionIndices)

  // Allows screening only when a pet is selected, the gate passes, and no operation is active.
  const canRun = !!selectedPet && runGate.canRun && !isBusy

  // Slot context displayed inside the guidance camera.
  const cameraSlotIndex = cameraTargetIndex ?? slots.findIndex((slot) => slot.status === 'empty')
  const cameraTargetLabel =
    cameraSlotIndex >= 0
      ? `Photo ${cameraSlotIndex + 1} of ${MAX_SCREENING_IMAGES}`
      : `Photo ${MAX_SCREENING_IMAGES} of ${MAX_SCREENING_IMAGES}`

  // Automatically select the route-provided pet, or the only pet if the owner has one.
  useEffect(() => {
    if (!pets || selectedPetId) return

    if (petIdParam && pets.some((p) => p.id === petIdParam)) {
      setSelectedPetId(petIdParam)
    } else if (pets.length === 1) {
      setSelectedPetId(pets[0].id)
    }
  }, [pets, petIdParam, selectedPetId])

  // Initialize the on-device model when the screen mounts if it is not already ready.
  useEffect(() => {
    if (isReady()) return

    let mounted = true

    loadModel()
      .catch(() => {
        if (mounted) {
          setModelLoadError(
            'The on-device model could not be loaded. Photo validation can still run, but no prediction will be created if the photo is approved.',
          )
        }
      })
      .finally(() => {
        if (mounted) setIsModelPrepared(true)
      })

    // Prevent state updates if the screen has already been unmounted.
    return () => {
      mounted = false
    }
  }, [])

  // FEATURE 3: Image preparation, slot filling, and per-image validation

  // Cheap duplicate key: original file size when the picker provides it, else its URI.
  const sourceKeyFor = (asset: ImagePicker.ImagePickerAsset): string =>
    asset.fileSize ? `fs:${asset.fileSize}` : `uri:${asset.uri}`

  // Applies a backend validation outcome to one slot (guarded by URI so a
  // replaced slot is never overwritten by a stale in-flight request).
  const applyValidation = (
    index: number,
    uri: string,
    update: Partial<ImageSlot> & { status: SlotStatus },
  ) => {
    setSlots((prev) =>
      prev.map((slot, i) =>
        i === index && slot.uri === uri && slot.status !== 'empty' ? { ...slot, ...update } : slot,
      ),
    )
  }

  /**
   * Validates ONE image with the existing backend suitability review —
   * Claude acts only as an image eligibility gate here; it never classifies
   * the disease. Every image in the session gets its own independent review.
   */
  const validateImage = async (index: number, uri: string) => {
    applyValidation(index, uri, { status: 'validating', message: null, failedAnalysis: false })

    let response: ClaudeAnalysisResponse
    try {
      response = await analyzeScreeningImage(uri)
    } catch (error) {
      const detail = requestErrorDetail(error)
      applyValidation(index, uri, {
        status: 'invalid',
        message: `${detail || 'Photo validation could not be completed.'} Replace this photo to try again.`,
      })
      return
    }

    const outcome = classifyReviewOutcome(response.status, !!response.result)

    // Timeout / rate limit / provider errors: this photo cannot be used.
    if (outcome === 'abort') {
      applyValidation(index, uri, {
        status: 'invalid',
        message:
          response.detail || 'The photo could not be validated. Replace this photo to try again.',
      })
      return
    }

    // Backend has no review key: no gate exists, so the photo stays eligible
    // for on-device analysis; saving stays disabled later (no token).
    if (outcome === 'preview-only') {
      applyValidation(index, uri, { status: 'valid', response, message: null })
      return
    }

    const gate = response.result

    // Validate the structure of the backend response before trusting its fields.
    if (
      !gate ||
      !IMAGE_SUITABILITY_VALUES.has(gate.image_suitability) ||
      !SCREENING_ELIGIBILITY_VALUES.has(gate.screening_eligibility) ||
      typeof gate.screening_message !== 'string' ||
      !gate.screening_message.trim() ||
      !Array.isArray(gate.visible_features) ||
      !gate.image_quality ||
      typeof gate.image_quality.adequate !== 'boolean' ||
      !Array.isArray(gate.image_quality.observations) ||
      !gate.condition_assessment
    ) {
      applyValidation(index, uri, {
        status: 'invalid',
        message: 'The photo validation response was incomplete. Replace this photo to try again.',
      })
      return
    }

    if (!isClaudeValidationApproved(response)) {
      applyValidation(index, uri, { status: 'invalid', message: gate.screening_message })
      return
    }

    applyValidation(index, uri, { status: 'valid', response, message: null })
  }

  /**
   * Prepares one selected photo, rejects practical duplicates, writes it into
   * `targetIndex` (or the first empty slot), and starts its validation.
   * Returns false when there is no space left for the photo.
   */
  const addPreparedPhoto = async (
    sourceUri: string,
    sourceKey: string,
    targetIndex?: number,
  ): Promise<boolean> => {
    // Practical duplicate prevention: reject photos already in the session.
    if (slots.some((slot) => slot.status !== 'empty' && slot.sourceKey === sourceKey)) {
      setAnalysisError('That photo is already in this screening session.')
      return false
    }

    const index =
      targetIndex !== undefined && slots[targetIndex]?.status === 'empty'
        ? targetIndex
        : slots.findIndex((slot) => slot.status === 'empty')

    if (index < 0) {
      setAnalysisError(`You can add up to ${MAX_SCREENING_IMAGES} photos. Remove one first.`)
      return false
    }

    try {
      const prepared = await prepareImageForInference(sourceUri)
      setSlots((prev) =>
        prev.map((slot, i) =>
          i === index
            ? {
                ...slot,
                status: 'pending',
                uri: prepared,
                message: null,
                response: null,
                sourceKey,
                failedAnalysis: false,
              }
            : slot,
        ),
      )
      void validateImage(index, prepared)
      return true
    } catch {
      setAnalysisError('This photo could not be prepared for analysis. Please choose another image.')
      return false
    }
  }

  // Opens the in-app guidance camera; the captured photo is filed by handleGuidedCapture.
  const capturePhoto = (targetIndex?: number) => {
    setAnalysisError(null)
    setCameraTargetIndex(targetIndex)
    setCameraOpen(true)
  }

  // Files the photo taken in the guidance camera into its slot.
  const handleGuidedCapture = async (uri: string) => {
    const targetIndex = cameraTargetIndex
    setCameraOpen(false)
    setCameraTargetIndex(undefined)

    setPickerLoading(true)
    setAnalysisError(null)

    try {
      await addPreparedPhoto(uri, `uri:${uri}`, targetIndex)
    } finally {
      setPickerLoading(false)
    }
  }

  // Opens the gallery and files the selected photo(s) into empty slots.
  const pickFromGallery = async (targetIndex?: number) => {
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync()

    // Stop if the owner has not granted gallery permission.
    if (!perm.granted) return

    const emptyCount =
      targetIndex !== undefined
        ? slots[targetIndex]?.status === 'empty'
          ? 1
          : 0
        : slots.filter((slot) => slot.status === 'empty').length

    if (emptyCount === 0) {
      setAnalysisError(`You can add up to ${MAX_SCREENING_IMAGES} photos. Remove one first.`)
      return
    }

    setPickerLoading(true)
    setAnalysisError(null)

    try {
      const result = await ImagePicker.launchImageLibraryAsync({
        mediaTypes: ['images'],
        allowsEditing: false,
        allowsMultipleSelection: targetIndex === undefined && emptyCount > 1,
        selectionLimit: emptyCount,
        orderedSelection: true,
        quality: 1,
        exif: false,
      })

      if (result.canceled) return

      for (const asset of result.assets ?? []) {
        await addPreparedPhoto(asset.uri, sourceKeyFor(asset), targetIndex)
      }
    } finally {
      setPickerLoading(false)
    }
  }

  // Asks which source to use when an empty slot is tapped.
  const chooseSource = (onPick: (source: 'camera' | 'gallery') => void) => {
    Alert.alert('Add Photo', 'Capture a new photo or choose one from your gallery.', [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Camera', onPress: () => onPick('camera') },
      { text: 'Gallery', onPress: () => onPick('gallery') },
    ])
  }

  // Handles a tap on one of the five slots: add, remove, or replace.
  const handleSlotPress = (index: number) => {
    const slot = slots[index]

    if (slot.status === 'empty') {
      chooseSource((source) => {
        if (source === 'camera') capturePhoto(index)
        else void pickFromGallery(index)
      })
      return
    }

    Alert.alert(
      `Photo ${index + 1}`,
      slot.status === 'invalid'
        ? slot.message ?? 'This photo is not valid for screening. Replace or remove it.'
        : 'Remove this photo or replace it with another one.',
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Remove Photo',
          style: 'destructive',
          onPress: () => setSlots((prev) => prev.map((s, i) => (i === index ? emptySlot() : s))),
        },
        {
          text: 'Replace Photo',
          onPress: () =>
            chooseSource((source) => {
              // Free the slot first, then file the replacement photo into it.
              setSlots((prev) => prev.map((s, i) => (i === index ? emptySlot() : s)))
              setTimeout(() => {
                if (source === 'camera') capturePhoto(index)
                else void pickFromGallery(index)
              }, 0)
            }),
        },
      ],
    )
  }

  // Global add buttons fill the next free slot without tapping the grid first.
  const handleTakePhoto = () => {
    if (usedSlots.length >= MAX_SCREENING_IMAGES) {
      setAnalysisError(`You can add up to ${MAX_SCREENING_IMAGES} photos. Remove one first.`)
      return
    }
    capturePhoto()
  }

  const handlePickGallery = () => {
    if (usedSlots.length >= MAX_SCREENING_IMAGES) {
      setAnalysisError(`You can add up to ${MAX_SCREENING_IMAGES} photos. Remove one first.`)
      return
    }
    void pickFromGallery()
  }

  // FEATURE 4: Consolidated on-device classification

  // Runs the consolidated multi-image inference when the owner approves the run.
  const handleRunScreening = async () => {
    // Prevent screening when required data is missing or another operation is active.
    if (!selectedPet || isBusy || screeningRunRef.current) return

    // A photo still under review has not been counted as valid yet.
    if (validatingCount > 0) {
      setAnalysisError('Wait for the remaining photos to finish validation, then try again.')
      return
    }

    // Enforce the minimum-valid-images and attention rules before any work starts.
    if (!runGate.canRun) {
      setAnalysisError(runGate.reason)
      return
    }

    // Lock the screening action to prevent duplicate requests.
    screeningRunRef.current = true
    setAnalysisPhase('classifying')

    try {
      const uris = validSlots.map((slot) => slot.uri as string)
      const tokenByUri = new Map<string, string>(
        validSlots.map((slot) => [slot.uri as string, slot.response?.token ?? '']),
      )
      const cover = validSlots[0]
      const coverUri = cover.uri as string

      // Stores the consolidated on-device result; null means inference failed.
      let deviceResult: ScreeningResult | null = null

      // Records whether local inference threw an error the result screen must report.
      let deviceFailed = false

      try {
        // ONE consolidated run: every valid image is inferred, then scores are averaged.
        deviceResult = await screenImages(uris)
      } catch (error) {
        if (error instanceof ScreeningImageAnalysisError) {
          // A specific image failed: surface it on its slot and block the run until
          // the owner removes or replaces that photo (never silently exclude it).
          const failingUri = uris[error.imageIndex]
          setSlots((prev) =>
            prev.map((s, i) =>
              i === error.imageIndex && s.uri === failingUri
                ? { ...s, status: 'invalid', failedAnalysis: true, message: error.message }
                : s,
            ),
          )
          setAnalysisError(`${error.message} Remove or replace it, then run screening again.`)
          return
        }

        // Model-level failure (e.g. weights unavailable) — reported on the result screen.
        deviceFailed = true
      }

      // Per-image reports carry device scores, similarity, and the save token.
      const imageReports = JSON.stringify(
        (deviceResult?.imageReports ?? []).map((report) => ({
          uri: report.uri,
          scores: report.scores.map((score) => Math.round(score * 10000) / 100),
          featureSimilarity: Math.round(report.featureSimilarity * 10000) / 10000,
          token: tokenByUri.get(report.uri) ?? '',
        })),
      )

      const sharedParams = {
        petId: selectedPet.id,
        petName: selectedPet.name,
        imageUri: coverUri,
        predictions: JSON.stringify(deviceResult?.predictions ?? []),
        modelVersion: deviceResult?.modelVersion ?? '',
        inferenceTimeMs: String(deviceResult?.inferenceTimeMs ?? 0),
        state: deviceResult?.state ?? 'INVALID_IMAGE',
        stateMessage: deviceResult?.stateMessage ?? '',
        deviceFailed: deviceFailed ? 'true' : 'false',
        classifierSkipped: 'false',
        claude: cover.response ? JSON.stringify(cover.response) : '',
        claudeRequestFailed: 'false',
        imageReports,
        aggregatedScores: JSON.stringify(deviceResult?.aggregatedScores ?? []),
        meanFeatureSimilarity:
          deviceResult?.meanFeatureSimilarity !== undefined
            ? String(Math.round(deviceResult.meanFeatureSimilarity * 10000) / 10000)
            : '',
        validImageCount: String(deviceResult?.validImageCount ?? 0),
        submittedImageCount: String(usedSlots.length),
      }

      // A detected condition with predictions opens the adjustment screen for review.
      if (deviceResult?.state === 'DISEASE_DETECTED' && deviceResult.predictions.length > 0) {
        router.push({
          pathname: '/(owner)/pets/screening/adjust',
          params: { ...sharedParams, deviceFailed: 'false' },
        })
        return
      }

      // Non-detection and fallback outcomes are shown on the standard result screen.
      router.push({
        pathname: '/(owner)/pets/screening/result',
        params: sharedParams,
      })
    } finally {
      // Always release the duplicate-run guard and reset the workflow to its idle phase.
      screeningRunRef.current = false
      setAnalysisPhase('idle')
    }
  }

  // Asks the owner to approve the screening run before analysis starts.
  const confirmRunScreening = () => {
    // Ignore taps while a pet, photo, or operation state makes screening unavailable.
    if (!canRun) return

    Alert.alert(
      'Run screening?',
      `This will analyze ${validSlots.length} validated ${validSlots.length === 1 ? 'photo' : 'photos'} on-device and produce one consolidated result.`,
      [
        // Cancel closes the dialog without starting the screening.
        { text: 'Cancel', style: 'cancel' },

        // Approve starts the consolidated on-device classification.
        { text: 'Approve', onPress: () => void handleRunScreening() },
      ],
    )
  }
 
    // FEATURE 5: Capture screen interface

  // Render the capture interface inside the device's safe display area.
  return (
    <SafeAreaView edges={['left', 'right']} style={styles.safeArea}>
      {/* Changes the status bar text color based on the active theme. */}
      <StatusBar
        barStyle={isDark ? 'light-content' : 'dark-content'}
        backgroundColor={styles.safeArea.backgroundColor}
      />

      {/* Header provides back navigation and identifies the current screen. */}
      <View style={styles.header}>
        {/* Returns the owner to the previous screen. */}
        <Pressable onPress={() => router.back()} hitSlop={8} style={styles.headerBack}>
          <MaterialCommunityIcons color={colors.text} name="arrow-left" size={22} />
        </Pressable>

        <Text style={styles.headerTitle}>Skin Screening</Text>

        {/* Balances the header layout against the back button. */}
        <View style={styles.headerRight} />
      </View>

      {/* Scrollable content contains pet selection, photo controls, tips, and screening action. */}
      <ScrollView contentContainerStyle={styles.content} showsVerticalScrollIndicator={false}>

        {/* Display a warning if the on-device model could not be initialized. */}
        {modelLoadError && (
          <View style={styles.statusBanner}>
            <MaterialCommunityIcons color={colors.primary} name="alert-circle-outline" size={16} />
            <Text style={styles.statusText}>{modelLoadError}</Text>
          </View>
        )}

        {/* Display photo-preparation or validation errors without leaving this screen. */}
        {analysisError && (
          <View style={[styles.statusBanner, styles.statusBannerError]}>
            <MaterialCommunityIcons color={colors.error} name="alert-circle-outline" size={16} />
            <Text style={[styles.statusText, { color: colors.error }]}>{analysisError}</Text>
          </View>
        )}

        {/* Show progress while the local AI model is still being prepared. */}
        {!isModelPrepared && !modelLoadError && analysisPhase === 'idle' && !isScreening && (
          <View style={styles.statusBanner}>
            <ActivityIndicator color={colors.primary} size="small" />
            <Text style={styles.statusText}>Preparing AI model...</Text>
          </View>
        )}

        {/* Loading state shown while the owner's pet records are being fetched. */}
        {petsLoading && (
          <View style={styles.section}>
            <Text style={styles.sectionLabel}>SELECT PET</Text>
            <View style={styles.petLoadingRow}>
              <ActivityIndicator color={colors.primary} size="small" />
              <Text style={styles.loadingText}>Loading your pets...</Text>
            </View>
          </View>
        )}

        {/* Empty state: the owner must add a pet before starting a screening. */}
        {petsLoaded && !hasPets && (
          <View style={styles.emptyPetCard}>
            <MaterialCommunityIcons color={colors.primary} name="paw" size={28} />

            <Text style={styles.emptyPetTitle}>Add a pet first</Text>

            <Text style={styles.emptyPetText}>
              A skin screening must be linked to one of your pets.
            </Text>

            {/* Opens the pet-management screen so the owner can add a pet. */}
            <Pressable
              onPress={() => router.push('/(owner)/pets')}
              style={styles.emptyPetBtn}
            >
              <Text style={styles.emptyPetBtnText}>Go to My Pets</Text>
            </Pressable>
          </View>
        )}

        {/* Pet selector displays each pet and visually marks the currently selected one. */}
        {pets && pets.length > 0 && (
          <View style={styles.section}>
            <Text style={styles.sectionLabel}>SELECT PET</Text>

            {/* Horizontal scrolling allows selection when the owner has multiple pets. */}
            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              contentContainerStyle={styles.petPills}
            >
              {pets.map((pet) => {
                // Determines whether this pet is the currently selected pet.
                const active = pet.id === selectedPetId

                return (
                  <Pressable
                    key={pet.id}
                    accessibilityLabel={`Select ${pet.name}`}
                    accessibilityRole="button"
                    accessibilityState={{ selected: active }}

                    // Updates the selected pet when the owner taps a pet chip.
                    onPress={() => setSelectedPetId(pet.id)}

                    // Applies the active appearance to the selected pet.
                    style={[styles.petPill, active && styles.petPillActive]}
                  >
                    {/* Display the pet's profile picture when available. */}
                    {pet.profile_picture ? (
                      <Image source={{ uri: pet.profile_picture }} style={styles.petPillAvatar} />
                    ) : (
                      // Show a paw icon when the pet has no profile picture.
                      <View style={[styles.petPillAvatarPlaceholder, active && styles.petPillAvatarPlaceholderActive]}>
                        <MaterialCommunityIcons
                          color={active ? '#FFF' : colors.iconColor}
                          name="paw"
                          size={12}
                        />
                      </View>
                    )}

                    {/* Display the pet's name in the selector. */}
                    <Text
                      style={[styles.petPillName, active && styles.petPillNameActive]}
                      numberOfLines={1}
                    >
                      {pet.name}
                    </Text>

                    {/* Show a check icon beside the selected pet. */}
                    {active && (
                      <MaterialCommunityIcons color="#FFFFFF" name="check-circle" size={14} />
                    )}
                  </Pressable>
                )
              })}
            </ScrollView>

            {/* Remind the owner to select a pet before proceeding. */}
            {!selectedPetId && (
              <Text style={styles.selectHint}>Select a pet to continue</Text>
            )}
          </View>
        )}

        {/* Five fixed image slots with per-image validation status. */}
        <View style={styles.imageSection}>
          <View style={styles.sectionHeaderRow}>
            <Text style={[styles.sectionLabel, styles.sectionLabelTight]}>PHOTOS</Text>
            <Text style={styles.countLabel}>
              {usedSlots.length}/{MAX_SCREENING_IMAGES} added · {validSlots.length} valid
            </Text>
          </View>

          {/* Owner guidance for multi-photo capture. */}
          <Text style={styles.guidanceText}>
            Capture or upload 3 to 5 clear images of your dog’s affected skin. You may capture
            different angles or different affected areas. Make sure the affected skin is visible
            and the images are well-lit.
          </Text>

          <View style={styles.slotGrid}>
            {slots.map((slot, index) => {
              const filled = slot.status !== 'empty'

              return (
                <Pressable
                  key={index}
                  onPress={() => handleSlotPress(index)}
                  disabled={isBusy}
                  accessibilityLabel={`Photo ${index + 1}${filled ? `, ${slot.status}` : ', empty'}`}
                  accessibilityRole="button"
                  style={[
                    styles.slotCard,
                    slot.status === 'valid' && styles.slotCardValid,
                    slot.status === 'invalid' && styles.slotCardInvalid,
                    (slot.status === 'validating' || slot.status === 'pending') &&
                      styles.slotCardPending,
                  ]}
                >
                  {filled && slot.uri ? (
                    <>
                      <Image source={{ uri: slot.uri }} style={styles.slotImage} />

                      {/* Image number badge. */}
                      <View style={styles.slotNumber}>
                        <Text style={styles.slotNumberText}>{index + 1}</Text>
                      </View>

                      {/* Validation status chip. */}
                      <View
                        style={[
                          styles.slotChip,
                          slot.status === 'valid' && styles.slotChipValid,
                          slot.status === 'invalid' && styles.slotChipInvalid,
                        ]}
                      >
                        {slot.status === 'validating' || slot.status === 'pending' ? (
                          <ActivityIndicator color="#FFFFFF" size="small" />
                        ) : (
                          <>
                            <MaterialCommunityIcons
                              color="#FFFFFF"
                              name={slot.status === 'valid' ? 'check' : 'close'}
                              size={10}
                            />
                            <Text style={styles.slotChipText}>
                              {slot.status === 'valid' ? 'Valid' : 'Invalid'}
                            </Text>
                          </>
                        )}
                      </View>
                    </>
                  ) : (
                    <>
                      <View style={styles.slotNumber}>
                        <Text style={styles.slotNumberText}>{index + 1}</Text>
                      </View>
                      <MaterialCommunityIcons
                        color={colors.textMuted}
                        name="camera-outline"
                        size={20}
                      />
                      <Text style={styles.slotEmptyText}>Add</Text>
                    </>
                  )}
                </Pressable>
              )
            })}
          </View>

          {/* Validation message for the first invalid photo so the owner can act on it. */}
          {slots
            .filter((slot) => slot.status === 'invalid' && slot.message)
            .slice(0, 1)
            .map((slot, i) => (
              <View key={`slot-msg-${i}`} style={styles.slotMessage}>
                <MaterialCommunityIcons
                  color={colors.error}
                  name="alert-circle-outline"
                  size={14}
                />
                <Text style={styles.slotMessageText}>{slot.message}</Text>
              </View>
            ))}
        </View>

        {/* Camera and gallery actions fill the next free slot. */}
        <View style={styles.sourceButtons}>
          {/* Opens the device camera to capture a new screening photo. */}
          <Pressable
            onPress={handleTakePhoto}
            disabled={pickerLoading || isBusy}
            style={[
              styles.sourceBtn,
              { backgroundColor: colors.surface, borderColor: colors.border },
            ]}
          >
            <MaterialCommunityIcons color={colors.primary} name="camera" size={20} />

            <Text style={[styles.sourceBtnText, { color: colors.text }]}>Take Photo</Text>
          </Pressable>

          {/* Opens the gallery to select one or more screening photos. */}
          <Pressable
            onPress={handlePickGallery}
            disabled={pickerLoading || isBusy}
            style={[
              styles.sourceBtn,
              { backgroundColor: colors.surface, borderColor: colors.border },
            ]}
          >
            <MaterialCommunityIcons color={colors.primary} name="image-multiple" size={20} />

            <Text style={[styles.sourceBtnText, { color: colors.text }]}>Gallery</Text>
          </Pressable>
        </View>

        {/* Temporary progress indicator while the selected photo is being prepared. */}
        {pickerLoading && (
          <View style={styles.loadingRow}>
            <ActivityIndicator color={colors.primary} size="small" />
            <Text style={styles.loadingText}>Preparing photo...</Text>
          </View>
        )}

        {/* Each selected photo is validated with the backend in the background. */}
        {validatingCount > 0 && !pickerLoading && (
          <View style={styles.loadingRow}>
            <ActivityIndicator color={colors.primary} size="small" />
            <Text style={styles.loadingText}>
              Validating {validatingCount === 1 ? 'photo' : `${validatingCount} photos`}...
            </Text>
          </View>
        )}

        {/* Photo tips explain how to capture a useful image of the affected skin area. */}
        <View style={styles.tipsCard}>
          <View style={styles.tipsHeader}>
            <MaterialCommunityIcons color={colors.textSecondary} name="camera" size={18} />
            <Text style={styles.tipsTitle}>Photo Tips</Text>
          </View>

          {/* First photo quality recommendation. */}
          <View style={styles.tipsBullet}>
            <Text style={styles.tipsDot}>•</Text>
            <Text style={styles.tipsText}>Ensure good lighting on the affected area</Text>
          </View>

          {/* Second photo quality recommendation. */}
          <View style={styles.tipsBullet}>
            <Text style={styles.tipsDot}>•</Text>
            <Text style={styles.tipsText}>Take a close-up photo of the skin condition</Text>
          </View>

          {/* Third photo quality recommendation. */}
          <View style={styles.tipsBullet}>
            <Text style={styles.tipsDot}>•</Text>
            <Text style={styles.tipsText}>Blurred or poorly lit photos cannot be screened</Text>
          </View>
        </View>

        {/* Main screening action stays disabled until the run gate allows it. */}
        <Pressable
          onPress={confirmRunScreening}
          disabled={!canRun}
          style={[
            styles.screenBtn,
            styles.screenBtnInFlow,
            !canRun && styles.screenBtnDisabled,
          ]}
        >
          {/* Display a loading indicator while an operation is running. */}
          {isBusy ? (
            <>
              <ActivityIndicator color="#FFF" size="small" />

              <Text style={styles.screenBtnText}>
                {pickerLoading ? 'Preparing photo...' : 'Analyzing photo'}
              </Text>
            </>
          ) : (
            // Display the screening action when the screen is idle.
            <>
              <MaterialCommunityIcons color="#FFF" name="magnify" size={18} />

              <Text style={styles.screenBtnText}>
                {usedSlots.length === 0 ? 'Add photos to continue' : 'Run Screening'}
              </Text>
            </>
          )}
        </Pressable>

        {/* Explains why the run is blocked: minimum valid images or a photo needing attention. */}
        {!canRun && !isBusy && usedSlots.length > 0 && !runGate.canRun && (
          <Text style={styles.gateReason}>{runGate.reason}</Text>
        )}

        {/* Informational notice when screening runs with exactly the minimum image count. */}
        {canRun && runGate.notice && (
          <Text style={styles.gateNotice}>{runGate.notice}</Text>
        )}
      </ScrollView>

      {/* Blocking overlay communicates that photo preparation or screening is in progress. */}
      {/* In-app camera with real-time distance/framing guidance. */}
      <CameraGuidanceModal
        visible={cameraOpen}
        targetLabel={cameraTargetLabel}
        onClose={() => setCameraOpen(false)}
        onCapture={(uri) => void handleGuidedCapture(uri)}
      />

      <Modal visible={isBusy} transparent animationType="fade" statusBarTranslucent>
        <View style={styles.overlay}>
          <View style={styles.overlayCard}>
            {/* Animated indicator communicates that an operation is running. */}
            <ActivityIndicator color={colors.primary} size="large" />

            {/* Changes the progress message depending on the current operation. */}
            <Text style={styles.overlayTitle}>
              {pickerLoading ? 'Preparing photo...' : 'Analyzing photo'}
            </Text>

            {/* Show additional information during image preparation. */}
            {pickerLoading ? (
              <Text style={styles.overlayHint}>
                Converting the photo to a single analysis copy
              </Text>
            ) : null}
          </View>
        </View>
      </Modal>
    </SafeAreaView>
  )
}

// FEATURE 5 END

// FEATURE 6: Theme-aware styles

// Centralized style definitions for the capture screen.
// Receives the active theme colors so the interface supports light and dark modes.
const createStyles = (colors: AppColors) => StyleSheet.create({

  // Root screen container and theme background.
  safeArea: {
    flex: 1,
    backgroundColor: colors.bg,
  },

  // Header layout for back navigation, title, and balancing spacer.
  header: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: 10,
    paddingHorizontal: 24,
    paddingVertical: 12,
  },

  // Back navigation button dimensions and alignment.
  headerBack: {
    alignItems: 'center',
    borderRadius: 20,
    height: 40,
    justifyContent: 'center',
    width: 40,
  },

  // Screen title and right-side spacer.
  headerTitle: {
    ...font.extrabold,
    color: colors.text,
    flex: 1,
    fontSize: 20,
  },
  headerRight: {
    width: 40,
  },

  // Padding applied to the scrollable screen content.
  content: {
    paddingHorizontal: 24,
    paddingTop: 12,
    paddingBottom: 24,
  },

  // Shared spacing and label styles for content sections.
  section: {
    marginBottom: 20,
  },
  sectionLabel: {
    ...font.semibold,
    color: colors.textMuted,
    fontSize: 11,
    letterSpacing: 0.5,
    marginBottom: 10,
  },

  // Validation hint displayed when no pet has been selected.
  selectHint: {
    ...font.semibold,
    color: colors.error,
    fontSize: 12,
    marginTop: 8,
  },

  // Horizontal alignment of the pet loading indicator and text.
  petLoadingRow: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: 8,
  },

  // Empty-pet message card and its navigation button.
  emptyPetCard: {
    alignItems: 'center',
    backgroundColor: colors.surfaceAlt,
    borderColor: colors.borderLight,
    borderRadius: 20,
    borderWidth: 1.5,
    gap: 6,
    marginBottom: 20,
    paddingVertical: 28,
    paddingHorizontal: 24,
  },

  // Empty-pet card title and description.
  emptyPetTitle: {
    ...font.bold,
    color: colors.text,
    fontSize: 16,
  },
  emptyPetText: {
    ...font.regular,
    color: colors.textMuted,
    fontSize: 13,
    lineHeight: 18,
    textAlign: 'center',
  },

  // Button that directs the owner to the pet-management screen.
  emptyPetBtn: {
    backgroundColor: colors.primary,
    borderRadius: 12,
    marginTop: 8,
    paddingHorizontal: 20,
    paddingVertical: 10,
  },
  emptyPetBtnText: {
    ...font.bold,
    color: '#FFFFFF',
    fontSize: 13,
  },

  // Horizontal pet selector and selected/unselected chip appearances.
  petPills: {
    gap: 8,
  },
  petPill: {
    alignItems: 'center',
    backgroundColor: colors.surfaceAlt,
    borderColor: colors.borderLight,
    borderRadius: 14,
    borderWidth: 1.5,
    flexDirection: 'row',
    gap: 8,
    paddingHorizontal: 14,
    paddingVertical: 8,
  },

  // Active pet selection uses the primary theme color.
  petPillActive: {
    backgroundColor: colors.primary,
    borderColor: colors.primary,
  },

  // Pet profile image and fallback paw-icon placeholder.
  petPillAvatar: {
    borderRadius: 14,
    height: 28,
    width: 28,
  },
  petPillAvatarPlaceholder: {
    alignItems: 'center',
    backgroundColor: colors.iconBg,
    borderRadius: 14,
    height: 28,
    justifyContent: 'center',
    width: 28,
  },
  petPillAvatarPlaceholderActive: {
    backgroundColor: 'rgba(255,255,255,0.25)',
  },

  // Pet name styling for normal and selected states.
  petPillName: {
    ...font.semibold,
    color: colors.text,
    fontSize: 13,
    maxWidth: 100,
  },
  petPillNameActive: {
    color: '#FFFFFF',
  },

  // Image session area: header row, counts, and owner guidance.
  imageSection: {
    marginBottom: 16,
  },
  sectionHeaderRow: {
    alignItems: 'center',
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 8,
  },
  sectionLabelTight: {
    marginBottom: 0,
  },
  countLabel: {
    ...font.semibold,
    color: colors.textSecondary,
    fontSize: 12,
  },
  guidanceText: {
    ...font.regular,
    color: colors.textMuted,
    fontSize: 12,
    lineHeight: 17,
    marginBottom: 12,
  },

  // Five-slot photo grid: three cards per row.
  slotGrid: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 10,
  },
  slotCard: {
    alignItems: 'center',
    backgroundColor: colors.surfaceAlt,
    borderColor: colors.borderLight,
    borderRadius: 12,
    borderStyle: 'dashed',
    borderWidth: 1.5,
    height: 96,
    justifyContent: 'center',
    overflow: 'hidden',
    position: 'relative',
    width: '30%',
  },
  slotCardPending: {
    borderColor: colors.border,
  },
  slotCardValid: {
    borderColor: '#2E9E5B',
    borderStyle: 'solid',
  },
  slotCardInvalid: {
    borderColor: colors.error,
    borderStyle: 'solid',
  },

  // Thumbnail fills its slot.
  slotImage: {
    height: '100%',
    width: '100%',
  },

  // Image number badge in the slot corner.
  slotNumber: {
    alignItems: 'center',
    backgroundColor: 'rgba(0,0,0,0.6)',
    borderRadius: 8,
    height: 18,
    justifyContent: 'center',
    left: 5,
    minWidth: 18,
    paddingHorizontal: 5,
    position: 'absolute',
    top: 5,
  },
  slotNumberText: {
    ...font.bold,
    color: '#FFFFFF',
    fontSize: 10,
  },

  // Validation status chip in the opposite corner.
  slotChip: {
    alignItems: 'center',
    backgroundColor: 'rgba(0,0,0,0.6)',
    borderRadius: 8,
    bottom: 5,
    flexDirection: 'row',
    gap: 3,
    paddingHorizontal: 6,
    paddingVertical: 3,
    position: 'absolute',
    right: 5,
  },
  slotChipValid: {
    backgroundColor: '#2E9E5B',
  },
  slotChipInvalid: {
    backgroundColor: colors.error,
  },
  slotChipText: {
    ...font.semibold,
    color: '#FFFFFF',
    fontSize: 9,
  },
  slotEmptyText: {
    ...font.semibold,
    color: colors.textMuted,
    fontSize: 11,
    marginTop: 4,
  },

  // Message shown under the grid for the first invalid photo.
  slotMessage: {
    alignItems: 'flex-start',
    backgroundColor: colors.errorBg,
    borderRadius: 10,
    flexDirection: 'row',
    gap: 6,
    marginTop: 10,
    paddingHorizontal: 12,
    paddingVertical: 8,
  },
  slotMessageText: {
    ...font.regular,
    color: colors.error,
    flex: 1,
    fontSize: 12,
    lineHeight: 17,
  },

  // Run-gate explanation and minimum-image notice below the button.
  gateReason: {
    ...font.regular,
    color: colors.error,
    fontSize: 12,
    lineHeight: 17,
    marginTop: 10,
    textAlign: 'center',
  },
  gateNotice: {
    ...font.regular,
    color: colors.textSecondary,
    fontSize: 12,
    lineHeight: 17,
    marginTop: 10,
    textAlign: 'center',
  },

  // Layout and appearance of the camera and gallery controls.
  sourceButtons: {
    flexDirection: 'row',
    gap: 12,
  },
  sourceBtn: {
    alignItems: 'center',
    borderColor: colors.border,
    borderRadius: 14,
    borderWidth: 1.5,
    flex: 1,
    flexDirection: 'row',
    gap: 8,
    justifyContent: 'center',
    paddingVertical: 14,
  },
  sourceBtnText: {
    ...font.semibold,
    fontSize: 14,
  },

  // Loading indicator shown while an image is being prepared.
  loadingRow: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: 8,
    justifyContent: 'center',
    marginTop: 16,
  },
  loadingText: {
    ...font.regular,
    color: colors.textSecondary,
    fontSize: 13,
  },

  // Informational and error status banners.
  statusBanner: {
    alignItems: 'center',
    backgroundColor: colors.primaryLight,
    borderRadius: 12,
    flexDirection: 'row',
    gap: 8,
    justifyContent: 'center',
    marginBottom: 16,
    paddingHorizontal: 16,
    paddingVertical: 12,
  },

  // Changes the banner background when displaying an error.
  statusBannerError: {
    backgroundColor: colors.errorBg,
  },
  statusText: {
    ...font.semibold,
    color: colors.primary,
    flex: 1,
    fontSize: 13,
    lineHeight: 18,
  },

  // Photo guidance card and its bullet layout.
  tipsCard: {
    backgroundColor: colors.surfaceAlt,
    borderRadius: 14,
    gap: 8,
    marginTop: 24,
    paddingHorizontal: 16,
    paddingVertical: 16,
  },

  // Aligns the icon and title at the top of the tips card.
  tipsHeader: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: 8,
    marginBottom: 2,
  },
  tipsTitle: {
    ...font.bold,
    color: colors.text,
    fontSize: 15,
  },

  // Layout for each individual photo-tip bullet.
  tipsBullet: {
    columnGap: 8,
    flexDirection: 'row',
  },
  tipsDot: {
    color: colors.textMuted,
    fontSize: 13,
    lineHeight: 20,
  },
  tipsText: {
    ...font.regular,
    color: colors.textMuted,
    flex: 1,
    fontSize: 13,
    lineHeight: 20,
  },

  // Primary screening button and its disabled-state appearance.
  screenBtn: {
    alignItems: 'center',
    backgroundColor: '#B96534',
    borderRadius: 14,
    flexDirection: 'row',
    gap: 8,
    justifyContent: 'center',
    paddingVertical: 16,
  },

  // Additional spacing when the button is placed inside the scroll content.
  screenBtnInFlow: {
    marginTop: 16,
  },

  // Reduces opacity when the screening action is unavailable.
  screenBtnDisabled: {
    opacity: 0.45,
  },
  screenBtnText: {
    ...font.bold,
    color: '#FFFFFF',
    fontSize: 15,
  },

  // Full-screen dimmed background shown during active operations.
  overlay: {
    alignItems: 'center',
    backgroundColor: 'rgba(0,0,0,0.7)',
    flex: 1,
    justifyContent: 'center',
  },

  // Centered progress card displayed above the dimmed background.
  overlayCard: {
    alignItems: 'center',
    backgroundColor: colors.surface,
    borderRadius: 20,
    gap: 12,
    paddingHorizontal: 32,
    paddingVertical: 36,
    width: 280,
  },

  // Progress dialog title and additional preparation information.
  overlayTitle: {
    ...font.bold,
    color: colors.text,
    fontSize: 16,
    textAlign: 'center',
  },
  overlayHint: {
    ...font.regular,
    color: colors.textMuted,
    fontSize: 13,
    textAlign: 'center',
  },
})

// FEATURE 6 END
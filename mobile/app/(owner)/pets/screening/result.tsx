import { MaterialCommunityIcons } from '@expo/vector-icons'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useMemo, useState, type ComponentProps } from 'react'
import {
  ActivityIndicator,
  Image,
  Platform,
  Pressable,
  ScrollView,
  StatusBar,
  StyleSheet,
  Text,
  View,
} from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'

import { useTheme, type AppColors } from '../../../../src/context/ThemeContext'
import { font } from '../../../../src/theme/typography'
import type { Prediction, ScreeningResultState } from '../../../../ai/types/ai.types'
import { SCREENING_STATE_MESSAGES } from '../../../../ai/constants/diseases'
import { KNOWLEDGE } from '../../../../ai/decisionTree/knowledge'
import { CareGuidelinesCard } from '../../../../features/screening/components/CareGuidelinesCard'
import { SymptomSummaryCard } from '../../../../features/screening/components/SymptomSummaryCard'
import { useCreateScreening } from '../../../../features/screening/hooks/useCreateScreening'
import { buildScreeningSavePayload } from '../../../../features/screening/savePayload'
import {
  imageValidationPrecaution,
  SCREENING_IMAGE_PRECAUTION_MESSAGE,
} from '../../../../features/screening/constants'
import type {
  ClaudeAnalysisResponse,
  ClaudeImageSuitability,
} from '../../../../features/screening/types'

type IconName = ComponentProps<typeof MaterialCommunityIcons>['name']

const DISEASE_META: Record<string, { color: string; icon: IconName }> = {
  ALLERGIC_DERMATITIS: { color: '#E67E22', icon: 'alert-circle-outline' },
  BACTERIAL: { color: '#C0392B', icon: 'bacteria-outline' },
  FUNGAL: { color: '#8E44AD', icon: 'flower-tulip-outline' },
  HOTSPOT: { color: '#D35400', icon: 'fire' },
  MANGE: { color: '#27AE60', icon: 'bug-outline' },
}

const STATE_META: Record<ScreeningResultState, { color: string; icon: IconName }> = {
  DISEASE_DETECTED: { color: '#C0392B', icon: 'medical-bag' },
  NOT_SKIN_IMAGE: { color: '#E67E22', icon: 'image-off-outline' },
  UNCERTAIN: { color: '#F39C12', icon: 'help-circle-outline' },
  INVALID_IMAGE: { color: '#E74C3C', icon: 'image-off-outline' },
}

const GATE_META: Record<
  ClaudeImageSuitability,
  { color: string; icon: IconName; title: string }
> = {
  SUITABLE: {
    color: '#27AE60',
    icon: 'check-circle-outline',
    title: 'Image approved for screening',
  },
  POOR_QUALITY: {
    color: '#E67E22',
    icon: 'image-off-outline',
    title: 'Photo Needs Attention',
  },
  NOT_DOG_SKIN: {
    color: '#E67E22',
    icon: 'image-off-outline',
    title: 'Not a Dog Image',
  },
  SKIN_NOT_VISIBLE: {
    color: '#E67E22',
    icon: 'image-off-outline',
    title: 'Affected Skin Not Visible',
  },
  NO_VISIBLE_LESIONS: {
    color: '#27AE60',
    icon: 'check-circle-outline',
    title: 'No Visible Skin Concerns',
  },
  WOUND_OR_INJURY: {
    color: '#C0392B',
    icon: 'medical-bag',
    title: 'Possible Wound or Injury',
  },
  UNCERTAIN: {
    color: '#F39C12',
    icon: 'help-circle-outline',
    title: 'Unable to Assess',
  },
}

const RESULT_STATES = Object.keys(SCREENING_STATE_MESSAGES) as ScreeningResultState[]

function parseClaude(value?: string): ClaudeAnalysisResponse | null {
  if (!value) return null
  try {
    const parsed = JSON.parse(value) as Partial<ClaudeAnalysisResponse> | null
    if (!parsed || typeof parsed !== 'object' || typeof parsed.status !== 'string') {
      return null
    }
    return parsed as ClaudeAnalysisResponse
  } catch {
    return null
  }
}

/** Per-image report forwarded from the multi-image capture screen. */
interface ImageReportParam {
  uri?: string
  /** Percent scores (0-100), index-aligned with SCREENING_CLASS_ORDER. */
  scores?: number[]
  /** Cosine similarity against the training mean vector (0-1). */
  featureSimilarity?: number
  /** Signed Claude review token bound to this image's hash. */
  token?: string
}

function parseImageReports(value?: string): ImageReportParam[] {
  if (!value) return []
  try {
    const parsed = JSON.parse(value)
    return Array.isArray(parsed) ? (parsed as ImageReportParam[]) : []
  } catch {
    return []
  }
}

function parseScoreList(value?: string): number[] {
  if (!value) return []
  try {
    const parsed = JSON.parse(value)
    return Array.isArray(parsed) && parsed.every((n) => typeof n === 'number')
      ? (parsed as number[])
      : []
  } catch {
    return []
  }
}

function ConfidenceBar({ label, confidence, isTop, color }: {
  label: string
  confidence: number
  isTop: boolean
  color: string
}) {
  const { colors } = useTheme()
  const pct = Math.round(confidence)

  return (
    <View style={barStyles.row}>
      <View style={barStyles.labelRow}>
        <Text style={[barStyles.label, isTop && { color: colors.text }]} numberOfLines={1}>
          {isTop ? '★ ' : '  '}{label}
        </Text>
        <Text style={[barStyles.pct, isTop && { ...font.bold, color: colors.text }]}>{pct}%</Text>
      </View>
      <View style={[barStyles.track, { backgroundColor: colors.surfaceAlt }]}>
        <View
          style={[
            barStyles.fill,
            {
              backgroundColor: isTop ? color : colors.border,
              width: `${pct}%`,
            },
          ]}
        />
      </View>
    </View>
  )
}

const barStyles = StyleSheet.create({
  row: { gap: 6, marginBottom: 14 },
  labelRow: { alignItems: 'center', flexDirection: 'row', justifyContent: 'space-between' },
  label: { ...font.medium, color: '#A0A0A0', flex: 1, fontSize: 13 },
  pct: { ...font.semibold, color: '#A0A0A0', fontSize: 13, marginLeft: 8, minWidth: 36, textAlign: 'right' },
  track: { borderRadius: 4, height: 8, overflow: 'hidden', width: '100%' },
  fill: { borderRadius: 4, height: '100%' },
})

export default function ResultScreen() {
  const router = useRouter()
  const { colors, isDark } = useTheme()
  const createScreening = useCreateScreening()
  const [saveError, setSaveError] = useState(false)
  const params = useLocalSearchParams<{
    imageUri?: string
    petId?: string
    petName?: string
    predictions?: string
    modelVersion?: string
    inferenceTimeMs?: string
    state?: string
    stateMessage?: string
    deviceFailed?: string
    classifierSkipped?: string
    claude?: string
    claudeRequestFailed?: string
    answers?: string
    stoppingReason?: string
    answeredCount?: string
    totalQuestions?: string
    alreadySaved?: string
    imageReports?: string
    aggregatedScores?: string
    meanFeatureSimilarity?: string
    validImageCount?: string
    submittedImageCount?: string
  }>()
  const styles = useMemo(() => createStyles(colors), [colors])

  const deviceFailed = params.deviceFailed === 'true'
  const classifierSkipped = params.classifierSkipped === 'true'

  const screeningState: ScreeningResultState | null = deviceFailed || classifierSkipped
    ? null
    : RESULT_STATES.includes(params.state as ScreeningResultState)
      ? (params.state as ScreeningResultState)
      : 'UNCERTAIN'

  const predictions: Prediction[] = useMemo(() => {
    try {
      const parsed = JSON.parse(params.predictions || '[]')
      return Array.isArray(parsed) ? (parsed as Prediction[]) : []
    } catch {
      return []
    }
  }, [params.predictions])

  // Supplementary questionnaire answers (display context only). These never
  // alter the AI predictions, confidence, or the persisted screening record.
  const questionnaireAnswers: Record<string, string[]> = useMemo(() => {
    try {
      const parsed = JSON.parse(params.answers || '{}')
      return parsed && typeof parsed === 'object' && !Array.isArray(parsed)
        ? (parsed as Record<string, string[]>)
        : {}
    } catch {
      return {}
    }
  }, [params.answers])

  // Multi-image context: per-image reports, the consolidated score vector,
  // and the session counts. Empty/absent values keep the single-photo path.
  const imageReports = useMemo(() => parseImageReports(params.imageReports), [params.imageReports])
  const aggregatedScores = useMemo(() => parseScoreList(params.aggregatedScores), [params.aggregatedScores])
  const meanFeatureSimilarity = useMemo(() => {
    if (!params.meanFeatureSimilarity) return null
    const value = Number(params.meanFeatureSimilarity)
    return Number.isFinite(value) ? value : null
  }, [params.meanFeatureSimilarity])
  const validImageCount = Number(params.validImageCount) || 0
  const submittedImageCount = Number(params.submittedImageCount) || 0
  const isMultiImage = imageReports.length > 1 || validImageCount > 1

  /** Thumbnails shown in the report strip (cover first, capped at 5). */
  const reportUris = useMemo(() => {
    const fromReports = imageReports
      .map((report) => report.uri)
      .filter((uri): uri is string => typeof uri === 'string' && uri.length > 0)
    if (fromReports.length > 0) return fromReports.slice(0, 5)
    return params.imageUri ? [params.imageUri] : []
  }, [imageReports, params.imageUri])

  const symptomRows = useMemo(() => {
    const rows: { question: string; answer: string }[] = []
    for (const question of KNOWLEDGE.questions) {
      const selectedIds = questionnaireAnswers[question.id]
      if (!Array.isArray(selectedIds) || selectedIds.length === 0) continue
      const labels = selectedIds.map(
        (id) => question.options.find((option) => option.id === id)?.label ?? id,
      )
      rows.push({ question: question.text, answer: labels.join(', ') })
    }
    return rows
  }, [questionnaireAnswers])

  const answeredCount = Number(params.answeredCount) || 0
  const totalQuestions = Number(params.totalQuestions) || 0
  const alreadySaved = params.alreadySaved === 'true'
  // Tracks whether this result is already on the server, whether it arrived
  // pre-saved from the questionnaire step or was saved from this screen.
  const [saved, setSaved] = useState(alreadySaved)
  // Id of the screening created from this screen; the booking wizard needs it.
  const [savedId, setSavedId] = useState<string | null>(null)

  const claudeResponse = useMemo(() => parseClaude(params.claude), [params.claude])
  // NOT_CONFIGURED is rejected while collecting photos, so no preview-only
  // result can ever reach this screen; canBook also requires a claude token.
  const gateFindings = classifierSkipped ? claudeResponse?.result ?? null : null
  const gateMeta = gateFindings ? GATE_META[gateFindings.image_suitability] : null
  // Every non-SUITABLE image shows the single universal precaution; the
  // backend's specific status/reason stays internal.
  const gatePrecaution = gateFindings
    ? imageValidationPrecaution(gateFindings.image_suitability)
    : null
  const gateTitle =
    gateFindings && gatePrecaution ? 'Photo Needs Attention' : gateMeta?.title ?? ''
  const gateMessage = gatePrecaution
    ? SCREENING_IMAGE_PRECAUTION_MESSAGE
    : gateFindings?.screening_message ?? ''
  const sorted = useMemo(
    () => [...predictions].sort((a, b) => b.confidence - a.confidence),
    [predictions],
  )
  const top = sorted[0] ?? null
  const topMeta = top
    ? DISEASE_META[top.disease] ?? { color: colors.primary, icon: 'help-circle-outline' }
    : null
  const stateMeta = screeningState ? STATE_META[screeningState] : null
  const stateConfig = screeningState ? SCREENING_STATE_MESSAGES[screeningState] : null

  const hasValidPet = !!params.petId && params.petId !== 'unknown'
  const canBook =
    !deviceFailed &&
    !classifierSkipped &&
    screeningState === 'DISEASE_DETECTED' &&
    !!top &&
    hasValidPet &&
    !!params.imageUri &&
    !!claudeResponse?.token

  /**
   * Persist this screening. `onSaved` runs only after the server confirms and
   * receives the created screening id, so callers can chain navigation without
   * ever saving silently twice.
   */
  const saveScreening = (onSaved: (savedSid: string) => void) => {
    if (!canBook || !params.petId || createScreening.isPending) return
    if (saved) {
      if (savedId) onSaved(savedId)
      return
    }
    // Sole primary result: the persisted prediction and confidence come
    // exclusively from the raw on-device AI output (`top`). Questionnaire
    // answers are persisted only as supplementary display rows
    // (`symptom_answers`) and can never influence prediction or confidence.
    if (!top) return
    setSaveError(false)
    // Multi-image sessions carry the per-image reports and the consolidated
    // aggregates; single-photo sessions keep the original payload shape.
    const multiImageFields =
      imageReports.length > 1
        ? {
            imageUris: imageReports
              .map((report) => report.uri)
              .filter((uri): uri is string => typeof uri === 'string' && uri.length > 0),
            claudeTokens: imageReports.map((report) => report.token ?? ''),
            imageScores: imageReports.map((report) =>
              Array.isArray(report.scores) ? report.scores : [],
            ),
            aggregatedScores: aggregatedScores.length > 0 ? aggregatedScores : undefined,
            imageCount: submittedImageCount || imageReports.length,
            validImageCount: validImageCount || imageReports.length,
          }
        : {}
    createScreening.mutate(
      buildScreeningSavePayload(top, {
        petId: params.petId,
        modelVersion: params.modelVersion,
        inferenceTimeMs: params.inferenceTimeMs,
        imageUri: params.imageUri,
        claudeToken: claudeResponse?.token || undefined,
        device: Platform.OS,
        symptomAnswers: symptomRows.length > 0 ? symptomRows : undefined,
        ...multiImageFields,
      }),
      {
        onSuccess: (created) => {
          setSaved(true)
          setSavedId(created.ais_id)
          onSaved(created.ais_id)
        },
        onError: () => {
          setSaveError(true)
        },
      },
    )
  }

  /** Save only: the owner keeps the result on screen with a saved confirmation. */
  const handleSave = () => {
    saveScreening(() => {})
  }

  /** Save when needed, then open the booking wizard with the scan attached. */
  const handleBookAppointment = () => {
    saveScreening((savedSid) => {
      router.replace({
        pathname: '/(owner)/appointments/book',
        params: { petId: params.petId, screeningId: savedSid },
      })
    })
  }

  const scanAgain = () => {
    router.replace({
      pathname: '/(owner)/pets/screening',
      params: { petId: params.petId, petName: params.petName },
    })
  }

  return (
    <SafeAreaView edges={['left', 'right']} style={styles.safeArea}>
      <StatusBar barStyle={isDark ? 'light-content' : 'dark-content'} backgroundColor={styles.safeArea.backgroundColor} />

      <View style={styles.header}>
        <Pressable onPress={() => router.back()} hitSlop={8} style={styles.headerBack}>
          <MaterialCommunityIcons color={colors.text} name="arrow-left" size={22} />
        </Pressable>
        <Text style={styles.headerTitle}>Screening Result</Text>
        <View style={styles.headerRight} />
      </View>

      <ScrollView contentContainerStyle={styles.content} showsVerticalScrollIndicator={false}>
        <View style={styles.imageRow}>
          {reportUris.length > 1 ? (
            <View style={styles.thumbStrip}>
              {reportUris.map((uri, index) => (
                <Image key={`${index}-${uri}`} source={{ uri }} style={styles.thumbSmall} />
              ))}
            </View>
          ) : reportUris.length === 1 ? (
            <Image source={{ uri: reportUris[0] }} style={styles.thumbnail} />
          ) : (
            <View style={styles.thumbnailPlaceholder}>
              <MaterialCommunityIcons color={colors.primary} name="paw" size={24} />
            </View>
          )}
          <View style={styles.imageInfo}>
            <Text style={styles.petName}>{params.petName || 'Your pet'}</Text>
            <Text style={styles.timestamp}>
              {validImageCount > 0 || submittedImageCount > 0
                ? `Photos analyzed: ${validImageCount} of ${submittedImageCount}`
                : 'Scan'}
            </Text>
          </View>
        </View>

        {classifierSkipped && gateFindings && gateMeta && (
          <>
            <Text style={styles.sectionLabel}>IMAGE VALIDATION</Text>
            <View style={[styles.stateCard, { borderColor: gateMeta.color + '40' }]}>
              <View style={[styles.stateIconCircle, { backgroundColor: gateMeta.color + '18' }]}>
                <MaterialCommunityIcons color={gateMeta.color} name={gateMeta.icon} size={32} />
              </View>
              <Text style={[styles.stateTitle, { color: gateMeta.color }]}>{gateTitle}</Text>
              <Text style={styles.stateMessage}>{gateMessage}</Text>
              <Text style={styles.gateNote}>
                No on-device disease prediction was produced for this photo.
              </Text>
            </View>
          </>
        )}

        {classifierSkipped && !gateFindings && (
          <>
            <Text style={styles.sectionLabel}>IMAGE VALIDATION</Text>
            <View style={[styles.stateCard, { borderColor: colors.error + '40' }]}>
              <View style={[styles.stateIconCircle, { backgroundColor: colors.errorBg }]}>
                <MaterialCommunityIcons color={colors.error} name="alert-circle-outline" size={32} />
              </View>
              <Text style={[styles.stateTitle, { color: colors.error }]}>
                Image validation unavailable
              </Text>
              <Text style={styles.stateMessage}>
                No on-device disease prediction was produced. Please try another photo.
              </Text>
            </View>
          </>
        )}

        {!classifierSkipped && (
          <Text style={styles.sectionLabel}>AI Preliminary Screening Result</Text>
        )}

        {!classifierSkipped && deviceFailed && (
          <View style={[styles.stateCard, { borderColor: colors.error + '40' }]}>
            <View style={[styles.stateIconCircle, { backgroundColor: colors.errorBg }]}>
              <MaterialCommunityIcons color={colors.error} name="cellphone-off" size={32} />
            </View>
            <Text style={[styles.stateTitle, { color: colors.error }]}>
              On-device analysis unavailable
            </Text>
            <Text style={styles.stateMessage}>
              No prediction was produced, so none is shown. The screening result is
              not a diagnosis. Please consult a veterinarian.
            </Text>
          </View>
        )}

        {!deviceFailed && screeningState === 'DISEASE_DETECTED' && top && topMeta && (
          <>
            <View style={[styles.topCard, { borderColor: topMeta.color + '30' }]}>
              <View style={[styles.topIconCircle, { backgroundColor: topMeta.color + '18' }]}>
                <MaterialCommunityIcons color={topMeta.color} name={topMeta.icon} size={28} />
              </View>
              <Text style={styles.topLabel}>Predicted Condition</Text>
              <Text style={[styles.topDisease, { color: topMeta.color }]}>{top.label}</Text>
              <View style={styles.confidenceBadge}>
                <Text style={[styles.confidenceText, { color: topMeta.color }]}>
                  {Math.round(top.confidence)}%
                </Text>
                <Text style={styles.confidenceLabel}>
                  {isMultiImage ? 'average model confidence' : 'model confidence'}
                </Text>
              </View>
              <Text style={styles.comparisonText}>
                {isMultiImage
                  ? `Average across ${validImageCount} analyzed photos. Raw output from the on-device model. It is not a diagnosis.`
                  : 'Raw output from the on-device model. It is not a diagnosis.'}
              </Text>
            </View>

            <View style={styles.breakdownCard}>
              <Text style={styles.breakdownTitle}>
                {isMultiImage ? 'Top 3 Average Model Scores' : 'Top 3 Predictions'}
              </Text>
              {sorted.slice(0, 3).map((pred, i) => {
                const meta = DISEASE_META[pred.disease] ?? { color: colors.primary }
                return (
                  <ConfidenceBar
                    key={pred.disease}
                    label={pred.label}
                    confidence={pred.confidence}
                    isTop={i === 0}
                    color={meta.color}
                  />
                )
              })}
              {meanFeatureSimilarity !== null && (
                <Text style={styles.similarityText}>
                  Average image similarity: {Math.round(meanFeatureSimilarity * 100)}%
                  {' \u2014 '}higher values indicate more skin-like content.
                </Text>
              )}
            </View>
          </>
        )}

        {!deviceFailed && screeningState === 'DISEASE_DETECTED' && top && (
          <CareGuidelinesCard prediction={top.disease} />
        )}

        {!deviceFailed && screeningState === 'DISEASE_DETECTED' && symptomRows.length > 0 && (
          <SymptomSummaryCard
            rows={symptomRows}
            answeredCount={answeredCount}
            totalQuestions={totalQuestions}
            collapsible={true}
          />
        )}

        {!deviceFailed && screeningState !== 'DISEASE_DETECTED' && stateMeta && stateConfig && (
          <View style={[styles.stateCard, { borderColor: stateMeta.color + '30' }]}>
            <View style={[styles.stateIconCircle, { backgroundColor: stateMeta.color + '18' }]}>
              <MaterialCommunityIcons color={stateMeta.color} name={stateMeta.icon} size={32} />
            </View>
            <Text style={[styles.stateTitle, { color: stateMeta.color }]}>{stateConfig.title}</Text>
            <Text style={styles.stateMessage}>
              {params.stateMessage || stateConfig.message}
            </Text>
          </View>
        )}

        <View style={[styles.infoCard, { backgroundColor: colors.surfaceAlt }]}>
          <MaterialCommunityIcons color={colors.textMuted} name="information-outline" size={16} />
          <Text style={styles.infoText}>
            {classifierSkipped || deviceFailed
              ? 'Image validation was used to decide whether on-device screening was appropriate. It is not a diagnosis. Consult a vet for definitive results.'
              : 'AI-assisted screening is preliminary and does not replace professional veterinary diagnosis. The on-device AI result is the primary prediction. Questionnaire answers are supplementary and never modify the AI prediction or confidence. Consult a vet for definitive results.'}
          </Text>
        </View>

        {canBook && (
          <Pressable
            accessibilityLabel="Save this screening result"
            disabled={saved || createScreening.isPending}
            onPress={handleSave}
            style={[
              styles.actionBtn,
              styles.primaryBtn,
              (saved || createScreening.isPending) && styles.actionBtnDisabled,
            ]}
          >
            {createScreening.isPending ? (
              <ActivityIndicator color="#FFF" size="small" />
            ) : (
              <MaterialCommunityIcons
                color="#FFF"
                name={saved ? 'check-circle-outline' : 'content-save-outline'}
                size={16}
              />
            )}
            <Text style={[styles.actionBtnText, { color: '#FFF' }]}>
              {createScreening.isPending ? 'Saving...' : saved ? 'Saved' : 'Save Result'}
            </Text>
          </Pressable>
        )}

        {canBook && saved && (
          <View style={styles.savedRow}>
            <MaterialCommunityIcons color="#27AE60" name="check-circle" size={16} />
            <Text style={styles.savedText}>
              Saved to your pet&apos;s records. You can book now or later.
            </Text>
          </View>
        )}

        {canBook && (
          <Pressable
            accessibilityLabel="Book an appointment"
            disabled={createScreening.isPending}
            onPress={handleBookAppointment}
            style={[
              styles.actionBtn,
              styles.secondaryBtn,
              styles.bookBtn,
              { borderColor: colors.border },
              createScreening.isPending && styles.actionBtnDisabled,
            ]}
          >
            <MaterialCommunityIcons color={colors.primary} name="calendar-plus" size={16} />
            <Text style={[styles.actionBtnText, { color: colors.primary }]}>
              Book an Appointment
            </Text>
          </Pressable>
        )}

        {saveError && (
          <View style={styles.saveErrorRow}>
            <MaterialCommunityIcons color={colors.error} name="alert-circle-outline" size={16} />
            <Text style={[styles.saveErrorText, { color: colors.error }]}>
              Couldn&apos;t save the screening. Check your connection and try again.
            </Text>
          </View>
        )}

        <Pressable
          onPress={scanAgain}
          style={[styles.actionBtn, styles.secondaryBtn, styles.scanAgainBtn, { borderColor: colors.border }]}
        >
          <MaterialCommunityIcons color={colors.primary} name="camera" size={16} />
          <Text style={[styles.actionBtnText, { color: colors.primary }]}>
            {classifierSkipped ? 'Choose Another Photo' : 'Scan Again'}
          </Text>
        </Pressable>
      </ScrollView>
    </SafeAreaView>
  )
}

const createStyles = (colors: AppColors) => StyleSheet.create({
  safeArea: { flex: 1, backgroundColor: colors.bg },
  header: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: 10,
    paddingHorizontal: 24,
    paddingVertical: 12,
  },
  headerBack: {
    alignItems: 'center',
    borderRadius: 20,
    height: 40,
    justifyContent: 'center',
    width: 40,
  },
  headerTitle: { ...font.extrabold, color: colors.text, flex: 1, fontSize: 20 },
  headerRight: { width: 40 },

  content: { paddingHorizontal: 24, paddingTop: 8, paddingBottom: 24 },

  sectionLabel: {
    ...font.bold,
    color: colors.textMuted,
    fontSize: 11,
    letterSpacing: 0.5,
    marginBottom: 10,
    marginTop: 4,
    textTransform: 'uppercase',
  },

  imageRow: { alignItems: 'center', flexDirection: 'row', gap: 14, marginBottom: 20 },
  thumbnail: { borderRadius: 14, height: 56, width: 56 },
  thumbStrip: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, maxWidth: 132 },
  thumbSmall: { borderRadius: 8, height: 38, width: 38 },
  thumbnailPlaceholder: {
    alignItems: 'center',
    backgroundColor: colors.surfaceAlt,
    borderRadius: 14,
    height: 56,
    justifyContent: 'center',
    width: 56,
  },
  imageInfo: { flex: 1 },
  petName: { ...font.bold, color: colors.text, fontSize: 16 },
  timestamp: { ...font.regular, color: colors.textMuted, fontSize: 12, lineHeight: 17, marginTop: 2 },

  topCard: {
    alignItems: 'center',
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderRadius: 20,
    borderWidth: 1,
    marginBottom: 16,
    paddingHorizontal: 24,
    paddingTop: 28,
    paddingBottom: 24,
  },
  topIconCircle: {
    alignItems: 'center',
    borderRadius: 32,
    height: 64,
    justifyContent: 'center',
    marginBottom: 12,
    width: 64,
  },
  topLabel: { ...font.semibold, color: colors.textMuted, fontSize: 11, letterSpacing: 0.5, textTransform: 'uppercase' },
  topDisease: { ...font.extrabold, fontSize: 22, marginTop: 6 },
  confidenceBadge: { alignItems: 'center', flexDirection: 'row', gap: 6, marginTop: 10 },
  confidenceText: { ...font.extrabold, fontSize: 32 },
  confidenceLabel: { ...font.medium, color: colors.textMuted, fontSize: 13 },

  breakdownCard: {
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderRadius: 16,
    borderWidth: 1,
    marginBottom: 16,
    padding: 18,
  },
  breakdownTitle: { ...font.bold, color: colors.text, fontSize: 15, marginBottom: 16 },
  similarityText: {
    color: colors.textMuted,
    fontSize: 11,
    lineHeight: 16,
    marginTop: 2,
    textAlign: 'center',
  },
  comparisonText: {
    color: colors.textMuted,
    fontSize: 12,
    fontStyle: 'italic',
    lineHeight: 17,
    marginTop: 10,
    textAlign: 'center',
  },
  stateCard: {
    alignItems: 'center',
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderRadius: 20,
    borderWidth: 1,
    marginBottom: 16,
    paddingHorizontal: 24,
    paddingTop: 32,
    paddingBottom: 28,
  },
  stateIconCircle: {
    alignItems: 'center',
    borderRadius: 40,
    height: 80,
    justifyContent: 'center',
    marginBottom: 16,
    width: 80,
  },
  stateTitle: { ...font.extrabold, fontSize: 20, textAlign: 'center' },
  stateMessage: {
    ...font.regular,
    color: colors.textMuted,
    fontSize: 14,
    lineHeight: 20,
    marginTop: 10,
    textAlign: 'center',
  },
  gateNote: {
    ...font.semibold,
    color: colors.textSecondary,
    fontSize: 12,
    lineHeight: 17,
    marginTop: 10,
    textAlign: 'center',
  },

  infoCard: {
    alignItems: 'flex-start',
    borderRadius: 12,
    flexDirection: 'row',
    gap: 10,
    paddingHorizontal: 14,
    paddingVertical: 12,
  },
  infoText: { ...font.regular, color: colors.textMuted, flex: 1, fontSize: 12, lineHeight: 17 },

  actionBtn: {
    alignItems: 'center',
    borderRadius: 12,
    flexDirection: 'row',
    gap: 6,
    justifyContent: 'center',
    paddingVertical: 14,
    width: '100%',
  },
  actionBtnDisabled: { opacity: 0.6 },
  primaryBtn: { backgroundColor: '#B96534', marginTop: 16 },
  secondaryBtn: { backgroundColor: colors.surface, borderWidth: 1.5 },
  bookBtn: { marginTop: 12 },
  scanAgainBtn: { marginTop: 12 },
  actionBtnText: { ...font.bold, fontSize: 14 },

  savedRow: {
    alignItems: 'center',
    backgroundColor: colors.surface,
    borderColor: '#27AE60',
    borderRadius: 12,
    borderWidth: 1,
    flexDirection: 'row',
    gap: 8,
    marginTop: 12,
    paddingHorizontal: 14,
    paddingVertical: 10,
  },
  savedText: { ...font.semibold, color: colors.textSecondary, flex: 1, fontSize: 12, lineHeight: 17 },

  saveErrorRow: {
    alignItems: 'center',
    backgroundColor: colors.surface,
    borderColor: colors.error,
    borderRadius: 12,
    borderWidth: 1,
    flexDirection: 'row',
    gap: 8,
    marginTop: 12,
    paddingHorizontal: 14,
    paddingVertical: 10,
  },
  saveErrorText: { ...font.semibold, flex: 1, fontSize: 12, lineHeight: 17 },
})

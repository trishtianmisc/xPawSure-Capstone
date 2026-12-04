
import { MaterialCommunityIcons } from '@expo/vector-icons'
import { useLocalSearchParams } from 'expo-router'
import { useCallback, useMemo } from 'react'
import {
  ActivityIndicator,
  Image,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native'

import { useTheme, type AppColors } from '../../../src/context/ThemeContext'
import { usePullToRefresh } from '../../../src/hooks/usePullToRefresh'
import { font } from '../../../src/theme/typography'
import { formatDateTime as formatManilaDateTime } from '../../../src/utils/datetime'
import { KNOWLEDGE } from '../../../ai/decisionTree/knowledge'
import { CareGuidelinesCard } from '../components/CareGuidelinesCard'
import { SymptomSummaryCard } from '../components/SymptomSummaryCard'
import { DISEASE_META, screeningStatusPill } from '../constants'
import { useScreening } from '../hooks/useScreening'
import { useScreeningDetailBack } from '../hooks/useScreeningDetailBack'
import { useMedicalRecordLinks } from '../../records/hooks/useMedicalRecordLinks'
import { consultationLinkLabel } from '../../records/lib/medicalRecordLinks'

/**
 * Formats an ISO date string into a readable date and time.
 * Uses the Manila date/time utility for consistent Philippine time.
 */
function formatDateTime(iso: string): string {
  return formatManilaDateTime(iso, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

/**
 * Main screen for viewing an individual screening record.
 * This screen displays the saved prediction, screening metadata,
 * linked consultations, care guidelines, and questionnaire answers.
 */
export default function ScreeningDetailsScreen() {
  // Gets the current app theme colors.
  const { colors } = useTheme()

  // Rebuilds the screen styles when the theme changes.
  const styles = useMemo(() => createStyles(colors), [colors])

  // Reads the screening ID and navigation origin from the route.
  const { id, fromConsultation } = useLocalSearchParams<{
    id?: string
    fromConsultation?: string
  }>()

  // Fetches the screening record using its ID.
  const { data: screening, isLoading, isError, refetch } = useScreening(id)

  // Creates a refresh function for the screening query.
  const refreshScreening = useCallback(() => refetch(), [refetch])

  // Handles pull-to-refresh behavior.
  const { refreshing, onRefresh } = usePullToRefresh(refreshScreening)

  // Determines the correct back-navigation destination.
  const handleBack = useScreeningDetailBack(fromConsultation)

  // Provides navigation to linked consultation records.
  const { viewConsultation } = useMedicalRecordLinks()

  // Gets the color and metadata associated with the predicted disease.
  // Uses the primary theme color if no disease metadata is available.
  const diseaseMeta = screening ? DISEASE_META[screening.disease_code] ?? null : null
  const diseaseColor: string = diseaseMeta?.color ?? colors.primary

  // Determines which status badge should be displayed.
  const statusPill = screening
    ? screeningStatusPill(screening.is_consulted, screening.is_booked)
    : null

  // Gets questionnaire answers saved with the screening.
  // An empty array is used when no answers are available.
  const symptomRows = screening?.symptom_answers ?? []

  /**
   * Reusable function for displaying a label and its corresponding value.
   * Example: Scanned | 18 Nov 2026
   */
  const metaRow = (label: string, value: string) => (
    <View key={label} style={styles.metaRow}>
      <Text style={styles.metaLabel}>{label}</Text>
      <Text style={styles.metaValue}>{value}</Text>
    </View>
  )

  return (
    <View style={styles.screen}>

      {/* Screen header with a back button and title. */}
      <View style={styles.header}>
        <Pressable
          accessibilityLabel="Go back"
          accessibilityRole="button"
          onPress={handleBack}
          style={styles.headerBack}
        >
          <MaterialCommunityIcons color={colors.text} name="arrow-left" size={22} />
        </Pressable>

        <Text style={styles.headerTitle}>Screening Details</Text>
        <View style={styles.headerRight} />
      </View>

      {/* Scrollable content with pull-to-refresh functionality. */}
      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={
          <RefreshControl
            colors={[colors.primary]}
            onRefresh={() => void onRefresh()}
            refreshing={refreshing}
            tintColor={colors.primary}
          />
        }
        showsVerticalScrollIndicator={false}
      >
        {/* Shows a loading spinner while the screening is being fetched. */}
        {isLoading ? (
          <View style={styles.statusState}>
            <ActivityIndicator color={colors.primary} />
          </View>

        // Shows an error message if the request fails.
        ) : isError ? (
          <Text style={styles.statusText}>
            We couldn&apos;t load this screening. Please try again.
          </Text>

        // Handles cases where the screening record no longer exists.
        ) : !screening ? (
          <Text style={styles.statusText}>
            This screening log is no longer available. Scan your pet&apos;s skin to start a new
            screening.
          </Text>

        // Displays the screening details when the record is available.
        ) : (
          <>
            {/* Main screening result card. */}
            <View style={styles.card}>

              {/* Displays the uploaded screening image or a placeholder. */}
              {screening.image?.url ? (
                <Image source={{ uri: screening.image.url }} style={styles.imageFull} />
              ) : (
                <View style={styles.imagePlaceholder}>
                  <MaterialCommunityIcons color={colors.textMuted} name="paw" size={28} />
                </View>
              )}

              {/* Pet name and screening status badge. */}
              <View style={styles.titleRow}>
                <Text numberOfLines={1} style={styles.petName}>
                  {screening.pet_name}
                </Text>

                {statusPill ? (
                  <View style={[styles.statusPill, { backgroundColor: statusPill.bg }]}>
                    <Text style={[styles.statusPillText, { color: statusPill.fg }]}>
                      {statusPill.label}
                    </Text>
                  </View>
                ) : null}
              </View>

              {/* Predicted disease or skin condition. */}
              <Text style={styles.sectionLabel}>PREDICTED CONDITION</Text>
              <Text style={[styles.disease, { color: diseaseColor }]}>
                {screening.disease}
              </Text>

              {/* Displays the model's confidence percentage. */}
              <View style={styles.confidenceRow}>
                <Text style={[styles.confidenceValue, { color: diseaseColor }]}>
                  {Math.round(Number(screening.ais_confidence))}%
                </Text>
                <Text style={styles.confidenceLabel}>model confidence</Text>
              </View>

              {/* Screening metadata. */}
              {metaRow('Scanned', formatDateTime(screening.ais_created_at))}
              {metaRow('Model', screening.ais_model_version)}

              {/* Shows inference time only when it is available. */}
              {screening.ais_inference_time_ms !== null
                ? metaRow('Inference', `${screening.ais_inference_time_ms} ms`)
                : null}

              {/* Shows the device name when available. */}
              {screening.ais_device ? metaRow('Device', screening.ais_device) : null}

              {metaRow('Source', 'On-device screening')}
            </View>

            {/* ⭐ Existing feature: linked consultation records.
                Each consultation row opens its corresponding medical record. */}
            {(screening.linked_consultations ?? []).map((consultation) => (
              <Pressable
                key={consultation.kind}
                accessibilityLabel={consultationLinkLabel(consultation.kind)}
                accessibilityRole="button"
                onPress={() =>
                  viewConsultation(
                    screening.ais_id,
                    consultation.id,
                    fromConsultation,
                  )
                }
                style={styles.consultationLink}
              >
                <MaterialCommunityIcons color={colors.primary} name="stethoscope" size={24} />

                <View style={styles.consultationCopy}>
                  <Text style={styles.consultationTitle}>
                    {consultationLinkLabel(consultation.kind)}
                  </Text>

                  <Text style={styles.consultationMeta}>
                    {formatDateTime(consultation.created_at)} · {consultation.veterinarian}
                  </Text>
                </View>

                <MaterialCommunityIcons
                  color={colors.textMuted}
                  name="chevron-right"
                  size={20}
                />
              </Pressable>
            ))}

            {/* Displays care recommendations for the predicted condition. */}
            <CareGuidelinesCard prediction={screening.disease_code} />

            {/* Displays the questionnaire answers associated with this screening. */}
            <SymptomSummaryCard
              rows={symptomRows}
              answeredCount={symptomRows.length}
              totalQuestions={KNOWLEDGE.questions.length}
              collapsible={true}
            />

            {/* Important AI screening disclaimer for users. */}
            <View style={styles.infoCard}>
              <MaterialCommunityIcons
                color={colors.textMuted}
                name="information-outline"
                size={16}
              />

              <Text style={styles.infoText}>
                AI-assisted screening does not replace professional veterinary diagnosis. The
                on-device prediction is the primary result and is never merged with any other
                output into one probability. Care guidelines are general veterinarian-approved
                guidance, not a prescription. Consult a veterinarian for definitive results.
              </Text>
            </View>
          </>
        )}
      </ScrollView>
    </View>
  )
}

/**
 * Styles for the Screening Details screen.
 * Colors are obtained from AppColors so the screen supports the app theme.
 */
const createStyles = (colors: AppColors) =>
  StyleSheet.create({

    // Consultation link card styles.
    consultationLink: {
      alignItems: 'center',
      backgroundColor: colors.surfaceAlt,
      borderColor: colors.border,
      borderRadius: 14,
      borderWidth: 1,
      flexDirection: 'row',
      gap: 12,
      marginBottom: 12,
      padding: 16,
    },
    consultationCopy: { flex: 1, gap: 4 },
    consultationTitle: { ...font.bold, color: colors.primary, fontSize: 15 },
    consultationMeta: { ...font.regular, color: colors.textSecondary, fontSize: 12 },

    // Main screen background and scroll content.
    screen: { backgroundColor: colors.surface, flex: 1 },
    content: { gap: 4, paddingBottom: 24, paddingHorizontal: 20, paddingTop: 10 },

    // Loading and error message styles.
    statusState: { alignItems: 'center', justifyContent: 'center', minHeight: 160 },
    statusText: {
      ...font.regular,
      color: colors.textSecondary,
      fontSize: 14,
      lineHeight: 20,
      textAlign: 'center',
    },

    // Header and back button styles.
    header: { height: 50, marginHorizontal: 10, marginBottom: 8, marginTop: -10 },
    headerBack: {
      alignItems: 'center',
      height: 50,
      justifyContent: 'center',
      marginTop: 20,
      width: 50,
    },
    headerTitle: {
      ...font.extrabold,
      color: colors.text,
      fontSize: 20,
      marginLeft: 50,
      marginTop: -40,
    },
    headerRight: { width: 20 },

    // Main screening result card.
    card: {
      backgroundColor: colors.surface,
      borderColor: colors.border,
      borderRadius: 14,
      borderWidth: 1,
      gap: 8,
      marginBottom: 16,
      padding: 16,
    },

    // Screening image and fallback placeholder.
    imageFull: { borderRadius: 12, height: 200, width: '100%' },
    imagePlaceholder: {
      alignItems: 'center',
      backgroundColor: colors.surfaceAlt,
      borderRadius: 12,
      height: 120,
      justifyContent: 'center',
      width: '100%',
    },

    // Pet name and screening status badge.
    titleRow: {
      alignItems: 'center',
      flexDirection: 'row',
      justifyContent: 'space-between',
    },
    petName: {
      ...font.bold,
      color: colors.text,
      flex: 1,
      fontSize: 16,
      marginRight: 10,
    },
    statusPill: { borderRadius: 6, paddingHorizontal: 8, paddingVertical: 3 },
    statusPillText: { ...font.bold, fontSize: 11 },

    // Label for the predicted skin condition.
    sectionLabel: {
      ...font.bold,
      color: colors.textMuted,
      fontSize: 11,
      letterSpacing: 0.6,
      marginBottom: 4,
      marginTop: 4,
      textTransform: 'uppercase',
    },

    // Disease prediction and confidence percentage.
    disease: { ...font.extrabold, fontSize: 22 },
    confidenceRow: {
      alignItems: 'baseline',
      flexDirection: 'row',
      gap: 8,
      marginBottom: 6,
    },
    confidenceValue: { ...font.extrabold, fontSize: 20 },
    confidenceLabel: { ...font.regular, color: colors.textSecondary, fontSize: 13 },

    // Rows showing screening metadata such as date, model, and device.
    metaRow: {
      alignItems: 'center',
      flexDirection: 'row',
      justifyContent: 'space-between',
      marginTop: 2,
    },
    metaLabel: { ...font.regular, color: colors.textSecondary, fontSize: 13 },
    metaValue: {
      ...font.semibold,
      color: colors.text,
      flexShrink: 1,
      fontSize: 13,
      marginLeft: 12,
      textAlign: 'right',
    },

    // AI screening disclaimer card.
    infoCard: {
      alignItems: 'flex-start',
      backgroundColor: colors.surfaceAlt,
      borderRadius: 12,
      flexDirection: 'row',
      gap: 8,
      marginTop: 4,
      padding: 12,
    },
    infoText: {
      ...font.regular,
      color: colors.textSecondary,
      flex: 1,
      fontSize: 12,
      lineHeight: 17,
    },
  })

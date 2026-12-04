
import { MaterialCommunityIcons } from '@expo/vector-icons'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useCallback, useMemo } from 'react'
import {
  ActivityIndicator,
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
import { formatDate } from '../../../src/utils/datetime'
import { screeningStatusPill } from '../constants'
import { useAllScreenings } from '../hooks/useAllScreenings'

/**
 * ScreeningHistoryScreen
 *
 * Displays all screening records belonging to the user.
 * Users can view screening status, predicted conditions,
 * confidence scores, dates, and open individual screening details.
 */
export default function ScreeningHistoryScreen() {

  // Provides navigation between screens.
  const router = useRouter()

  // Gets the application's current theme colors.
  const { colors } = useTheme()

  // Generates styles based on the current theme.
  const styles = useMemo(() => createStyles(colors), [colors])

  // Gets optional pet context from the route parameters.
  const { petId, petName } = useLocalSearchParams<{ petId?: string; petName?: string }>()

  // Fetches screening records, scoped to the selected pet when provided.
  const { data, isLoading, isError, refetch } = useAllScreenings(petId)

  // Creates a reusable function to reload screening records.
  const refreshScreenings = useCallback(() => refetch(), [refetch])

  // Handles the pull-to-refresh state and action.
  const { refreshing, onRefresh } = usePullToRefresh(refreshScreenings)


  /**
   * Handles the back button.
   *
   * If the user came from a pet profile, return to that profile.
   * Otherwise, go to the previous screen if possible.
   * If there is no previous screen, return to the pets page.
   */
  const handleBack = () => {
    if (petId) {
      router.replace(`/(owner)/pets/${petId}`)
    } else if (router.canGoBack()) {
      router.back()
    } else {
      router.replace('/(owner)/pets')
    }
  }

  // Extracts screening results from the API response.
  // Uses an empty array when no records are available.
  const screenings = data?.results ?? []

  return (
    <View style={styles.screen}>

      {/* ==============================
          SCREEN HEADER
          Contains the back button and page title.
      ============================== */}
      <View style={styles.header}>

        {/* Back button that uses the handleBack function. */}
        <Pressable
          accessibilityLabel="Go back"
          accessibilityRole="button"
          onPress={handleBack}
          style={styles.headerBack}
        >
          <MaterialCommunityIcons
            color={colors.text}
            name="arrow-left"
            size={22}
          />
        </Pressable>
        <Text style={styles.headerTitle}>
          {petId ? `${petName || 'Pet'}'s Screening History` : 'Screening History'}
        </Text>

        {/* Right-side spacing to balance the header layout. */}
        <View style={styles.headerRight} />
      </View>

      {/* ==============================
          SCREENING HISTORY LIST
          Scrollable content with pull-to-refresh.
      ============================== */}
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

        {/* LOADING STATE:
            Shows a spinner while screening records are being fetched. */}
        {isLoading ? (
          <View style={styles.statusState}>
            <ActivityIndicator color={colors.primary} />
          </View>

        // ERROR STATE:
        // Displays a message if the API request fails.
        ) : isError ? (
          <Text style={styles.statusText}>
            We couldn&apos;t load your screening history. Please try again.
          </Text>

        // SUCCESS STATE:
        // Displays all screening records when records are available.
        ) : screenings.length > 0 ? (

          // map() creates a card for every screening record.
          screenings.map((screening) => {

            // Determines the appropriate status badge.
            // The result depends on consultation and booking status.
            const statusPill = screeningStatusPill(
              screening.is_consulted,
              screening.is_booked,
            )

            return (
              <View key={screening.ais_id} style={styles.card}>

                {/* PET NAME AND SCREENING STATUS */}
                <View style={styles.cardHeader}>

                  {/* Displays the pet's name. */}
                  <Text numberOfLines={1} style={styles.petName}>
                    {screening.pet_name}
                  </Text>

                  {/* Displays the status badge if one is available. */}
                  {statusPill ? (
                    <View
                      style={[
                        styles.statusPill,
                        { backgroundColor: statusPill.bg },
                      ]}
                    >
                      <Text
                        style={[
                          styles.statusPillText,
                          { color: statusPill.fg },
                        ]}
                      >
                        {statusPill.label}
                      </Text>
                    </View>
                  ) : null}
                </View>

                {/* Displays the predicted skin condition. */}
                <Text numberOfLines={1} style={styles.disease}>
                  {screening.disease}
                </Text>

                {/* Displays screening confidence and date information. */}
                <View style={styles.cardFooter}>
                  <Text style={styles.meta}>
                    {screening.ais_confidence}% confidence ·{' '}
                    {formatDate(screening.ais_created_at)}
                  </Text>

                  {/* Displays the source of the screening. */}
                  <Text style={styles.source}>
                    {screening.ais_source}
                  </Text>
                </View>

                {/* ==============================
                    SEE DETAILS BUTTON
                    Opens the full screening record.
                ============================== */}
                <Pressable
                  accessibilityHint="Opens the full screening log"
                  accessibilityLabel={`See details of the ${screening.disease} screening for ${screening.pet_name}`}
                  accessibilityRole="button"
                  hitSlop={6}

                  // Navigates to the screening details screen.
                  // Passes the screening ID as a route parameter.
                  onPress={() =>
                    router.push({
                      pathname: '/(owner)/screenings/[id]',
                      params: { id: screening.ais_id },
                    })
                  }
                  style={styles.detailsBtn}
                >
                  <Text style={styles.detailsBtnText}>See Details</Text>

                  {/* Right arrow indicates that the card can be opened. */}
                  <MaterialCommunityIcons
                    color={colors.primary}
                    name="chevron-right"
                    size={16}
                  />
                </Pressable>
              </View>
            )
          })

        // EMPTY STATE:
        // Displayed when the user has no screening records.
        ) : (
          <View style={styles.emptyState}>

            {/* Icon displayed when there are no screenings. */}
            <MaterialCommunityIcons
              color={colors.textMuted}
              name="face-man-profile"
              size={28}
            />

            <Text style={styles.statusText}>No screenings yet.</Text>

            {/* Button that takes the user to the screening process. */}
            <Pressable
              accessibilityRole="button"
              onPress={() => router.push({
                pathname: '/(owner)/pets/screening',
                params: petId ? { petId } : undefined,
              }, { withAnchor: true })}
              style={styles.emptyButton}
            >
              <Text style={styles.emptyButtonText}>
                Start a skin screening
              </Text>
            </Pressable>
          </View>
        )}
      </ScrollView>
    </View>
  )
}

/**
 * createStyles()
 *
 * Contains the visual styling of the Screening History screen.
 * The colors parameter comes from ThemeContext.
 * This allows the screen to support light and dark themes.
 */
const createStyles = (colors: AppColors) =>
  StyleSheet.create({

    // Main screen background.
    screen: {
      backgroundColor: colors.surface,
      flex: 1,
    },

    // Scrollable content spacing.
    content: {
      gap: 12,
      paddingBottom: 24,
      paddingHorizontal: 20,
      paddingTop: 30,
    },

    // Loading spinner container.
    statusState: {
      alignItems: 'center',
      justifyContent: 'center',
      minHeight: 160,
    },

    // Text used for error and empty messages.
    statusText: {
      color: colors.textSecondary,
      fontSize: 14,
      lineHeight: 20,
      textAlign: 'center',
    },

    // ==============================
    // SCREENING CARD STYLES
    // ==============================
    card: {
      backgroundColor: colors.surface,
      borderColor: colors.border,
      borderRadius: 14,
      borderWidth: 1,
      gap: 3,
      paddingHorizontal: 16,
      paddingVertical: 14,
    },

    // ==============================
    // HEADER STYLES
    // ==============================
    header: {
      height: 50,
      marginHorizontal: 10,
      marginBottom: 8,
      marginTop: -10,
    },

    // Back button dimensions and alignment.
    headerBack: {
      alignItems: 'center',
      height: 50,
      justifyContent: 'center',
      width: 50,
      marginTop: 20,
    },

    // Page title position and typography.
    headerTitle: {
      ...font.extrabold,
      color: colors.text,
      fontSize: 20,
      marginTop: -40,
      marginLeft: 50,
    },

    // Right-side header spacing.
    headerRight: {
      width: 20,
    },

    // ==============================
    // PET NAME AND STATUS BADGE
    // ==============================
    cardHeader: {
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

    // Rounded status badge background.
    statusPill: {
      borderRadius: 6,
      paddingHorizontal: 8,
      paddingVertical: 3,
    },

    // Status badge text.
    statusPillText: {
      ...font.bold,
      fontSize: 11,
    },

    // Predicted disease name.
    disease: {
      ...font.semibold,
      color: colors.text,
      fontSize: 14,
    },

    // ==============================
    // SCREENING METADATA
    // ==============================
    cardFooter: {
      alignItems: 'center',
      flexDirection: 'row',
      justifyContent: 'space-between',
    },

    // Confidence percentage and screening date.
    meta: {
      ...font.semibold,
      color: colors.textSecondary,
      fontSize: 13,
    },

    // Small label showing the screening source.
    source: {
      ...font.bold,
      backgroundColor: colors.surfaceAlt,
      borderRadius: 6,
      color: colors.textMuted,
      fontSize: 10,
      paddingHorizontal: 6,
      paddingVertical: 2,
    },

    // ==============================
    // SEE DETAILS BUTTON
    // ==============================
    detailsBtn: {
      alignItems: 'center',
      borderTopColor: colors.border,
      borderTopWidth: 1,
      flexDirection: 'row',
      gap: 2,
      justifyContent: 'flex-end',
      marginTop: 8,
      paddingTop: 10,
    },

    // Text color and font for the See Details button.
    detailsBtnText: {
      ...font.bold,
      color: colors.primary,
      fontSize: 13,
    },

    // ==============================
    // EMPTY STATE
    // ==============================
    emptyState: {
      alignItems: 'center',
      borderColor: colors.border,
      borderRadius: 14,
      borderStyle: 'dashed',
      borderWidth: 1,
      gap: 12,
      justifyContent: 'center',
      minHeight: 160,
      paddingHorizontal: 24,
    },

    // Start screening button background and shape.
    emptyButton: {
      backgroundColor: colors.primary,
      borderRadius: 10,
      justifyContent: 'center',
      minHeight: 40,
      paddingHorizontal: 18,
    },

    // Start screening button text.
    emptyButtonText: {
      ...font.bold,
      color: '#FFFFFF',
      fontSize: 14,
    },
  })

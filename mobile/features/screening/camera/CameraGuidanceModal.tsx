import { MaterialCommunityIcons } from '@expo/vector-icons'
import { CameraView, useCameraPermissions } from 'expo-camera'
import { File } from 'expo-file-system'
import { useCallback, useEffect, useMemo, useRef, useState, type ComponentProps } from 'react'
import {
  ActivityIndicator,
  AppState,
  Linking,
  Modal,
  Pressable,
  StyleSheet,
  Text,
  View,
} from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'

import { useTheme, type AppColors } from '../../../src/context/ThemeContext'
import { font } from '../../../src/theme/typography'
import { analyzeCameraFrame } from './frameAnalysis'
import {
  CAMERA_GUIDANCE_COPY,
  GuidanceStabilizer,
  classifyGuidance,
  type CameraGuidanceState,
  type GuidanceFrameMetrics,
} from './guidance'

const ANALYSIS_INTERVAL_MS = 700
const GUIDANCE_HOLD_MS = 1800
const GUIDANCE_CONFIRM_FRAMES = 2
const MAX_CONSECUTIVE_FAILURES = 3

type GuidanceIconName = ComponentProps<typeof MaterialCommunityIcons>['name']

interface CameraGuidanceModalProps {
  onCapture: (uri: string) => void
  onClose: () => void
  petName?: string
}

function choosePictureSize(sizes: string[]): string | undefined {
  const parsed = sizes
    .map((size) => {
      const [width, height] = size.split('x').map((value) => Number(value))
      if (!width || !height) return null
      return {
        size,
        pixels: width * height,
        minEdge: Math.min(width, height),
      }
    })
    .filter((entry): entry is { size: string; pixels: number; minEdge: number } => entry !== null)

  const suitable = parsed
    .filter((entry) => entry.minEdge >= 720)
    .sort((a, b) => a.pixels - b.pixels)

  return suitable[0]?.size
}

function toneColor(tone: 'guide' | 'success' | 'warning'): string {
  switch (tone) {
    case 'success':
      return '#4ADE80'
    case 'warning':
      return '#FBBF24'
    default:
      return '#F8FAFC'
  }
}

export default function CameraGuidanceModal({
  onCapture,
  onClose,
  petName,
}: CameraGuidanceModalProps) {
  const { colors } = useTheme()
  const styles = useMemo(() => createStyles(colors), [colors])
  const [permission, requestPermission, getPermission] = useCameraPermissions()
  const cameraRef = useRef<CameraView | null>(null)
  const [cameraReady, setCameraReady] = useState(false)
  const [cameraError, setCameraError] = useState<string | null>(null)
  const [pictureSize, setPictureSize] = useState<string | undefined>(undefined)
  const [guidance, setGuidance] = useState<CameraGuidanceState | null>(null)
  const [guidanceError, setGuidanceError] = useState(false)
  const [torchOn, setTorchOn] = useState(false)
  const [capturing, setCapturing] = useState(false)
  const [captureError, setCaptureError] = useState<string | null>(null)
  const [analysisEpoch, setAnalysisEpoch] = useState(0)

  const mountedRef = useRef(true)
  const autoRequestedRef = useRef(false)
  const capturingRef = useRef(false)
  const analysisTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const analysisInFlightRef = useRef<Promise<void> | null>(null)
  const stabilizerRef = useRef(
    new GuidanceStabilizer({
      holdMs: GUIDANCE_HOLD_MS,
      confirmFrames: GUIDANCE_CONFIRM_FRAMES,
    }),
  )
  const previousMetricsRef = useRef<GuidanceFrameMetrics | null>(null)
  const consecutiveFailuresRef = useRef(0)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      if (analysisTimerRef.current) {
        clearTimeout(analysisTimerRef.current)
      }
    }
  }, [])

  useEffect(() => {
    if (
      permission &&
      !permission.granted &&
      permission.canAskAgain &&
      !autoRequestedRef.current
    ) {
      autoRequestedRef.current = true
      void requestPermission()
    }
  }, [permission, requestPermission])

  useEffect(() => {
    const subscription = AppState.addEventListener('change', (state) => {
      if (state === 'active') void getPermission()
    })
    return () => subscription.remove()
  }, [getPermission])

  const handleCameraReady = useCallback(async () => {
    if (!mountedRef.current) return
    setCameraReady(true)
    setCameraError(null)

    try {
      const sizes = await cameraRef.current?.getAvailablePictureSizesAsync()
      if (mountedRef.current && sizes && sizes.length > 0) {
        const selected = choosePictureSize(sizes)
        if (selected) setPictureSize(selected)
      }
    } catch {
      // Guidance and capture still work with the camera's default size.
    }
  }, [])

  useEffect(() => {
    if (!permission?.granted || !cameraReady || cameraError) return

    let cancelled = false

    const analyzeOnce = async () => {
      if (cancelled || capturingRef.current || !cameraRef.current) return
      if (analysisInFlightRef.current) return

      const task = (async () => {
        const photo = await cameraRef.current?.takePictureAsync({
          quality: 0.35,
          base64: false,
          exif: false,
          shutterSound: false,
          skipProcessing: true,
        })

        if (!photo?.uri) return

        try {
          const analysis = await analyzeCameraFrame(photo.uri)
          if (cancelled || !mountedRef.current) return

          const raw = classifyGuidance(analysis.metrics, previousMetricsRef.current)
          const stable = stabilizerRef.current.update(raw)
          previousMetricsRef.current = analysis.metrics
          consecutiveFailuresRef.current = 0
          setGuidance(stable)
          setGuidanceError(false)

          if (__DEV__) {
            console.log(
              `[CameraGuidance] ${stable} coverage=${analysis.metrics.centerDetailCoverage.toFixed(3)} ` +
                `decode=${analysis.decodeMs}ms resize=${analysis.resizeMs}ms ` +
                `analyze=${analysis.analyzeMs}ms total=${analysis.totalMs}ms`,
            )
          }
        } finally {
          try {
            new File(photo.uri).delete()
          } catch {
            // Cache cleanup is best effort.
          }
        }
      })()

      analysisInFlightRef.current = task
      try {
        await task
      } catch {
        consecutiveFailuresRef.current += 1
        if (
          !cancelled &&
          mountedRef.current &&
          consecutiveFailuresRef.current >= MAX_CONSECUTIVE_FAILURES
        ) {
          setGuidanceError(true)
        }
      } finally {
        if (analysisInFlightRef.current === task) {
          analysisInFlightRef.current = null
        }
      }

      if (!cancelled && !capturingRef.current) {
        analysisTimerRef.current = setTimeout(() => {
          void analyzeOnce()
        }, ANALYSIS_INTERVAL_MS)
      }
    }

    void analyzeOnce()

    return () => {
      cancelled = true
      if (analysisTimerRef.current) {
        clearTimeout(analysisTimerRef.current)
        analysisTimerRef.current = null
      }
    }
  }, [analysisEpoch, cameraError, cameraReady, permission?.granted])

  const handleClose = useCallback(() => {
    if (capturingRef.current) return
    onClose()
  }, [onClose])

  const handleCapture = useCallback(async () => {
    if (capturingRef.current || !cameraReady || !cameraRef.current) return

    capturingRef.current = true
    setCapturing(true)
    setCaptureError(null)

    if (analysisTimerRef.current) {
      clearTimeout(analysisTimerRef.current)
      analysisTimerRef.current = null
    }

    try {
      if (analysisInFlightRef.current) {
        try {
          await analysisInFlightRef.current
        } catch {
          // The final capture should still be attempted.
        }
      }

      const photo = await cameraRef.current.takePictureAsync({
        quality: 1,
        exif: false,
        shutterSound: false,
      })

      if (!photo?.uri) {
        throw new Error('No image returned from the camera.')
      }

      onCapture(photo.uri)
    } catch {
      capturingRef.current = false
      if (mountedRef.current) {
        setCapturing(false)
        setCaptureError('The photo could not be captured. Please try again.')
        setAnalysisEpoch((current) => current + 1)
      }
    }
  }, [cameraReady, onCapture])

  if (permission === null) {
    return (
      <Modal
        animationType="fade"
        onRequestClose={onClose}
        statusBarTranslucent
        transparent={false}
        visible
      >
        <View style={[styles.overlay, styles.centeredOverlay]}>
          <ActivityIndicator color="#FFFFFF" size="large" />
          <Text style={styles.loadingText}>Preparing camera...</Text>
        </View>
      </Modal>
    )
  }

  if (!permission.granted) {
    return (
      <Modal
        animationType="fade"
        onRequestClose={onClose}
        statusBarTranslucent
        visible
      >
        <View style={[styles.overlay, styles.centeredOverlay]}>
          <View style={styles.permissionCard}>
            <View style={styles.permissionIcon}>
              <MaterialCommunityIcons color={colors.primary} name="camera-outline" size={28} />
            </View>
            <Text style={styles.permissionTitle}>Camera access needed</Text>
            <Text style={styles.permissionText}>
              XPawSure uses the camera to take a clear photo of the affected skin area. The photo
              still goes through the same suitability checks before screening.
            </Text>
            <Pressable
              accessibilityRole="button"
              onPress={() => {
                if (permission.canAskAgain) {
                  void requestPermission()
                } else {
                  void Linking.openSettings()
                }
              }}
              style={styles.permissionButton}
            >
              <Text style={styles.permissionButtonText}>
                {permission.canAskAgain ? 'Allow Camera' : 'Open Settings'}
              </Text>
            </Pressable>
            <Pressable
              accessibilityRole="button"
              onPress={onClose}
              style={styles.permissionClose}
            >
              <Text style={styles.permissionCloseText}>Not now</Text>
            </Pressable>
          </View>
        </View>
      </Modal>
    )
  }

  const copy = guidance ? CAMERA_GUIDANCE_COPY[guidance] : null
  const accent = copy ? toneColor(copy.tone) : '#F8FAFC'
  const captureUnavailable = capturing || !cameraReady || Boolean(cameraError)

  return (
    <Modal
      animationType="slide"
      onRequestClose={handleClose}
      statusBarTranslucent
      visible
    >
      <View style={styles.overlay}>
        <CameraView
          animateShutter={false}
          enableTorch={torchOn}
          facing="back"
          mode="picture"
          onCameraReady={() => {
            void handleCameraReady()
          }}
          onMountError={(event) => setCameraError(event.message)}
          pictureSize={pictureSize}
          ref={cameraRef}
          style={StyleSheet.absoluteFillObject}
        />

        <SafeAreaView edges={['top', 'bottom']} pointerEvents="box-none" style={styles.safeOverlay}>
          <View style={styles.topBar}>
            <Pressable
              accessibilityLabel="Close camera"
              accessibilityRole="button"
              hitSlop={8}
              onPress={handleClose}
              style={styles.roundButton}
            >
              <MaterialCommunityIcons color="#FFFFFF" name="close" size={24} />
            </Pressable>

            {petName ? (
              <View style={styles.petBadge}>
                <MaterialCommunityIcons color="#FFFFFF" name="paw" size={14} />
                <Text style={styles.petBadgeText} numberOfLines={1}>
                  {petName}
                </Text>
              </View>
            ) : (
              <View />
            )}

            <Pressable
              accessibilityLabel={torchOn ? 'Turn off flashlight' : 'Turn on flashlight'}
              accessibilityRole="button"
              hitSlop={8}
              onPress={() => setTorchOn((current) => !current)}
              style={[styles.roundButton, torchOn && styles.roundButtonActive]}
            >
              <MaterialCommunityIcons
                color={torchOn ? '#1A0E08' : '#FFFFFF'}
                name={torchOn ? 'flashlight' : 'flashlight-off'}
                size={22}
              />
            </Pressable>
          </View>

          <View pointerEvents="none" style={styles.centerArea}>
            <View style={styles.reticle}>
              <View style={[styles.corner, styles.cornerTopLeft]} />
              <View style={[styles.corner, styles.cornerTopRight]} />
              <View style={[styles.corner, styles.cornerBottomLeft]} />
              <View style={[styles.corner, styles.cornerBottomRight]} />
            </View>
          </View>

          <View style={styles.bottomArea}>
            {cameraError ? (
              <View style={styles.guidanceCard}>
                <View style={styles.guidanceIcon}>
                  <MaterialCommunityIcons color="#F87171" name="alert-circle-outline" size={20} />
                </View>
                <Text style={styles.guidanceText}>
                  The camera could not start. Close this screen and try again.
                </Text>
              </View>
            ) : guidanceError ? (
              <View style={styles.guidanceCard}>
                <View style={styles.guidanceIcon}>
                  <MaterialCommunityIcons color="#FBBF24" name="alert-circle-outline" size={20} />
                </View>
                <Text style={styles.guidanceText}>
                  Distance guidance is unavailable. You can still take the photo.
                </Text>
              </View>
            ) : copy ? (
              <View style={[styles.guidanceCard, { borderColor: accent }]}>
                <View style={styles.guidanceIcon}>
                  <MaterialCommunityIcons
                    color={accent}
                    name={copy.icon as GuidanceIconName}
                    size={20}
                  />
                </View>
                <Text accessibilityLiveRegion="polite" style={styles.guidanceText}>
                  {copy.message}
                </Text>
              </View>
            ) : (
              <View style={styles.guidanceCard}>
                <ActivityIndicator color="#FFFFFF" size="small" />
                <Text style={styles.guidanceText}>Checking distance...</Text>
              </View>
            )}

            {captureError ? (
              <Text accessibilityLiveRegion="polite" style={styles.captureError}>
                {captureError}
              </Text>
            ) : null}

            <Pressable
              accessibilityHint="Takes the photo and runs the existing photo validation"
              accessibilityLabel="Take photo"
              accessibilityRole="button"
              accessibilityState={{ disabled: captureUnavailable }}
              disabled={captureUnavailable}
              onPress={() => {
                void handleCapture()
              }}
              style={[styles.captureButton, captureUnavailable && styles.captureButtonDisabled]}
            >
              <View style={styles.captureButtonInner}>
                {capturing ? <ActivityIndicator color="#1A0E08" size="small" /> : null}
              </View>
            </Pressable>

            <Text style={styles.captureHint}>
              {capturing
                ? 'Saving photo...'
                : cameraReady
                  ? 'Hold steady and keep the affected area inside the frame'
                  : 'Starting camera...'}
            </Text>
            <Text style={styles.advisoryText}>
              Camera guidance is advisory. The photo is still validated before screening.
            </Text>
          </View>
        </SafeAreaView>
      </View>
    </Modal>
  )
}

const createStyles = (colors: AppColors) => StyleSheet.create({
  overlay: {
    backgroundColor: '#000000',
    flex: 1,
  },
  centeredOverlay: {
    alignItems: 'center',
    justifyContent: 'center',
  },
  safeOverlay: {
    flex: 1,
  },
  loadingText: {
    ...font.medium,
    color: '#FFFFFF',
    fontSize: 14,
    marginTop: 12,
  },
  topBar: {
    alignItems: 'center',
    flexDirection: 'row',
    justifyContent: 'space-between',
    paddingHorizontal: 16,
    paddingTop: 8,
  },
  roundButton: {
    alignItems: 'center',
    backgroundColor: 'rgba(0,0,0,0.45)',
    borderColor: 'rgba(255,255,255,0.25)',
    borderRadius: 22,
    borderWidth: 1,
    height: 44,
    justifyContent: 'center',
    width: 44,
  },
  roundButtonActive: {
    backgroundColor: '#FBBF24',
    borderColor: '#FBBF24',
  },
  petBadge: {
    alignItems: 'center',
    backgroundColor: 'rgba(0,0,0,0.45)',
    borderColor: 'rgba(255,255,255,0.25)',
    borderRadius: 16,
    borderWidth: 1,
    flexDirection: 'row',
    gap: 6,
    maxWidth: 180,
    paddingHorizontal: 12,
    paddingVertical: 7,
  },
  petBadgeText: {
    ...font.semibold,
    color: '#FFFFFF',
    fontSize: 12,
    maxWidth: 130,
  },
  centerArea: {
    alignItems: 'center',
    flex: 1,
    justifyContent: 'center',
  },
  reticle: {
    aspectRatio: 1,
    width: '72%',
  },
  corner: {
    borderColor: 'rgba(255,255,255,0.85)',
    height: 30,
    position: 'absolute',
    width: 30,
  },
  cornerTopLeft: {
    borderLeftWidth: 3,
    borderTopWidth: 3,
    left: 0,
    top: 0,
  },
  cornerTopRight: {
    borderRightWidth: 3,
    borderTopWidth: 3,
    right: 0,
    top: 0,
  },
  cornerBottomLeft: {
    borderBottomWidth: 3,
    borderLeftWidth: 3,
    bottom: 0,
    left: 0,
  },
  cornerBottomRight: {
    borderBottomWidth: 3,
    borderRightWidth: 3,
    bottom: 0,
    right: 0,
  },
  bottomArea: {
    alignItems: 'center',
    gap: 12,
    paddingBottom: 8,
    paddingHorizontal: 20,
  },
  guidanceCard: {
    alignItems: 'center',
    backgroundColor: 'rgba(0,0,0,0.72)',
    borderColor: 'rgba(255,255,255,0.2)',
    borderRadius: 16,
    borderWidth: 1,
    flexDirection: 'row',
    gap: 12,
    maxWidth: 480,
    minHeight: 56,
    paddingHorizontal: 16,
    paddingVertical: 12,
    width: '100%',
  },
  guidanceIcon: {
    alignItems: 'center',
    backgroundColor: 'rgba(255,255,255,0.1)',
    borderRadius: 20,
    height: 36,
    justifyContent: 'center',
    width: 36,
  },
  guidanceText: {
    ...font.semibold,
    color: '#FFFFFF',
    flex: 1,
    fontSize: 14,
    lineHeight: 20,
  },
  captureError: {
    ...font.medium,
    color: '#FCA5A5',
    fontSize: 12,
    textAlign: 'center',
  },
  captureButton: {
    alignItems: 'center',
    borderColor: 'rgba(255,255,255,0.9)',
    borderRadius: 42,
    borderWidth: 4,
    height: 84,
    justifyContent: 'center',
    width: 84,
  },
  captureButtonDisabled: {
    opacity: 0.55,
  },
  captureButtonInner: {
    alignItems: 'center',
    backgroundColor: '#FFFFFF',
    borderRadius: 33,
    height: 66,
    justifyContent: 'center',
    width: 66,
  },
  captureHint: {
    ...font.medium,
    color: '#FFFFFF',
    fontSize: 12,
    textAlign: 'center',
  },
  advisoryText: {
    ...font.regular,
    color: 'rgba(255,255,255,0.65)',
    fontSize: 10,
    textAlign: 'center',
  },
  permissionCard: {
    alignItems: 'center',
    backgroundColor: colors.surface,
    borderRadius: 24,
    gap: 12,
    marginHorizontal: 24,
    paddingHorizontal: 24,
    paddingVertical: 28,
  },
  permissionIcon: {
    alignItems: 'center',
    backgroundColor: colors.primaryLight,
    borderRadius: 28,
    height: 56,
    justifyContent: 'center',
    width: 56,
  },
  permissionTitle: {
    ...font.bold,
    color: colors.text,
    fontSize: 18,
    textAlign: 'center',
  },
  permissionText: {
    ...font.regular,
    color: colors.textMuted,
    fontSize: 13,
    lineHeight: 19,
    textAlign: 'center',
  },
  permissionButton: {
    backgroundColor: colors.primary,
    borderRadius: 14,
    marginTop: 4,
    paddingVertical: 13,
    width: '100%',
  },
  permissionButtonText: {
    ...font.bold,
    color: '#FFFFFF',
    fontSize: 14,
    textAlign: 'center',
  },
  permissionClose: {
    paddingVertical: 6,
  },
  permissionCloseText: {
    ...font.medium,
    color: colors.textMuted,
    fontSize: 13,
  },
})

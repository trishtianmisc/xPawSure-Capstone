/**
 * In-app capture modal with real-time distance/framing guidance.
 *
 * Presentational shell around `useCameraGuidance`: it renders the live
 * preview, the stabilized guidance banner, a subtle framing guide, and the
 * shutter. Capture is advisory only — warnings ask for confirmation but
 * never block, and every captured photo still goes through the existing
 * per-image validation pipeline.
 */

import { MaterialCommunityIcons } from '@expo/vector-icons'
import { CameraView } from 'expo-camera'
import { Alert, Linking, Modal, Pressable, StyleSheet, Text, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'

import { font } from '../../../src/theme/typography'
import { captureNeedsConfirmation, guidanceMessage } from '../cameraGuidance'
import { useCameraGuidance } from '../hooks/useCameraGuidance'

export interface CameraGuidanceModalProps {
  /** Opens/closes the modal. */
  visible: boolean
  /** Slot context shown at the top, e.g. "Photo 3 of 5". */
  targetLabel: string
  /** Closes the modal without capturing. */
  onClose: () => void
  /** Receives the full-quality captured photo URI. */
  onCapture: (uri: string) => void
}

type IconName = keyof typeof MaterialCommunityIcons.glyphMap

export function CameraGuidanceModal({
  visible,
  targetLabel,
  onClose,
  onCapture,
}: CameraGuidanceModalProps) {
  const insets = useSafeAreaInsets()
  const { cameraRef, permission, requestPermission, displayState, cameraReady, handleCameraReady, takePicture } =
    useCameraGuidance(visible)

  const message = guidanceMessage(displayState)

  const capture = async () => {
    try {
      const picture = await takePicture({ quality: 1, exif: false })
      if (picture?.uri) onCapture(picture.uri)
    } catch {
      Alert.alert('Photo not captured', 'The camera could not take the photo. Please try again.')
    }
  }

  const handleShutterPress = () => {
    if (!cameraReady) return

    if (captureNeedsConfirmation(displayState)) {
      Alert.alert(
        'Adjust your shot',
        `${message.text}\n\nYou can still capture this photo now.`,
        [
          { text: 'Cancel', style: 'cancel' },
          { text: 'Capture Anyway', onPress: () => void capture() },
        ],
      )
      return
    }

    void capture()
  }

  const permissionDenied = permission !== null && !permission.granted

  return (
    <Modal
      visible={visible}
      animationType="slide"
      statusBarTranslucent
      onRequestClose={onClose}
    >
      <View style={styles.root}>
        {/* Live back-camera preview fills the modal. Shutter animation is off so
            periodic guidance samples never flash the screen. */}
        <CameraView
          ref={cameraRef}
          style={styles.camera}
          facing="back"
          animateShutter={false}
          onCameraReady={handleCameraReady}
        />

        {/* Top bar: close control and slot context. */}
        <View style={[styles.topBar, { paddingTop: insets.top + 10 }]}>
          <Pressable onPress={onClose} hitSlop={12} style={styles.iconButton} accessibilityLabel="Close camera">
            <MaterialCommunityIcons color="#FFFFFF" name="close" size={26} />
          </Pressable>
          <View style={styles.targetPill}>
            <Text style={styles.targetText}>{targetLabel}</Text>
          </View>
          <View style={styles.iconButton} />
        </View>

        {/* Guidance banner — updates as the sampled frames change. */}
        <View
          style={[styles.banner, { borderColor: message.color }]}
          accessibilityLiveRegion="polite"
        >
          <View style={[styles.bannerIcon, { backgroundColor: message.color }]}>
            <MaterialCommunityIcons color="#FFFFFF" name={message.icon as IconName} size={15} />
          </View>
          <Text style={styles.bannerText} numberOfLines={2}>
            {message.text}
          </Text>
        </View>

        {/* Subtle framing guide: corner brackets plus a centre target. */}
        <View style={styles.guideArea} pointerEvents="none">
          <View style={styles.guideFrame}>
            <View style={[styles.corner, styles.cornerTopLeft]} />
            <View style={[styles.corner, styles.cornerTopRight]} />
            <View style={[styles.corner, styles.cornerBottomLeft]} />
            <View style={[styles.corner, styles.cornerBottomRight]} />
            <View style={styles.centerDot} />
          </View>
        </View>

        {/* Bottom controls: advisory hint and shutter. */}
        <View style={[styles.bottomBar, { paddingBottom: insets.bottom + 20 }]}>
          <Text style={styles.hint}>
            Approximate guidance only — every photo is still checked before screening.
          </Text>
          <Pressable
            onPress={handleShutterPress}
            disabled={!cameraReady}
            hitSlop={8}
            accessibilityLabel="Take photo"
            style={({ pressed }) => [
              styles.shutterOuter,
              !cameraReady && styles.shutterDisabled,
              pressed && styles.shutterPressed,
            ]}
          >
            <View style={styles.shutterInner} />
          </Pressable>
        </View>

        {/* Permission loading / denial overlays. */}
        {permission === null && (
          <View style={styles.permissionOverlay}>
            <MaterialCommunityIcons color="#FFFFFF" name="camera" size={40} />
          </View>
        )}
        {permissionDenied && (
          <View style={styles.permissionOverlay}>
            <MaterialCommunityIcons color="#FFFFFF" name="camera-off" size={44} />
            <Text style={styles.permissionTitle}>Camera access needed</Text>
            <Text style={styles.permissionBody}>
              XPawSure uses your camera so you can take a picture of your pet&apos;s skin for AI
              screening.
            </Text>
            {permission.canAskAgain ? (
              <Pressable onPress={() => void requestPermission()} style={styles.permissionButton}>
                <Text style={styles.permissionButtonText}>Allow Camera Access</Text>
              </Pressable>
            ) : (
              <Pressable
                onPress={() => void Linking.openSettings()}
                style={styles.permissionButton}
              >
                <Text style={styles.permissionButtonText}>Open Settings</Text>
              </Pressable>
            )}
            <Pressable onPress={onClose} hitSlop={8} style={styles.permissionCancel}>
              <Text style={styles.permissionCancelText}>Not now</Text>
            </Pressable>
          </View>
        )}
      </View>
    </Modal>
  )
}

const styles = StyleSheet.create({
  root: {
    flex: 1,
    backgroundColor: '#000000',
  },
  camera: {
    ...StyleSheet.absoluteFillObject,
  },
  topBar: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: 16,
  },
  iconButton: {
    width: 40,
    height: 40,
    borderRadius: 20,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: 'rgba(0,0,0,0.35)',
  },
  targetPill: {
    paddingHorizontal: 14,
    paddingVertical: 6,
    borderRadius: 999,
    backgroundColor: 'rgba(0,0,0,0.55)',
  },
  targetText: {
    ...font.semibold,
    color: '#FFFFFF',
    fontSize: 13,
  },
  banner: {
    position: 'absolute',
    top: '14%',
    left: 16,
    right: 16,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    minHeight: 48,
    paddingVertical: 10,
    paddingHorizontal: 12,
    borderRadius: 12,
    borderWidth: 1,
    backgroundColor: 'rgba(17,10,6,0.85)',
  },
  bannerIcon: {
    width: 26,
    height: 26,
    borderRadius: 13,
    alignItems: 'center',
    justifyContent: 'center',
  },
  bannerText: {
    ...font.medium,
    flex: 1,
    color: '#FFFFFF',
    fontSize: 14,
    lineHeight: 19,
  },
  guideArea: {
    ...StyleSheet.absoluteFillObject,
    alignItems: 'center',
    justifyContent: 'center',
  },
  guideFrame: {
    width: '74%',
    aspectRatio: 4 / 3,
  },
  corner: {
    position: 'absolute',
    width: 26,
    height: 26,
    borderColor: 'rgba(255,255,255,0.85)',
  },
  cornerTopLeft: {
    top: 0,
    left: 0,
    borderTopWidth: 3,
    borderLeftWidth: 3,
    borderTopLeftRadius: 6,
  },
  cornerTopRight: {
    top: 0,
    right: 0,
    borderTopWidth: 3,
    borderRightWidth: 3,
    borderTopRightRadius: 6,
  },
  cornerBottomLeft: {
    bottom: 0,
    left: 0,
    borderBottomWidth: 3,
    borderLeftWidth: 3,
    borderBottomLeftRadius: 6,
  },
  cornerBottomRight: {
    bottom: 0,
    right: 0,
    borderBottomWidth: 3,
    borderRightWidth: 3,
    borderBottomRightRadius: 6,
  },
  centerDot: {
    position: 'absolute',
    top: '50%',
    left: '50%',
    width: 6,
    height: 6,
    marginLeft: -3,
    marginTop: -3,
    borderRadius: 3,
    backgroundColor: 'rgba(255,255,255,0.6)',
  },
  bottomBar: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    alignItems: 'center',
    gap: 14,
    paddingHorizontal: 24,
  },
  hint: {
    ...font.regular,
    color: 'rgba(255,255,255,0.85)',
    fontSize: 12,
    textAlign: 'center',
  },
  shutterOuter: {
    width: 74,
    height: 74,
    borderRadius: 37,
    borderWidth: 4,
    borderColor: '#FFFFFF',
    alignItems: 'center',
    justifyContent: 'center',
  },
  shutterInner: {
    width: 58,
    height: 58,
    borderRadius: 29,
    backgroundColor: '#FFFFFF',
  },
  shutterDisabled: {
    opacity: 0.4,
  },
  shutterPressed: {
    opacity: 0.7,
  },
  permissionOverlay: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: 'rgba(0,0,0,0.92)',
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 40,
    gap: 12,
  },
  permissionTitle: {
    ...font.bold,
    color: '#FFFFFF',
    fontSize: 18,
    marginTop: 6,
  },
  permissionBody: {
    ...font.regular,
    color: 'rgba(255,255,255,0.8)',
    fontSize: 14,
    lineHeight: 21,
    textAlign: 'center',
  },
  permissionButton: {
    marginTop: 10,
    backgroundColor: '#8B4324',
    paddingHorizontal: 26,
    paddingVertical: 12,
    borderRadius: 10,
  },
  permissionButtonText: {
    ...font.semibold,
    color: '#FFFFFF',
    fontSize: 15,
  },
  permissionCancel: {
    marginTop: 4,
    paddingVertical: 8,
    paddingHorizontal: 16,
  },
  permissionCancelText: {
    ...font.medium,
    color: 'rgba(255,255,255,0.7)',
    fontSize: 14,
  },
})

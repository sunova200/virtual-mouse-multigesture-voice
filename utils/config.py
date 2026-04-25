"""
VirtualMouse Configuration
All tunable parameters and gesture mappings centralized here.
"""

from enum import IntEnum

# --- Camera Settings ---
CAMERA_INDEX = 0
CAMERA_WIDTH = 640
CAMERA_HEIGHT = 480
CAMERA_TARGET_FPS = 30
CAMERA_BUFFER_SIZE = 1
# (Removed unused PREVIEW_WINDOW_WIDTH/HEIGHT - use CAMERA_WIDTH/HEIGHT directly)
CAMERA_WARMUP_FRAMES = 12
DETECTION_SCALE = 0.82
LOW_POWER_DETECTION_SCALE = 0.68

# --- Capture Failure Limits ---
MAX_CAPTURE_FAILURES = 15          # consecutive bad frames before hard error

# --- MediaPipe Settings ---
MAX_NUM_HANDS = 2
MIN_DETECTION_CONFIDENCE = 0.55   # slightly raised for fewer false detections
MIN_PRESENCE_CONFIDENCE = 0.55
MIN_TRACKING_CONFIDENCE = 0.55
RECOVERY_DETECTION_CONFIDENCE = 0.35
RECOVERY_PRESENCE_CONFIDENCE = 0.35
RECOVERY_TRACKING_CONFIDENCE = 0.35
HAND_LOST_HOLD_FRAMES = 4

# --- Cursor Settings (tuned for smooth V-gesture tracking) ---
# These values are the result of multi-pass tuning to eliminate:
#   - Shakiness  (lower tip weight, better Kalman, smaller lookahead)
#   - Stickiness (higher slow_factor, wider lerp zone)
#   - Lag        (DSHOW camera backend first, buffer=1, optimal lerp curve)
CURSOR_DEADZONE_SQ = 50          # px^2 -- suppress micro-jitter at rest (was 25, 30)
CURSOR_LERP_ZONE_SQ = 1600       # px^2 -- smooth interpolation zone (was 900, 1400)
CURSOR_SLOW_FACTOR = 0.09        # lerp for small moves -- was 0.07, 0.13
CURSOR_FAST_FACTOR = 1.8         # multiplier for fast sweeps (was 2.0)
CURSOR_LANDMARK = 8              # index fingertip
CURSOR_FRAME_MARGIN = 0.03       # safe border margin for full-screen reach
CURSOR_LOOKAHEAD = 0.05          # predictive step -- low to avoid shake amplification (was 0.07)
CURSOR_TIP_WEIGHT = 0.46         # fingertip is noisy; was 0.62 -- pull toward palm
CURSOR_KNUCKLE_WEIGHT = 0.32     # stable anchor -- increased from 0.23
CURSOR_PALM_WEIGHT = 0.22        # stable anchor -- increased from 0.15
ADAPTIVE_GAIN_MIN = 0.72         # baseline gain for slow hand movement
ADAPTIVE_GAIN_MAX = 1.40         # max gain for fast sweeps -- lowered to prevent jumpiness
ADAPTIVE_GAIN_SMOOTHING = 0.12   # gain adapts slowly -- was 0.25 (caused lurches)

# --- Kalman Filter Settings ---
# Lower process noise = smoother output (trusts model more).
# Higher measurement noise = less trust in raw jittery input.
# These settings give excellent smoothness while keeping < 1 frame lag.
KALMAN_PROCESS_NOISE = 1.2e-3    # was 3e-3 -- much smoother tracking
KALMAN_MEASUREMENT_NOISE = 1.6e-1 # was 9e-2 -- filters considerably more jitter out

# --- Gesture Temporal Filter ---
GESTURE_STABILITY_FRAMES = 6    # gesture must be stable for N frames before firing (was 4)
ENABLE_KEYBOARD_SHORTCUTS = True
ENABLE_CLICK_GESTURES = True

# --- Presentation Mode ---
SWIPE_THRESHOLD = 0.15              # normalized palm-x delta to trigger slide change

# --- Canvas Mode Cooldowns ---
CANVAS_CLEAR_HOLD_THRESHOLD = 8     # fist frames to hold before clear
CANVAS_COLOR_COOLDOWN = 10
CANVAS_BRUSH_SIZE_COOLDOWN = 8
CANVAS_SAVE_COOLDOWN = 15

# --- Pinch Settings ---
PINCH_THRESHOLD = 0.32          # normalized finger distance threshold
PINCH_DIRECTION_THRESHOLD = 0.18 # min displacement before direction lock
PINCH_FRAME_HOLD = 2            # frames to hold before executing control

# --- Click Safety / Debounce ---
CLICK_ACTION_COOLDOWN_FRAMES = 18  # frames blocked after a click fires (was 12)
CLICK_ARM_HOLD_FRAMES = 6          # stable V_GEST frames before arming click (was 4)
DRAG_HOLD_FRAMES = 4               # was 3

# --- Volume / Brightness Step ---
VOLUME_STEP = 0.02
BRIGHTNESS_STEP = 2

# --- Air Canvas Settings ---
CANVAS_COLOR = (0, 255, 0)     # BGR: green drawing by default
CANVAS_THICKNESS = 3
CANVAS_ERASER_RADIUS = 30
CANVAS_ALPHA = 0.8
CANVAS_SMOOTHING = 0.4
CANVAS_MIN_DRAW_STEP = 5

# --- Voice Announcer & Assistant ---
VOICE_ENABLED = True
VOICE_RATE = 180                # words per minute

# Voice AI Wake Words
VOICE_WAKE_WORD_REQUIRED = False # If True, commands MUST start with a wake word below
VOICE_WAKE_WORDS = [
    "nova",
    "system",
    "computer",
    "jarvis",
    "mouse",
    "virtual mouse"
]

# --- HUD Settings ---
HUD_FONT_SCALE = 0.7
HUD_COLOR_PRIMARY = (0, 255, 255)    # cyan
HUD_COLOR_SECONDARY = (200, 200, 200) # gray
HUD_COLOR_ACTIVE = (0, 255, 0)       # green
HUD_COLOR_WARNING = (0, 0, 255)      # red


# --- Gesture Encoding (Binary) ---
class Gesture(IntEnum):
    """
    Binary Finger State Encoding.
    Each finger is 1 bit: [Thumb, Index, Middle, Ring, Pinky]
    Value = sum of bit positions that are UP.
    """
    FIST = 0            # 00000
    PINKY = 1           # 00001
    RING = 2            # 00010
    MID = 4             # 00100
    LAST3 = 7           # 00111
    INDEX = 8           # 01000
    FIRST2 = 12         # 01100
    LAST4 = 15          # 01111
    THUMB = 16          # 10000
    PALM = 31           # 11111

    # Special composite gestures (outside binary range)
    V_GEST = 33
    TWO_FINGER_CLOSED = 34
    PINCH_MAJOR = 35
    PINCH_MINOR = 36
    THUMB_PINKY = 37       # Show Desktop
    THUMB_INDEX_L = 38     # L-shape Close Tab
    THREE_UP = 39          # Ctrl+Tab
    FOUR_UP = 40           # Alt+Tab
    THREE_MID = 41         # Ctrl+C (index+mid+ring)
    THREE_LAST = 42        # Ctrl+V (mid+ring+pinky)
    THUMB_MIDDLE = 43      # Screenshot
    SWIPE_LEFT = 44        # Prev slide
    SWIPE_RIGHT = 45       # Next slide
    THUMB_RING = 46        # Thumb + Ring
    INDEX_PINKY = 47       # Rock sign
    THUMB_RING_PINKY = 48  # Thumb + Ring + Pinky
    OK_SIGN = 49           # Thumb-index pinch + last three up


# --- Hand Labels ---
class HandLabel(IntEnum):
    MINOR = 0
    MAJOR = 1


# --- Gesture to Action Mapping ---
GESTURE_ACTIONS = {
    Gesture.V_GEST: "Click Ready",
    Gesture.FIST: "Drag",
    Gesture.MID: "Left Click",
    Gesture.INDEX: "Cursor Move",
    Gesture.TWO_FINGER_CLOSED: "Double Click",
    Gesture.PINCH_MAJOR: "Volume / Brightness",
    Gesture.PINCH_MINOR: "Scroll",
    Gesture.PALM: "Neutral",
    Gesture.THUMB: "Thumb Only",
    Gesture.PINKY: "Pinky Only",
    Gesture.RING: "Ring Only",
    Gesture.THUMB_PINKY: "Show Desktop",
    Gesture.FOUR_UP: "Switch App",
    Gesture.THREE_UP: "Switch Tab",
    Gesture.THUMB_INDEX_L: "Close Tab",
    Gesture.THREE_MID: "Copy",
    Gesture.THREE_LAST: "Paste",
    Gesture.THUMB_MIDDLE: "Screenshot",
    Gesture.SWIPE_LEFT: "Prev Slide",
    Gesture.SWIPE_RIGHT: "Next Slide",
    Gesture.THUMB_RING: "Thumb + Ring",
    Gesture.INDEX_PINKY: "Rock Sign",
    Gesture.THUMB_RING_PINKY: "Thumb + Ring + Pinky",
    Gesture.OK_SIGN: "OK Sign",
}

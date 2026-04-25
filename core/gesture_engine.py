"""
Gesture Engine Module
Custom gesture classification algorithm using:
- Direct Y-coordinate comparison for finger state
- Pinch distance for special gestures
- Temporal stability filter for noise suppression
"""

import math
from utils.config import Gesture, HandLabel, GESTURE_STABILITY_FRAMES, PINCH_THRESHOLD


class GestureRecognizer:
    def __init__(self, hand_label):
        self.finger_state = 0
        self.current_gesture = Gesture.PALM
        self.stable_gesture = Gesture.PALM
        self.prev_gesture = Gesture.PALM
        self.stability_count = 0
        self.hand_label = hand_label
        self.hand_landmarks = None
        self.prev_x = None

    def update(self, landmarks):
        self.hand_landmarks = landmarks

    def _dist(self, a, b):
        lm = self.hand_landmarks.landmark
        return math.sqrt((lm[a].x - lm[b].x) ** 2 + (lm[a].y - lm[b].y) ** 2)

    def _dz(self, a, b):
        lm = self.hand_landmarks.landmark
        return abs(lm[a].z - lm[b].z)

    def _fingers_up(self):
        lm = self.hand_landmarks.landmark
        fingers = []

        handedness = getattr(self.hand_landmarks, "handedness", "Right")
        if handedness == "Right":
            fingers.append(lm[4].x < lm[3].x)
        else:
            fingers.append(lm[4].x > lm[3].x)

        tips = [8, 12, 16, 20]
        pips = [6, 10, 14, 18]
        for tip, pip in zip(tips, pips):
            fingers.append(lm[tip].y < lm[pip].y)

        return fingers

    def _hand_scale(self):
        lm = self.hand_landmarks.landmark
        wrist = lm[0]
        middle_mcp = lm[9]
        return max(
            math.sqrt((wrist.x - middle_mcp.x) ** 2 + (wrist.y - middle_mcp.y) ** 2),
            1e-3,
        )

    def _encode_state(self, fingers):
        result = 0
        for f in fingers:
            result = (result << 1) | (1 if f else 0)
        return result

    def _classify(self, fingers, state):
        """Classify the current finger state into a Gesture.

        Priority order matters:
        1. Pinch gestures (distance-based) — checked first because they
           override simple finger-up patterns.
        2. Specific multi-finger combos (thumb+pinky, thumb+ring, etc.)
           — before generic patterns to avoid false matches.
        3. Two-finger gestures with spread/closed detection.
        4. Generic single-finger and all-up/all-down patterns last.
        """
        t, idx, mid, rng, pnk = fingers

        pinch_ratio = self._dist(8, 4) / self._hand_scale()
        if pinch_ratio < PINCH_THRESHOLD and not mid and not rng and not pnk:
            if self.hand_label == HandLabel.MINOR:
                return Gesture.PINCH_MINOR
            return Gesture.PINCH_MAJOR

        if pinch_ratio < PINCH_THRESHOLD and mid and rng and pnk:
            return Gesture.OK_SIGN

        if t and not idx and not mid and not rng and pnk:
            return Gesture.THUMB_PINKY

        if t and not idx and not mid and rng and not pnk:
            return Gesture.THUMB_RING

        if t and not idx and not mid and rng and pnk:
            return Gesture.THUMB_RING_PINKY

        if t and not idx and mid and not rng and not pnk:
            return Gesture.THUMB_MIDDLE

        if t and idx and not mid and not rng and not pnk:
            return Gesture.THUMB_INDEX_L

        if not t and idx and mid and rng and pnk:
            return Gesture.FOUR_UP

        if not t and idx and mid and rng and not pnk:
            return Gesture.THREE_UP

        if t and idx and mid and rng and not pnk:
            return Gesture.THREE_MID

        if idx and mid and not rng and not pnk:
            spread = self._dist(8, 12)
            base_spread = self._dist(5, 9)
            ratio = spread / base_spread if base_spread > 0 else 0
            if ratio > 1.5:
                return Gesture.V_GEST
            if ratio < 1.0 and self._dz(8, 12) < 0.15:
                return Gesture.TWO_FINGER_CLOSED
            return Gesture.MID

        if not t and not idx and mid and rng and pnk:
            return Gesture.THREE_LAST

        if not t and idx and not mid and not rng and pnk:
            return Gesture.INDEX_PINKY

        if state == 0:
            return Gesture.FIST

        if idx and not mid and not rng and not pnk:
            return Gesture.INDEX

        if state == 0b11111:
            return Gesture.PALM

        try:
            return Gesture(state)
        except ValueError:
            return Gesture.PALM

    def get_gesture(self):
        if self.hand_landmarks is None:
            self.finger_state = 0
            self.stability_count = 0
            return Gesture.PALM

        # Ensure we have all 21 landmarks before classification
        if len(self.hand_landmarks.landmark) < 21:
            return self.stable_gesture

        try:
            fingers = self._fingers_up()
            self.finger_state = self._encode_state(fingers)
            raw_gesture = self._classify(fingers, self.finger_state)
        except Exception:
            return self.stable_gesture

        if raw_gesture == self.prev_gesture:
            self.stability_count += 1
        else:
            self.stability_count = 1

        self.prev_gesture = raw_gesture

        if self.stability_count >= GESTURE_STABILITY_FRAMES:
            self.stable_gesture = raw_gesture

        return self.stable_gesture

    def get_finger_state_binary(self):
        return format(self.finger_state, "05b")

    def get_palm_x(self):
        if self.hand_landmarks is None:
            return None
        return self.hand_landmarks.landmark[9].x

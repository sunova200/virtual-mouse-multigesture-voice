"""
Mouse Controller Module
Smooth cursor movement + debounced click/drag/pinch actions.
"""

import time

import pyautogui

from utils.config import (
    ADAPTIVE_GAIN_MAX,
    ADAPTIVE_GAIN_MIN,
    ADAPTIVE_GAIN_SMOOTHING,
    BRIGHTNESS_STEP,
    CLICK_ACTION_COOLDOWN_FRAMES,
    CLICK_ARM_HOLD_FRAMES,
    CURSOR_DEADZONE_SQ,
    CURSOR_FAST_FACTOR,
    CURSOR_FRAME_MARGIN,
    CURSOR_KNUCKLE_WEIGHT,
    CURSOR_LANDMARK,
    CURSOR_LERP_ZONE_SQ,
    CURSOR_LOOKAHEAD,
    CURSOR_PALM_WEIGHT,
    CURSOR_SLOW_FACTOR,
    CURSOR_TIP_WEIGHT,
    DRAG_HOLD_FRAMES,
    Gesture,
    KALMAN_MEASUREMENT_NOISE,
    KALMAN_PROCESS_NOISE,
    PINCH_DIRECTION_THRESHOLD,
    PINCH_FRAME_HOLD,
    VOLUME_STEP,
)

pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0

CLICK_TARGET_SETTLE_SECONDS = 0.025
DOUBLE_CLICK_INTERVAL_SECONDS = 0.12
# MID gesture must hold this many frames before firing a single click.
# Lower = more responsive clicks, but too low risks accidental clicks
# during the V_GEST → TWO_FINGER_CLOSED transition for double-click.
PRIMARY_CLICK_CONFIRM_FRAMES = 3


class KalmanFilter1D:
    def __init__(self, process_noise=1e-3, measurement_noise=1e-1):
        self.q = process_noise
        self.r = measurement_noise
        self.x = 0.0
        self.p = 1.0
        self.initialized = False

    def update(self, measurement):
        if not self.initialized:
            self.x = measurement
            self.initialized = True
            return self.x

        self.p += self.q
        gain = self.p / (self.p + self.r)
        self.x += gain * (measurement - self.x)
        self.p *= 1 - gain
        return self.x

    def reset(self):
        self.initialized = False
        self.x = 0.0
        self.p = 1.0


class MouseController:
    def __init__(self):
        self.screen_w, self.screen_h = pyautogui.size()
        self.kf_x = KalmanFilter1D(KALMAN_PROCESS_NOISE, KALMAN_MEASUREMENT_NOISE)
        self.kf_y = KalmanFilter1D(KALMAN_PROCESS_NOISE, KALMAN_MEASUREMENT_NOISE)

        self.prev_hand = None
        self.cursor_pos = tuple(map(float, pyautogui.position()))
        self.sensitivity_scale = 1.0
        self.deadzone_sq = CURSOR_DEADZONE_SQ
        self.slow_factor = CURSOR_SLOW_FACTOR
        self.fast_factor = CURSOR_FAST_FACTOR
        self.adaptive_gain = 1.0

        self.grab_active = False
        self.enable_click_gestures = False
        self.click_armed = False
        self.click_anchor = None
        self.pending_primary_click_frames = 0
        self.require_neutral = False
        self.action_cooldown = 0
        self.last_gesture = Gesture.PALM
        self.gesture_hold_frames = 0

        self.pinch_major_active = False
        self.pinch_minor_active = False
        self.pinch_start_x = None
        self.pinch_start_y = None
        self.pinch_prev_level = 0
        self.pinch_frame_count = 0

    def get_cursor_position(self, hand_landmarks):
        if hand_landmarks is None:
            return self.cursor_pos

        wrist = hand_landmarks.landmark[0]
        tip = hand_landmarks.landmark[CURSOR_LANDMARK]
        knuckle = hand_landmarks.landmark[5]
        palm = hand_landmarks.landmark[9]
        anchor_x = (knuckle.x * 0.45) + (palm.x * 0.35) + (wrist.x * 0.20)
        anchor_y = (knuckle.y * 0.45) + (palm.y * 0.35) + (wrist.y * 0.20)
        control_x = (
            (tip.x * CURSOR_TIP_WEIGHT)
            + (anchor_x * (CURSOR_KNUCKLE_WEIGHT + CURSOR_PALM_WEIGHT))
        )
        control_y = (
            (tip.y * CURSOR_TIP_WEIGHT)
            + (anchor_y * (CURSOR_KNUCKLE_WEIGHT + CURSOR_PALM_WEIGHT))
        )
        usable_width = max(1e-3, 1.0 - (2 * CURSOR_FRAME_MARGIN))
        usable_height = max(1e-3, 1.0 - (2 * CURSOR_FRAME_MARGIN))
        norm_x = min(max((control_x - CURSOR_FRAME_MARGIN) / usable_width, 0.0), 1.0)
        norm_y = min(max((control_y - CURSOR_FRAME_MARGIN) / usable_height, 0.0), 1.0)
        raw_x = norm_x * (self.screen_w - 1)
        raw_y = norm_y * (self.screen_h - 1)

        filtered_x = self.kf_x.update(raw_x)
        filtered_y = self.kf_y.update(raw_y)

        if self.prev_hand is None:
            self.prev_hand = (filtered_x, filtered_y)

        delta_x = filtered_x - self.prev_hand[0]
        delta_y = filtered_y - self.prev_hand[1]
        hand_speed_sq = (delta_x ** 2) + (delta_y ** 2)
        self.prev_hand = (filtered_x, filtered_y)
        predicted_x = filtered_x + (delta_x * CURSOR_LOOKAHEAD)
        predicted_y = filtered_y + (delta_y * CURSOR_LOOKAHEAD)

        target_dx = predicted_x - self.cursor_pos[0]
        target_dy = predicted_y - self.cursor_pos[1]
        target_dist_sq = target_dx ** 2 + target_dy ** 2
        target_dist = target_dist_sq ** 0.5

        if target_dist_sq <= self.deadzone_sq:
            ratio = 0.16 + min(0.06, target_dist / 240.0)
        elif target_dist_sq <= CURSOR_LERP_ZONE_SQ * 4:
            ratio = self.slow_factor + min(0.26, (target_dist / 650.0))
        else:
            ratio = 0.42 + (self.fast_factor * 0.09)

        speed_reference_sq = max(target_dist_sq, hand_speed_sq * 9.0)
        speed_norm = min(1.0, (speed_reference_sq ** 0.5) / 120.0)
        target_gain = ADAPTIVE_GAIN_MIN + (
            (ADAPTIVE_GAIN_MAX - ADAPTIVE_GAIN_MIN) * speed_norm
        )
        self.adaptive_gain += (target_gain - self.adaptive_gain) * ADAPTIVE_GAIN_SMOOTHING
        edge_boost = (
            1.12
            if norm_x < 0.05 or norm_x > 0.95 or norm_y < 0.05 or norm_y > 0.95
            else 1.0
        )
        ratio = min(
            1.0,
            ratio
            * edge_boost
            * self.sensitivity_scale
            * (0.82 + (self.adaptive_gain * 0.18)),
        )

        new_x = min(max(self.cursor_pos[0] + (target_dx * ratio), 0), self.screen_w - 1)
        new_y = min(max(self.cursor_pos[1] + (target_dy * ratio), 0), self.screen_h - 1)
        self.cursor_pos = (new_x, new_y)
        return self.cursor_pos

    def handle_gesture(self, gesture, hand_landmarks):
        x, y = None, None
        if gesture != Gesture.PALM:
            x, y = self.get_cursor_position(hand_landmarks)
        else:
            self._reset_click_state()
            self.require_neutral = False

        if self.action_cooldown > 0:
            self.action_cooldown -= 1

        previous_gesture = self.last_gesture
        if gesture == self.last_gesture:
            self.gesture_hold_frames += 1
        else:
            self.gesture_hold_frames = 1
            self.last_gesture = gesture

        if gesture != Gesture.FIST and self.grab_active:
            self.grab_active = False
            pyautogui.mouseUp(button="left")

        if gesture != Gesture.PINCH_MAJOR:
            self.pinch_major_active = False
        if gesture != Gesture.PINCH_MINOR:
            self.pinch_minor_active = False

        if gesture == Gesture.INDEX:
            self._move_cursor_to((x, y))
            if not self.click_armed:
                self.click_anchor = None
            self.pending_primary_click_frames = 0
            return None

        if gesture == Gesture.V_GEST:
            # Use stable palm centroid for V_GEST — fingertip is too jittery
            if hand_landmarks is not None:
                lm = hand_landmarks.landmark
                palm_x = (lm[0].x + lm[5].x + lm[9].x + lm[13].x) / 4.0
                palm_y = (lm[0].y + lm[5].y + lm[9].y + lm[13].y) / 4.0
                usable_w = max(1e-3, 1.0 - 2 * CURSOR_FRAME_MARGIN)
                usable_h = max(1e-3, 1.0 - 2 * CURSOR_FRAME_MARGIN)
                norm_x = min(max((palm_x - CURSOR_FRAME_MARGIN) / usable_w, 0.0), 1.0)
                norm_y = min(max((palm_y - CURSOR_FRAME_MARGIN) / usable_h, 0.0), 1.0)
                vx = norm_x * (self.screen_w - 1)
                vy = norm_y * (self.screen_h - 1)
                fvx = self.kf_x.update(vx)
                fvy = self.kf_y.update(vy)
                v_pos = (fvx, fvy)
            else:
                v_pos = self.cursor_pos

            # Always move freely — never snap back to anchor.
            # Click will fire at wherever cursor currently is.
            self._move_cursor_to(v_pos)
            self.pending_primary_click_frames = 0

            if (
                self.enable_click_gestures
                and not self.require_neutral
                and self.action_cooldown == 0
                and self.gesture_hold_frames >= CLICK_ARM_HOLD_FRAMES
                and not self.click_armed
            ):
                self.click_armed = True
                self.click_anchor = None   # no anchor — click where cursor is
                self.pending_primary_click_frames = 0
                return "Click Ready"
            return None

        if gesture == Gesture.FIST:
            if (
                not self.require_neutral
                and self.gesture_hold_frames >= DRAG_HOLD_FRAMES
                and not self.grab_active
            ):
                self.grab_active = True
                pyautogui.mouseDown(button="left")
                return "Drag Start"
            if self.grab_active:
                self._move_cursor_to((x, y))
            return None

        if (
            self.enable_click_gestures
            and gesture == Gesture.MID
            and self.click_armed
            and not self.require_neutral
            and self.action_cooldown == 0
        ):
            self.pending_primary_click_frames += 1
            if self.pending_primary_click_frames < PRIMARY_CLICK_CONFIRM_FRAMES:
                return None
            target = self._resolve_click_target((x, y))
            self._click_at_target(target, clicks=1)
            self._reset_click_state()
            self.require_neutral = True
            self.action_cooldown = CLICK_ACTION_COOLDOWN_FRAMES
            return "Left Click"

        # Double-click: TWO_FINGER_CLOSED with click armed
        # Also accept TWO_FINGER_CLOSED shortly after V_GEST even if MID
        # consumed the armed state — this makes double-click much more
        # reliable because users often close fingers quickly.
        if (
            self.enable_click_gestures
            and gesture == Gesture.TWO_FINGER_CLOSED
            and (self.click_armed or previous_gesture in (Gesture.V_GEST, Gesture.MID))
            and not self.require_neutral
            and self.action_cooldown == 0
        ):
            self.pending_primary_click_frames = 0
            target = self._resolve_click_target((x, y))
            self._click_at_target(target, clicks=2)
            self._reset_click_state()
            self.require_neutral = True
            self.action_cooldown = CLICK_ACTION_COOLDOWN_FRAMES
            return "Double Click"

        if self.click_armed:
            self.pending_primary_click_frames = 0

        if gesture == Gesture.PINCH_MINOR:
            if not self.pinch_minor_active:
                self._init_pinch(hand_landmarks)
                self.pinch_minor_active = True
            return self._pinch_control(
                hand_landmarks,
                self._scroll_horizontal,
                self._scroll_vertical,
            )

        if gesture == Gesture.PINCH_MAJOR:
            if not self.pinch_major_active:
                self._init_pinch(hand_landmarks)
                self.pinch_major_active = True
            return self._pinch_control(
                hand_landmarks,
                self._change_brightness,
                self._change_volume,
            )

        return None

    def reset_prev_hand(self):
        if self.grab_active:
            try:
                pyautogui.mouseUp(button="left")
            except Exception:
                pass
        self.prev_hand = None
        self.cursor_pos = tuple(map(float, pyautogui.position()))
        self.grab_active = False
        self._reset_click_state()
        self.require_neutral = False
        self.action_cooldown = 0
        self.last_gesture = Gesture.PALM
        self.gesture_hold_frames = 0
        self.adaptive_gain = 1.0
        self.pinch_major_active = False
        self.pinch_minor_active = False
        self.pinch_prev_level = 0
        self.pinch_frame_count = 0
        self.kf_x.reset()
        self.kf_y.reset()

    def set_sensitivity(self, slider_value):
        value = max(1.0, min(10.0, float(slider_value)))
        normalized = (value - 1.0) / 9.0
        self.sensitivity_scale = 0.88 + (normalized * 0.82)
        self.deadzone_sq = 36.0 - (normalized * 24.0)
        self.slow_factor = 0.20 + (normalized * 0.14)
        self.fast_factor = 1.9 + (normalized * 1.0)

    def set_click_gestures_enabled(self, enabled):
        self.enable_click_gestures = bool(enabled)
        if not self.enable_click_gestures:
            self._reset_click_state()
            self.require_neutral = False

    def _normalize_point(self, point):
        x, y = point
        return int(round(x)), int(round(y))

    def _move_cursor_to(self, point):
        target = self._normalize_point(point)
        pyautogui.moveTo(target[0], target[1], duration=0)
        self.cursor_pos = (float(target[0]), float(target[1]))

    def _resolve_click_target(self, point):
        if self.click_anchor is not None:
            return self.click_anchor
        return self._normalize_point(point)

    def _reset_click_state(self):
        self.click_armed = False
        self.click_anchor = None
        self.pending_primary_click_frames = 0

    def _click_at_target(self, target, clicks=1):
        target = self._normalize_point(target)
        time.sleep(CLICK_TARGET_SETTLE_SECONDS)
        pyautogui.click(
            x=target[0],
            y=target[1],
            clicks=clicks,
            interval=DOUBLE_CLICK_INTERVAL_SECONDS if clicks > 1 else 0.0,
            button="left",
        )
        self.cursor_pos = (float(target[0]), float(target[1]))

    def _init_pinch(self, hand_landmarks):
        self.pinch_start_x = hand_landmarks.landmark[8].x
        self.pinch_start_y = hand_landmarks.landmark[8].y
        self.pinch_prev_level = 0
        self.pinch_frame_count = 0

    def _pinch_control(self, hand_landmarks, horizontal_fn, vertical_fn):
        delta_x = (hand_landmarks.landmark[8].x - self.pinch_start_x) * 10
        delta_y = (self.pinch_start_y - hand_landmarks.landmark[8].y) * 10

        if abs(delta_y) > abs(delta_x) and abs(delta_y) > PINCH_DIRECTION_THRESHOLD:
            current_level = int(delta_y / PINCH_DIRECTION_THRESHOLD)
            if current_level == self.pinch_prev_level:
                self.pinch_frame_count += 1
            else:
                self.pinch_prev_level = current_level
                self.pinch_frame_count = 0
            if self.pinch_frame_count >= PINCH_FRAME_HOLD and current_level != 0:
                self.pinch_frame_count = 0
                return vertical_fn(1 if current_level > 0 else -1)
        elif abs(delta_x) > PINCH_DIRECTION_THRESHOLD:
            current_level = int(delta_x / PINCH_DIRECTION_THRESHOLD)
            if current_level == self.pinch_prev_level:
                self.pinch_frame_count += 1
            else:
                self.pinch_prev_level = current_level
                self.pinch_frame_count = 0
            if self.pinch_frame_count >= PINCH_FRAME_HOLD and current_level != 0:
                self.pinch_frame_count = 0
                return horizontal_fn(1 if current_level > 0 else -1)
        else:
            self.pinch_prev_level = 0
            self.pinch_frame_count = 0

        return None

    def _scroll_vertical(self, direction):
        pyautogui.scroll(140 if direction > 0 else -140)
        return "Scroll Up" if direction > 0 else "Scroll Down"

    def _scroll_horizontal(self, direction):
        # hscroll() sends WM_MOUSEHWHEEL which works across all Windows apps
        pyautogui.hscroll(120 if direction > 0 else -120)
        return "Scroll Right" if direction > 0 else "Scroll Left"

    def _change_volume(self, direction):
        try:
            from ctypes import POINTER, cast

            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = cast(interface, POINTER(IAudioEndpointVolume))
            current = volume.GetMasterVolumeLevelScalar()
            current = max(0.0, min(1.0, current + (VOLUME_STEP * direction)))
            volume.SetMasterVolumeLevelScalar(current, None)
        except Exception:
            try:
                pyautogui.press("volumeup" if direction > 0 else "volumedown")
            except Exception:
                return None
        return "Volume Up" if direction > 0 else "Volume Down"

    def _change_brightness(self, direction):
        try:
            import screen_brightness_control as sbc

            current = sbc.get_brightness(display=0)
            if isinstance(current, list):
                current = current[0]
            new_value = max(0, min(100, int(current + (BRIGHTNESS_STEP * direction))))
            sbc.set_brightness(new_value, display=0)
        except Exception:
            return None
        return "Brightness Up" if direction > 0 else "Brightness Down"

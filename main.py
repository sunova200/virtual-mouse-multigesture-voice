"""
VirtualMouse - Main Entry Point
Hand Gesture Virtual Mouse Controller
"""

import cv2
import os
import sys
import time
import threading
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.air_canvas import AirCanvas
from core.gesture_engine import GestureRecognizer
from core.hand_detector import HandDetector
from core.keyboard_actions import KeyboardController
from core.mouse_controller import MouseController
from core.voice_control import (
    AUTO_INPUT_DEVICE,
    OfflineVoiceController,
    VoiceCommandProcessor,
    list_input_devices,
)
from ui.dashboard import Dashboard
from ui.hud import HUDOverlay
from ui.voice import VoiceAnnouncer
from utils.action_config import CANVAS_COLORS, load_settings, save_settings
from utils.config import (
    CAMERA_BUFFER_SIZE,
    CAMERA_HEIGHT,
    CAMERA_INDEX,
    CAMERA_TARGET_FPS,
    CAMERA_WARMUP_FRAMES,
    CAMERA_WIDTH,
    GESTURE_ACTIONS,
    HAND_LOST_HOLD_FRAMES,
    MAX_CAPTURE_FAILURES,
    ENABLE_KEYBOARD_SHORTCUTS,
    ENABLE_CLICK_GESTURES,
    SWIPE_THRESHOLD,
    CANVAS_CLEAR_HOLD_THRESHOLD,
    CANVAS_COLOR_COOLDOWN,
    CANVAS_BRUSH_SIZE_COOLDOWN,
    CANVAS_SAVE_COOLDOWN,
    Gesture,
    HandLabel,
)
from utils.logger import SessionLogger


class VirtualMouseApp:
    def __init__(self):
        self.hand_major = GestureRecognizer(HandLabel.MAJOR)
        self.hand_minor = GestureRecognizer(HandLabel.MINOR)
        self.mouse = MouseController()
        self.keyboard = KeyboardController()
        self.hud = HUDOverlay()
        self.voice = None
        self.user_settings = load_settings()
        self.action_bindings = self.user_settings["action_bindings"].copy()
        self.canvas_settings = self.user_settings["canvas"].copy()
        self.custom_apps = self.user_settings.get("custom_apps", {}).copy()
        self.voice_settings = self.user_settings.get(
            "voice",
            {
                "announcer_enabled": True,
                "control_enabled": False,
                "input_device": AUTO_INPUT_DEVICE,
            },
        ).copy()
        self.voice_settings.setdefault("input_device", AUTO_INPUT_DEVICE)
        self.keyboard.set_action_bindings(self.action_bindings)
        self.keyboard.set_custom_apps(self.custom_apps)

        self.detector = None
        self.logger = None
        self.cap = None
        self.canvas = None

        # Dashboard reference — set from main() after construction.
        # Initialized here to avoid AttributeError from camera thread.
        self.dashboard = None

        self.mode = "Normal"
        self.enable_keyboard_shortcuts = ENABLE_KEYBOARD_SHORTCUTS
        self.enable_click_gestures = ENABLE_CLICK_GESTURES
        self.camera_topmost = False
        self._camera_topmost_applied = None
        self.is_running = False
        self._stopping = False
        self._state_lock = threading.Lock()
        self.camera_thread = None
        self.camera_backend_name = ""

        self.last_gesture_name = "Neutral"
        self.last_dashboard_update_ms = 0
        self.last_analytics_update_ms = 0
        self.performance_fps = 30.0
        self.frame_count = 0
        self.low_power_strikes = 0
        self.capture_failures = 0

        self.last_major_lm = None
        self.last_minor_lm = None
        self.no_hand_frames = 0
        self.canvas_clear_hold = 0
        self.canvas_action_cooldown = 0
        self.last_announced_event = ""
        self.voice_control = None
        self.voice_command_processor = VoiceCommandProcessor(
            keyboard=self.keyboard,
            custom_apps=self.custom_apps,
            on_start_camera=self.start_camera_loop,
            on_stop_camera=self.stop,
            on_mode_change=self.set_mode,
        )

    def _init_runtime(self):
        self.detector = HandDetector()
        self.logger = SessionLogger()
        if self.voice:
            try:
                self.voice.shutdown()
            except Exception:
                pass
        self.voice = VoiceAnnouncer()
        self.hand_major = GestureRecognizer(HandLabel.MAJOR)
        self.hand_minor = GestureRecognizer(HandLabel.MINOR)
        self.keyboard.set_action_bindings(self.action_bindings)
        self.keyboard.set_custom_apps(self.custom_apps)
        self.voice_command_processor.set_custom_apps(self.custom_apps)
        self.mouse.reset_prev_hand()
        self.mouse.set_click_gestures_enabled(self.enable_click_gestures)
        self.last_gesture_name = "Neutral"
        self.last_major_lm = None
        self.last_minor_lm = None
        self.no_hand_frames = 0
        self.canvas_clear_hold = 0
        self.canvas_action_cooldown = 0
        self.last_announced_event = ""
        self.performance_fps = 30.0
        self.frame_count = 0
        self.low_power_strikes = 0
        self.capture_failures = 0

    def start_camera_loop(self):
        with self._state_lock:
            if self.camera_thread and self.camera_thread.is_alive():
                return
            self._notify_dashboard_state("STARTING", "Loading hand tracker...")
            self.is_running = True
            self._stopping = False
            self.camera_thread = threading.Thread(target=self._camera_loop, daemon=True)
            self.camera_thread.start()

    def _camera_loop(self):
        try:
            self._init_runtime()
            self._notify_dashboard_state("STARTING", "Opening camera backend...")
            self.cap = self._open_camera_capture()
            if not self.cap:
                self.is_running = False
                self._notify_dashboard_state(
                    "ERROR",
                    "Camera not available. Check permission or close other apps using it.",
                )
                return

            self._notify_dashboard_state("STARTING", "Stabilizing camera...")
            self._prime_camera(self.cap)

            cv2.namedWindow("VirtualMouse", cv2.WINDOW_NORMAL)
            cv2.resizeWindow("VirtualMouse", CAMERA_WIDTH, CAMERA_HEIGHT)
            self._notify_dashboard_state(
                "RUNNING",
                f"Camera ready ({self.camera_backend_name})",
            )

            fw = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            fh = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            self.canvas = AirCanvas(fw, fh)
            self._apply_canvas_settings()

            while self.is_running and self.cap.isOpened():
                frame_start = time.monotonic()
                success, frame = self.cap.read()
                if not success or frame is None:
                    self.capture_failures += 1
                    if self.capture_failures >= MAX_CAPTURE_FAILURES:
                        raise RuntimeError("Camera stopped returning frames.")
                    time.sleep(0.01)
                    continue
                self.capture_failures = 0

                results, display_frame = self.detector.process_frame(frame)
                major_lm, minor_lm = self.detector.classify_hands(results)

                if major_lm is None and minor_lm is None:
                    self.no_hand_frames += 1
                    if self.no_hand_frames <= HAND_LOST_HOLD_FRAMES:
                        major_lm = self.last_major_lm
                        minor_lm = self.last_minor_lm
                else:
                    self.no_hand_frames = 0
                    self.last_major_lm = major_lm
                    self.last_minor_lm = minor_lm

                self.hand_major.update(major_lm)
                self.hand_minor.update(minor_lm)

                gesture = Gesture.PALM
                active_hand_lm = None
                active_recognizer = self.hand_major

                if minor_lm is not None:
                    minor_gesture = self.hand_minor.get_gesture()
                    if minor_gesture == Gesture.PINCH_MINOR:
                        gesture = minor_gesture
                        active_hand_lm = minor_lm
                        active_recognizer = self.hand_minor

                if gesture == Gesture.PALM and major_lm is not None:
                    gesture = self.hand_major.get_gesture()
                    active_hand_lm = major_lm
                    active_recognizer = self.hand_major

                gesture_name = GESTURE_ACTIONS.get(gesture, "Neutral")
                action_text = ""
                if self.canvas_action_cooldown > 0:
                    self.canvas_action_cooldown -= 1

                try:
                    if self.dashboard:
                        self.mouse.set_sensitivity(self.dashboard.get_sensitivity())
                except Exception:
                    pass

                if self.mode == "Air Canvas":
                    if gesture == Gesture.INDEX:
                        self.canvas_clear_hold = 0
                        self.canvas.update(active_hand_lm, True)
                        gesture_name = "Drawing"
                        action_text = "Brush"
                    elif gesture == Gesture.PINCH_MINOR:
                        self.canvas_clear_hold = 0
                        self.canvas.update(active_hand_lm, False, erase_mode=True)
                        gesture_name = "Erasing"
                        action_text = "Eraser"
                    elif gesture == Gesture.FIST:
                        self.canvas_clear_hold += 1
                        if self.canvas_clear_hold >= CANVAS_CLEAR_HOLD_THRESHOLD:
                            self.canvas.clear()
                            self.canvas_clear_hold = 0
                            gesture_name = "Canvas Cleared"
                            action_text = "Canvas Cleared"
                        else:
                            gesture_name = "Hold Fist to Clear"
                    else:
                        tool_action = self._handle_canvas_tool_gesture(gesture)
                        if tool_action:
                            gesture_name = "Canvas Tool"
                            action_text = tool_action
                        self.canvas_clear_hold = 0
                        self.canvas.update(None, False)
                    display_frame = self.canvas.overlay(display_frame)

                elif self.mode == "Presentation":
                    if active_hand_lm and gesture == Gesture.PALM:
                        curr_x = self.hand_major.get_palm_x()
                        prev_x = self.hand_major.prev_x
                        if prev_x is not None and curr_x is not None:
                            delta = curr_x - prev_x
                            if delta > SWIPE_THRESHOLD:
                                self.keyboard.handle_shortcut(Gesture.SWIPE_RIGHT)
                                gesture_name = "Next Slide"
                                action_text = "Next Slide ->"
                            elif delta < -SWIPE_THRESHOLD:
                                self.keyboard.handle_shortcut(Gesture.SWIPE_LEFT)
                                gesture_name = "Prev Slide"
                                action_text = "<- Prev Slide"
                        self.hand_major.prev_x = curr_x
                else:
                    keyboard_gestures = [
                        Gesture.THUMB,
                        Gesture.THUMB_PINKY,
                        Gesture.THUMB_RING,
                        Gesture.THUMB_RING_PINKY,
                        Gesture.OK_SIGN,
                        Gesture.FOUR_UP,
                        Gesture.THREE_UP,
                        Gesture.THUMB_INDEX_L,
                        Gesture.THREE_MID,
                        Gesture.THREE_LAST,
                        Gesture.THUMB_MIDDLE,
                        Gesture.INDEX_PINKY,
                        Gesture.PINKY,
                        Gesture.RING,
                    ]

                    if self.enable_keyboard_shortcuts and gesture in keyboard_gestures:
                        result = self.keyboard.handle_shortcut(gesture)
                        if result:
                            gesture_name = result
                            action_text = result
                    else:
                        result = self.mouse.handle_gesture(gesture, active_hand_lm)
                        if result:
                            gesture_name = result
                            action_text = result

                if self.no_hand_frames > HAND_LOST_HOLD_FRAMES:
                    self.mouse.reset_prev_hand()
                    self.hand_major.prev_x = None
                    self.last_major_lm = None
                    self.last_minor_lm = None

                self.keyboard.tick_cooldowns()

                self.hud.set_gesture(
                    gesture_name,
                    stability=active_recognizer.stability_count,
                    binary=active_recognizer.get_finger_state_binary(),
                )
                self.hud.set_mode(self.mode)
                if action_text:
                    self.hud.flash_action(action_text)

                voice_enabled = True
                try:
                    if self.dashboard:
                        voice_enabled = bool(self.dashboard.get_voice_enabled())
                except Exception:
                    pass

                event_to_announce = action_text or (
                    gesture_name
                    if gesture_name not in {"Neutral", "Cursor Move", "Click Ready"}
                    and gesture_name != self.last_gesture_name
                    else ""
                )
                if voice_enabled and event_to_announce and event_to_announce != self.last_announced_event:
                    self.voice.speak(event_to_announce)
                    self.last_announced_event = event_to_announce
                elif not event_to_announce:
                    self.last_announced_event = ""

                if event_to_announce:
                    self.logger.log(gesture_name, event_to_announce, self.mode)
                self.last_gesture_name = gesture_name

                try:
                    if self.dashboard:
                        if not self.dashboard.is_minimized():
                            now_ms = int(time.monotonic() * 1000)
                            if now_ms - self.last_dashboard_update_ms >= 75:
                                self.last_dashboard_update_ms = now_ms
                                self.dashboard.root.after(
                                    0,
                                    lambda n=gesture_name, a=action_text: self.dashboard.update_gesture(n, a),
                                )
                            if now_ms - self.last_analytics_update_ms >= 750:
                                self.last_analytics_update_ms = now_ms
                                counts = self.logger.get_counts()
                                self.dashboard.root.after(
                                    0,
                                    lambda c=counts: self.dashboard.update_analytics(c),
                                )
                except Exception:
                    pass

                should_draw_landmarks = True
                if self.detector.low_power_mode and (self.frame_count % 2 == 1):
                    should_draw_landmarks = False
                elif self.performance_fps < 22 and (self.frame_count % 2 == 1):
                    should_draw_landmarks = False

                if should_draw_landmarks:
                    self.detector.draw_landmarks(display_frame, results)
                display_frame = self.hud.render(display_frame)

                if self._camera_topmost_applied != self.camera_topmost:
                    try:
                        cv2.setWindowProperty(
                            "VirtualMouse",
                            cv2.WND_PROP_TOPMOST,
                            1 if self.camera_topmost else 0,
                        )
                        self._camera_topmost_applied = self.camera_topmost
                    except Exception:
                        pass

                cv2.imshow("VirtualMouse", display_frame)

                key = cv2.waitKey(1) & 0xFF
                if key == 13 or key == ord("q"):
                    self.is_running = False
                    break

                loop_fps = 1.0 / max(1e-3, time.monotonic() - frame_start)
                self.performance_fps = (self.performance_fps * 0.9) + (loop_fps * 0.1)
                self.frame_count += 1
                if self.detector:
                    if self.performance_fps < 18:
                        self.low_power_strikes += 1
                    else:
                        self.low_power_strikes = max(0, self.low_power_strikes - 1)

                    if self.low_power_strikes >= 12:
                        self.detector.set_low_power_mode(True)
                    elif self.performance_fps > 24:
                        self.detector.set_low_power_mode(False)
        except Exception as exc:
            print("Camera loop error:")
            print(traceback.format_exc())
            self._notify_dashboard_state("ERROR", f"Startup/runtime error: {exc}")
        finally:
            self._cleanup_runtime()

    def _cleanup_runtime(self):
        if self.cap:
            self.cap.release()
            self.cap = None
        cv2.destroyAllWindows()

        if self.detector:
            try:
                self.detector.release()
            except Exception:
                pass
            self.detector = None

        if self.voice:
            try:
                self.voice.shutdown()
            except Exception:
                pass
            self.voice = None

        if self.logger:
            try:
                self.logger.close()
            except Exception:
                pass
            self.logger = None


        with self._state_lock:
            self.camera_thread = None
            self.is_running = False
            self._stopping = False

    def _open_camera_capture(self):
        # Try DSHOW first (lowest latency on Windows), then MSMF, then Auto
        backend_candidates = []
        if hasattr(cv2, "CAP_DSHOW"):
            backend_candidates.append(("DSHOW", cv2.CAP_DSHOW))
        if hasattr(cv2, "CAP_MSMF"):
            backend_candidates.append(("MSMF", cv2.CAP_MSMF))
        backend_candidates.append(("Auto", None))

        for backend_name, backend in backend_candidates:
            try:
                cap = (
                    cv2.VideoCapture(CAMERA_INDEX)
                    if backend is None
                    else cv2.VideoCapture(CAMERA_INDEX, backend)
                )
                if not cap or not cap.isOpened():
                    if cap:
                        cap.release()
                    continue

                try:
                    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                except Exception:
                    pass
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_WIDTH)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)
                cap.set(cv2.CAP_PROP_FPS, CAMERA_TARGET_FPS)
                try:
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, CAMERA_BUFFER_SIZE)
                except Exception:
                    pass

                for _ in range(10):
                    ok, frame = cap.read()
                    if ok and frame is not None:
                        self.camera_backend_name = backend_name
                        return cap
                    time.sleep(0.05)

                cap.release()
            except Exception:
                continue

        return None

    def _prime_camera(self, cap):
        for _ in range(CAMERA_WARMUP_FRAMES):
            ok, _frame = cap.read()
            if not ok:
                break
            time.sleep(0.01)

    def _notify_dashboard_state(self, state, detail=""):
        try:
            if self.dashboard:
                self.dashboard.root.after(
                    0,
                    lambda s=state, d=detail: self.dashboard.set_runtime_state(s, d),
                )
        except Exception:
            pass

    def stop(self):
        with self._state_lock:
            if self._stopping:
                return
            self._stopping = True
            self.is_running = False
            thread = self.camera_thread

        if thread and thread.is_alive() and threading.current_thread() is not thread:
            thread.join(timeout=3.0)

    def set_mode(self, mode):
        self.mode = mode

    def set_camera_topmost(self, enabled):
        self.camera_topmost = bool(enabled)

    def set_advanced_controls(self, enabled):
        enabled = bool(enabled)
        self.enable_keyboard_shortcuts = enabled
        self.enable_click_gestures = enabled
        self.mouse.set_click_gestures_enabled(enabled)

    def set_voice_announcer_enabled(self, enabled):
        self.voice_settings["announcer_enabled"] = bool(enabled)
        self.user_settings["voice"] = self.voice_settings.copy()
        self._save_user_settings()

    def _get_or_create_voice_control(self):
        preferred_input = self.voice_settings.get("input_device", AUTO_INPUT_DEVICE)
        if self.voice_control is None:
            self.voice_control = OfflineVoiceController(
                processor=self.voice_command_processor,
                on_transcript=self._handle_voice_transcript,
                on_action=self._handle_voice_action,
                on_status=self._update_voice_status,
                preferred_input_device=preferred_input,
            )
        else:
            self.voice_control.set_preferred_input_device(preferred_input)
        return self.voice_control

    def set_voice_control_enabled(self, enabled):
        enabled = bool(enabled)
        self.voice_settings["control_enabled"] = enabled
        self.user_settings["voice"] = self.voice_settings.copy()
        self._save_user_settings()

        if enabled:
            voice_control = self._get_or_create_voice_control()
            started = voice_control.start()
            if started:
                self._update_voice_status("Voice control starting...")
            else:
                self._update_voice_status("Voice control unavailable. Install offline voice dependencies.")
        elif self.voice_control:
            self.voice_control.stop()
            self._update_voice_status("Voice control stopped")

    def get_voice_input_options(self):
        try:
            return list_input_devices()
        except Exception:
            return [{"label": "Auto (System Default)", "value": AUTO_INPUT_DEVICE}]

    def refresh_voice_input_options(self):
        return {
            "options": self.get_voice_input_options(),
            "selected_value": self.voice_settings.get("input_device", AUTO_INPUT_DEVICE),
        }

    def set_voice_input_device(self, selected_value):
        selected_value = str(selected_value or AUTO_INPUT_DEVICE)
        available_values = {
            option.get("value")
            for option in self.get_voice_input_options()
            if isinstance(option, dict)
        }
        if selected_value not in available_values:
            selected_value = AUTO_INPUT_DEVICE

        self.voice_settings["input_device"] = selected_value
        self.user_settings["voice"] = self.voice_settings.copy()
        self._save_user_settings()

        selected_label = next(
            (
                option.get("label")
                for option in self.get_voice_input_options()
                if isinstance(option, dict) and option.get("value") == selected_value
            ),
            "Auto (System Default)",
        )

        if self.dashboard:
            try:
                self.dashboard.root.after(
                    0,
                    lambda opts=self.get_voice_input_options(), val=selected_value: self.dashboard.set_voice_input_options(opts, val),
                )
            except Exception:
                pass

        if self.voice_settings.get("control_enabled", False):
            voice_control = self._get_or_create_voice_control()
            try:
                voice_control.stop()
            except Exception:
                pass
            started = voice_control.start()
            if started:
                self._update_voice_status(f"Voice input switched to {selected_label}")
            else:
                self._update_voice_status("Voice control unavailable. Install offline voice dependencies.")
        else:
            self._update_voice_status(f"Voice input set to {selected_label}")

    def set_action_bindings(self, bindings):
        self.action_bindings = self.user_settings["action_bindings"].copy()
        self.action_bindings.update(bindings)
        self.user_settings["action_bindings"] = self.action_bindings.copy()
        self.keyboard.set_action_bindings(self.action_bindings)
        self._save_user_settings()

    def set_custom_apps(self, custom_apps):
        self.custom_apps.update(custom_apps)
        self.user_settings["custom_apps"] = self.custom_apps.copy()
        self.keyboard.set_custom_apps(self.custom_apps)
        self.voice_command_processor.set_custom_apps(self.custom_apps)
        self._save_user_settings()

    def set_canvas_settings(self, settings):
        self.canvas_settings.update(settings)
        self.user_settings["canvas"] = self.canvas_settings.copy()
        self._apply_canvas_settings()
        self._save_user_settings()

    def _save_user_settings(self):
        try:
            save_settings(self.user_settings)
        except Exception:
            pass

    def _update_voice_status(self, message):
        print(f"[Voice] {message}")
        try:
            if self.dashboard:
                self.dashboard.root.after(
                    0,
                    lambda m=message: self.dashboard.set_voice_control_status(m),
                )
        except Exception:
            pass

    def _handle_voice_transcript(self, transcript):
        self._update_voice_status(f"Heard: {transcript}")

    def _handle_voice_action(self, transcript, action):
        self._update_voice_status(f"Heard: {transcript} -> {action}")
        if self.logger:
            try:
                self.logger.log("Voice Command", action, self.mode)
            except Exception:
                pass
        try:
            if self.dashboard:
                self.dashboard.root.after(
                    0,
                    lambda a=action: self.dashboard.update_gesture("Voice Command", a),
                )
        except Exception:
            pass

        if self.voice_settings.get("announcer_enabled", True):
            announcer = None
            try:
                # voice is only alive during camera loop — create a temporary one if needed
                announcer = self.voice if (self.voice and self.voice.enabled) else VoiceAnnouncer()
                announcer.speak(action)
            except Exception:
                pass
            finally:
                if announcer is not None and announcer is not self.voice:
                    try:
                        announcer.shutdown()
                    except Exception:
                        pass

    def _apply_canvas_settings(self):
        if not self.canvas:
            return
        color = CANVAS_COLORS.get(self.canvas_settings.get("color_name"))
        if color:
            self.canvas.set_color(color)
        self.canvas.set_thickness(self.canvas_settings.get("thickness", 4))

    def _handle_canvas_tool_gesture(self, gesture):
        if self.canvas_action_cooldown > 0 or not self.canvas:
            return ""

        if gesture == Gesture.THUMB_PINKY:
            color_names = list(CANVAS_COLORS.keys())
            current_name = self.canvas_settings.get("color_name", color_names[0])
            # Guard: current_name may not be in list if settings are stale
            try:
                current_idx = color_names.index(current_name)
            except ValueError:
                current_idx = 0
            new_name = color_names[(current_idx + 1) % len(color_names)]
            self.set_canvas_settings({"color_name": new_name})
            self.canvas_action_cooldown = CANVAS_COLOR_COOLDOWN
            return f"Color: {new_name}"

        if gesture == Gesture.FOUR_UP:
            new_size = min(12, int(self.canvas_settings.get("thickness", 4)) + 1)
            self.set_canvas_settings({"thickness": new_size})
            self.canvas_action_cooldown = CANVAS_BRUSH_SIZE_COOLDOWN
            return f"Brush: {new_size}px"

        if gesture == Gesture.THREE_UP:
            new_size = max(1, int(self.canvas_settings.get("thickness", 4)) - 1)
            self.set_canvas_settings({"thickness": new_size})
            self.canvas_action_cooldown = CANVAS_BRUSH_SIZE_COOLDOWN
            return f"Brush: {new_size}px"

        if gesture == Gesture.THUMB_MIDDLE:
            output_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")
            self.canvas.save_snapshot(output_dir)
            self.canvas_action_cooldown = CANVAS_SAVE_COOLDOWN
            return "Canvas Saved"

        return ""

    def shutdown(self):
        """Clean shutdown of all subsystems. Safe to call multiple times."""
        if self.voice_control:
            try:
                self.voice_control.stop()
            except Exception:
                pass
            self.voice_control = None
        self.stop()



def main():
    app = VirtualMouseApp()

    def on_start():
        app.start_camera_loop()

    def on_stop():
        app.stop()

    def on_mode_change(mode):
        app.set_mode(mode)

    def on_pin_camera_change(enabled):
        app.set_camera_topmost(enabled)

    def on_advanced_change(enabled):
        app.set_advanced_controls(enabled)

    dashboard = Dashboard(
        on_start=on_start,
        on_stop=on_stop,
        on_close_app=app.shutdown,
        on_mode_change=on_mode_change,
        on_pin_camera_change=on_pin_camera_change,
        on_advanced_change=on_advanced_change,
        on_voice_announcer_change=app.set_voice_announcer_enabled,
        on_voice_control_change=app.set_voice_control_enabled,
        on_voice_input_change=app.set_voice_input_device,
        on_refresh_voice_inputs=app.refresh_voice_input_options,
        on_action_bindings_change=app.set_action_bindings,
        on_custom_apps_change=app.set_custom_apps,
        on_canvas_settings_change=app.set_canvas_settings,
        initial_action_bindings=app.action_bindings,
        initial_canvas_settings=app.canvas_settings,
        initial_custom_apps=app.custom_apps,
        initial_voice_announcer_enabled=app.voice_settings.get("announcer_enabled", True),
        initial_voice_control_enabled=app.voice_settings.get("control_enabled", False),
        initial_voice_input_options=app.get_voice_input_options(),
        initial_voice_input_value=app.voice_settings.get("input_device", AUTO_INPUT_DEVICE),
    )
    app.dashboard = dashboard
    app._update_voice_status("Voice control idle")

    if app.voice_settings.get("control_enabled", False):
        app.set_voice_control_enabled(True)

    print("=" * 50)
    print("  VirtualMouse - Hand Gesture Controller")
    print("  Final Year B.E. Project - 2026")
    print("=" * 50)
    print("  Press START in the dashboard to begin")
    print("  Press Q or Enter in camera window to quit")
    print("=" * 50)

    dashboard.run()


if __name__ == "__main__":
    main()

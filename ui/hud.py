"""
HUD Overlay Module
Refined heads-up display for the camera feed.
"""

import cv2
import time


class HUDOverlay:
    """Real-time heads-up display rendered on the OpenCV camera frame."""

    def __init__(self):
        self.prev_time = time.time()
        self.fps = 0
        self.gesture_name = "Neutral"
        self.mode = "Normal"
        self.finger_binary = "00000"
        self.stability = 0
        self.action_text = ""
        self.action_timer = 0

    def update_fps(self):
        current_time = time.time()
        dt = current_time - self.prev_time
        self.fps = int(1 / dt) if dt > 0 else 0
        self.prev_time = current_time

    def set_gesture(self, name, stability=0, binary="00000"):
        self.gesture_name = name
        self.stability = min(stability, 5)
        self.finger_binary = binary

    def set_mode(self, mode):
        self.mode = mode

    def flash_action(self, text):
        self.action_text = text
        self.action_timer = 30

    def _panel(self, frame, x1, y1, x2, y2, color, alpha=0.68):
        overlay = frame.copy()
        cv2.rectangle(overlay, (x1, y1), (x2, y2), color, -1)
        cv2.addWeighted(overlay, alpha, frame, 1 - alpha, 0, frame)

    def render(self, frame):
        h, w = frame.shape[:2]
        self.update_fps()

        # Resolution-aware scale factor (base: 640x480)
        scale = min(w / 640.0, h / 480.0)
        scale = max(0.6, min(scale, 2.0))

        mode_color = {
            "Normal": (20, 110, 60),
            "Air Canvas": (130, 90, 10),
            "Presentation": (85, 70, 20),
        }.get(self.mode, (55, 55, 55))

        # Top-left: FPS
        fps_w = int(122 * scale)
        fps_h = int(42 * scale)
        self._panel(frame, 14, 12, 14 + fps_w, 12 + fps_h, (12, 28, 52))

        # Top-right: Mode
        mode_w = int(158 * scale)
        mode_h = fps_h
        self._panel(frame, w - mode_w - 14, 12, w - 14, 12 + mode_h, mode_color)

        # Bottom: gesture info bar
        bar_h = int(94 * scale)
        self._panel(frame, 14, h - bar_h - 14, w - 14, h - 14, (14, 22, 34))

        cv2.putText(
            frame,
            f"FPS {self.fps}",
            (28, int(40 * scale)),
            cv2.FONT_HERSHEY_DUPLEX,
            0.72 * scale,
            (121, 240, 255),
            max(1, int(scale)),
            cv2.LINE_AA,
        )

        cv2.putText(
            frame,
            f"MODE  {self.mode.upper()}",
            (w - mode_w, int(40 * scale)),
            cv2.FONT_HERSHEY_DUPLEX,
            0.58 * scale,
            (255, 255, 255),
            max(1, int(scale)),
            cv2.LINE_AA,
        )

        # Truncate long gesture names to prevent overflow
        gesture_display = self.gesture_name[:28] if len(self.gesture_name) > 28 else self.gesture_name
        cv2.putText(
            frame,
            gesture_display,
            (28, h - int(70 * scale)),
            cv2.FONT_HERSHEY_DUPLEX,
            1.0 * scale,
            (122, 241, 255),
            max(1, int(2 * scale)),
            cv2.LINE_AA,
        )

        cv2.putText(
            frame,
            f"Fingers  {self.finger_binary}",
            (30, h - int(38 * scale)),
            cv2.FONT_HERSHEY_DUPLEX,
            0.5 * scale,
            (212, 224, 237),
            max(1, int(scale)),
            cv2.LINE_AA,
        )

        bar_x = int(220 * scale)
        bar_y = h - int(50 * scale)
        bar_w = int(124 * scale)
        bar_h_inner = int(12 * scale)
        fill = int((self.stability / 5) * bar_w)
        cv2.rectangle(frame, (bar_x, bar_y), (bar_x + bar_w, bar_y + bar_h_inner), (48, 68, 92), -1)
        cv2.rectangle(frame, (bar_x, bar_y), (bar_x + fill, bar_y + bar_h_inner), (70, 235, 170), -1)
        cv2.putText(
            frame,
            "STABILITY",
            (bar_x, bar_y - int(8 * scale)),
            cv2.FONT_HERSHEY_DUPLEX,
            0.45 * scale,
            (184, 201, 220),
            max(1, int(scale)),
            cv2.LINE_AA,
        )

        if self.action_timer > 0:
            alpha = self.action_timer / 30.0
            action_w = max(int(220 * scale), min(int(360 * scale), 32 + (len(self.action_text) * int(12 * scale))))
            x1 = (w - action_w) // 2
            x2 = x1 + action_w
            self._panel(frame, x1, int(70 * scale), x2, int(112 * scale), (11, 45, 72), alpha=0.72)
            cv2.putText(
                frame,
                self.action_text[:36],
                (x1 + 18, int(98 * scale)),
                cv2.FONT_HERSHEY_DUPLEX,
                0.72 * scale,
                (120, int(235 * alpha), 255),
                max(1, int(2 * scale)),
                cv2.LINE_AA,
            )
            self.action_timer -= 1

        return frame

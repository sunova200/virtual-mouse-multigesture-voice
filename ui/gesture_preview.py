"""
Visual gesture preview widgets for the settings dashboard.
Draws a polished, color-coded hand diagram showing which fingers are up/down.
"""

import tkinter as tk
import math


PREVIEW_STATES = {
    "THUMB": [1, 0, 0, 0, 0],
    "THUMB_PINKY": [1, 0, 0, 0, 1],
    "THUMB_RING": [1, 0, 0, 1, 0],
    "THUMB_RING_PINKY": [1, 0, 0, 1, 1],
    "OK_SIGN": [1, 1, 1, 1, 1],  # special draw
    "FOUR_UP": [0, 1, 1, 1, 1],
    "THREE_UP": [0, 1, 1, 1, 0],
    "THUMB_INDEX_L": [1, 1, 0, 0, 0],
    "THREE_MID": [1, 1, 1, 1, 0],
    "THREE_LAST": [0, 0, 1, 1, 1],
    "THUMB_MIDDLE": [1, 0, 1, 0, 0],
    "INDEX_PINKY": [0, 1, 0, 0, 1],
    "PINKY": [0, 0, 0, 0, 1],
    "RING": [0, 0, 0, 1, 0],
}

# Colors
_UP_COLOR = "#7dd3fc"       # bright sky-blue for raised fingers
_UP_TIP = "#e0f7ff"         # near-white tip glow
_UP_GLOW = "#38bdf8"        # outline glow on raised fingertip
_DOWN_COLOR = "#3b5578"     # muted blue-gray for curled fingers
_DOWN_TIP = "#5a7594"
_PALM_FILL = "#1a3556"
_PALM_OUTLINE = "#2d6cb5"
_BG_COLOR = "#0e213b"
_RING_BG = "#081321"


class GesturePreview(tk.Canvas):
    """Draw a compact, polished hand-pose preview with clear finger states."""

    def __init__(self, parent, gesture_name, **kwargs):
        super().__init__(
            parent,
            width=82,
            height=68,
            bg=_BG_COLOR,
            highlightthickness=0,
            bd=0,
            **kwargs,
        )
        self.gesture_name = gesture_name
        self._draw()

    def _draw(self):
        self.delete("all")
        states = PREVIEW_STATES.get(self.gesture_name, [0, 0, 0, 0, 0])

        # Background circle
        self.create_oval(4, 6, 78, 64, fill=_RING_BG, outline="")

        # Palm body — rounded polygon
        self.create_polygon(
            24, 52,
            22, 38,
            28, 26,
            42, 22,
            56, 26,
            62, 38,
            60, 54,
            28, 56,
            fill=_PALM_FILL,
            outline=_PALM_OUTLINE,
            width=1.5,
            smooth=True,
        )

        # Wrist stub
        self.create_polygon(
            30, 56,
            28, 66,
            52, 66,
            50, 56,
            fill=_PALM_FILL,
            outline="",
        )

        # ─── Draw Thumb ───
        if states[0]:
            # Thumb extended — angled outward
            self.create_line(
                26, 42, 16, 34, 10, 24,
                smooth=True, width=7, fill=_UP_COLOR, capstyle=tk.ROUND,
            )
            self.create_oval(6, 18, 16, 28, fill=_UP_TIP, outline=_UP_GLOW, width=1.5)
        else:
            # Thumb curled — short, muted
            self.create_line(
                26, 44, 19, 42, 15, 40,
                smooth=True, width=6, fill=_DOWN_COLOR, capstyle=tk.ROUND,
            )
            self.create_oval(11, 36, 19, 44, fill=_DOWN_TIP, outline="")

        # ─── Draw Fingers ───
        finger_x = [32, 42, 52, 62]
        finger_lengths = [28, 31, 27, 21]
        base_y = 40

        for i, (x, length, state) in enumerate(zip(finger_x, finger_lengths, states[1:])):
            if state:
                # Finger UP — tall, bright
                top_y = base_y - length
                self.create_line(
                    x, base_y, x, top_y,
                    width=7, fill=_UP_COLOR, capstyle=tk.ROUND,
                )
                self.create_oval(
                    x - 5, top_y - 5, x + 5, top_y + 5,
                    fill=_UP_TIP, outline="",
                )
                # Glow ring on raised fingertip
                self.create_oval(
                    x - 7, top_y - 7, x + 7, top_y + 7,
                    outline=_UP_GLOW, width=1,
                )
            else:
                # Finger DOWN — short stub, muted
                top_y = base_y - 7
                self.create_line(
                    x, base_y, x, top_y,
                    width=6, fill=_DOWN_COLOR, capstyle=tk.ROUND,
                )
                self.create_oval(
                    x - 4, top_y - 4, x + 4, top_y + 4,
                    fill=_DOWN_TIP, outline="",
                )

        # ─── Special Gesture Indicators ───
        if self.gesture_name == "THUMB_INDEX_L":
            # Draw L-shape connector between thumb and index
            self.create_line(18, 22, 34, 12, width=3, fill="#b5e8ff", capstyle=tk.ROUND)

        elif self.gesture_name == "OK_SIGN":
            # Draw pinch circle between thumb and index
            self.create_oval(16, 25, 34, 42, outline="#b5e8ff", width=2.5)

        elif self.gesture_name == "INDEX_PINKY":
            # Rock sign — small arc between index and pinky
            self.create_line(
                32, 12, 42, 18, 52, 18, 62, 12,
                smooth=True, width=1.5, fill="#5b9bd5",
            )

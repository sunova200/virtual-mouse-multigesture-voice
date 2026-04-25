"""
Air Canvas Module
Draw on the screen with your fingertip in mid-air.
"""

import cv2
import numpy as np
import os
import datetime

from utils.config import (
    CANVAS_ALPHA,
    CANVAS_COLOR,
    CANVAS_ERASER_RADIUS,
    CANVAS_MIN_DRAW_STEP,
    CANVAS_SMOOTHING,
    CANVAS_THICKNESS,
)


class AirCanvas:
    """Virtual drawing canvas overlaid on the camera feed."""

    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.canvas = np.zeros((height, width, 3), dtype=np.uint8)
        self.prev_point = None
        self.is_drawing = False
        self.color = CANVAS_COLOR
        self.thickness = CANVAS_THICKNESS
        self.draw_count = 0
        self.min_draw_step = CANVAS_MIN_DRAW_STEP
        self.smoothing = CANVAS_SMOOTHING

    def set_thickness(self, thickness):
        self.thickness = max(1, min(12, int(thickness)))

    def save_snapshot(self, output_dir):
        os.makedirs(output_dir, exist_ok=True)
        filename = f"air_canvas_{datetime.datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.png"
        filepath = os.path.join(output_dir, filename)
        cv2.imwrite(filepath, self.canvas)
        return filepath

    def update(self, hand_landmarks, is_index_up, erase_mode=False):
        if hand_landmarks is None or (not is_index_up and not erase_mode):
            self.prev_point = None
            self.is_drawing = False
            return

        tip = hand_landmarks.landmark[8]
        x = min(max(int(tip.x * self.width), 0), self.width - 1)
        y = min(max(int(tip.y * self.height), 0), self.height - 1)
        current_point = (x, y)

        if self.prev_point is not None:
            current_point = (
                int((self.prev_point[0] * self.smoothing) + (x * (1 - self.smoothing))),
                int((self.prev_point[1] * self.smoothing) + (y * (1 - self.smoothing))),
            )

        if erase_mode:
            self.erase_at_point(current_point)
            self.prev_point = current_point
            self.is_drawing = False
            return

        self.is_drawing = True
        if self.prev_point is not None:
            dx = current_point[0] - self.prev_point[0]
            dy = current_point[1] - self.prev_point[1]
            if (dx * dx + dy * dy) >= (self.min_draw_step * self.min_draw_step):
                cv2.line(
                    self.canvas,
                    self.prev_point,
                    current_point,
                    self.color,
                    self.thickness,
                )
                self.draw_count += 1

        self.prev_point = current_point

    def erase_at_point(self, point):
        cv2.circle(self.canvas, point, CANVAS_ERASER_RADIUS, (0, 0, 0), -1)

    def clear(self):
        self.canvas = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        self.prev_point = None
        self.draw_count = 0

    def overlay(self, frame):
        """Overlay canvas drawings onto the camera frame with proper alpha blending."""
        gray = cv2.cvtColor(self.canvas, cv2.COLOR_BGR2GRAY)
        _, mask = cv2.threshold(gray, 1, 255, cv2.THRESH_BINARY)

        # Direct pixel blending — avoids the washed-out look of addWeighted on masked frames
        mask_bool = mask.astype(bool)
        blended = frame.copy()
        if mask_bool.any():
            # Alpha blend only where canvas has content
            mask_3ch = np.stack([mask_bool] * 3, axis=-1)
            canvas_float = self.canvas.astype(np.float32)
            frame_float = frame.astype(np.float32)
            blended_pixels = (canvas_float * CANVAS_ALPHA + frame_float * (1.0 - CANVAS_ALPHA))
            blended = np.where(mask_3ch, blended_pixels.astype(np.uint8), frame)

        # Draw cursor indicator
        if self.prev_point is not None:
            cv2.circle(blended, self.prev_point, 10, (255, 255, 255), 2)
        return blended

    def set_color(self, color):
        self.color = color

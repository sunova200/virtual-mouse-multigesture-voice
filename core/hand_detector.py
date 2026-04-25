"""
Hand Detector Module
Wraps MediaPipe Hand Landmarker (Tasks API) to extract raw landmark data.
Only responsibility: detect hands and return (x, y, z) landmarks.
All gesture logic is handled by gesture_engine.py.

Uses MediaPipe Tasks API (2025+) — the latest standard.
"""

import cv2
import os
import time
import numpy as np

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ.setdefault("GLOG_minloglevel", "3")
os.environ.setdefault("GRPC_VERBOSITY", "ERROR")

try:
    from absl import logging as absl_logging

    absl_logging.set_verbosity(absl_logging.ERROR)
    absl_logging.set_stderrthreshold("error")
except Exception:
    pass

import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision
from utils.config import (
    DETECTION_SCALE,
    MAX_NUM_HANDS,
    MIN_DETECTION_CONFIDENCE,
    MIN_PRESENCE_CONFIDENCE,
    MIN_TRACKING_CONFIDENCE,
    LOW_POWER_DETECTION_SCALE,
    RECOVERY_DETECTION_CONFIDENCE,
    RECOVERY_PRESENCE_CONFIDENCE,
    RECOVERY_TRACKING_CONFIDENCE,
    HandLabel,
)


class _LandmarkWrapper:
    """
    Wraps Tasks API landmarks to match the old solutions-style landmark access.
    So gesture_engine.py can use: landmark[idx].x, landmark[idx].y, landmark[idx].z
    """

    def __init__(self, task_landmarks, handedness=None):
        self.landmark = task_landmarks
        self.handedness = handedness or "Right"


class HandDetector:
    """
    Detects hands in a video frame using MediaPipe Hand Landmarker (Tasks API).
    Returns landmark objects compatible with gesture_engine.
    """

    def __init__(self):
        model_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "hand_landmarker.task",
        )

        base_options = mp_python.BaseOptions(model_asset_path=model_path)
        options = mp_vision.HandLandmarkerOptions(
            base_options=base_options,
            num_hands=MAX_NUM_HANDS,
            min_hand_detection_confidence=MIN_DETECTION_CONFIDENCE,
            min_hand_presence_confidence=MIN_PRESENCE_CONFIDENCE,
            min_tracking_confidence=MIN_TRACKING_CONFIDENCE,
            running_mode=mp_vision.RunningMode.VIDEO,
        )
        recovery_options = mp_vision.HandLandmarkerOptions(
            base_options=base_options,
            num_hands=MAX_NUM_HANDS,
            min_hand_detection_confidence=RECOVERY_DETECTION_CONFIDENCE,
            min_hand_presence_confidence=RECOVERY_PRESENCE_CONFIDENCE,
            min_tracking_confidence=RECOVERY_TRACKING_CONFIDENCE,
            running_mode=mp_vision.RunningMode.IMAGE,
        )
        self._landmarker = mp_vision.HandLandmarker.create_from_options(options)
        self._recovery_landmarker = mp_vision.HandLandmarker.create_from_options(
            recovery_options
        )
        self.dom_hand_right = True
        self._timestamp_ms = 0
        self._closed = False
        self._clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        self._recovery_lut = self._build_gamma_lut(1.2)
        self.low_power_mode = False
        self._recovery_counter = 0

    def process_frame(self, frame):
        """
        Process a BGR frame and return detection results.

        Parameters
        ----------
        frame : np.ndarray
            BGR image from camera.

        Returns
        -------
        result : HandLandmarkerResult
            Contains hand_landmarks and handedness.
        display_frame : np.ndarray
            The flipped BGR frame for display.
        """
        flipped = cv2.flip(frame, 1)
        detect_frame = self._scale_frame(
            flipped,
            LOW_POWER_DETECTION_SCALE if self.low_power_mode else DETECTION_SCALE,
        )
        enhanced = flipped
        if detect_frame is not flipped:
            enhanced = detect_frame
        if not self.low_power_mode and self._should_enhance(detect_frame):
            enhanced = self._preprocess_for_detection(detect_frame)
        rgb = cv2.cvtColor(enhanced, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        now_ms = int(time.monotonic() * 1000)
        # detect_for_video requires strictly increasing timestamps.
        self._timestamp_ms = max(self._timestamp_ms + 1, now_ms)
        result = self._landmarker.detect_for_video(mp_image, self._timestamp_ms)
        if not result.hand_landmarks and self._should_run_recovery():
            recovery = self._recover_fast_motion(detect_frame)
            if recovery.hand_landmarks:
                result = recovery
        return result, flipped

    def _recover_fast_motion(self, frame):
        """
        Recovery pass for blur-heavy fast motion.
        Uses stronger sharpening + gamma lift with lower thresholds.
        """
        boosted = self._preprocess_for_recovery(frame)
        rgb = cv2.cvtColor(boosted, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        return self._recovery_landmarker.detect(mp_image)

    def _preprocess_for_detection(self, frame):
        """
        Improve hand visibility under varying light with local contrast enhancement.
        """
        lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
        l_ch, a_ch, b_ch = cv2.split(lab)
        l_ch = self._clahe.apply(l_ch)
        enhanced_lab = cv2.merge((l_ch, a_ch, b_ch))
        return cv2.cvtColor(enhanced_lab, cv2.COLOR_LAB2BGR)

    def _preprocess_for_recovery(self, frame):
        """
        Aggressive pre-processing path used only when normal detection misses.
        """
        enhanced = self._preprocess_for_detection(frame)
        sharpened = cv2.addWeighted(
            enhanced, 1.5, cv2.GaussianBlur(enhanced, (0, 0), 1.2), -0.5, 0
        )
        return cv2.LUT(sharpened, self._recovery_lut)

    def _should_enhance(self, frame):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        mean_luma = float(gray.mean())
        return mean_luma < 95 or mean_luma > 185

    def _should_run_recovery(self):
        if not self.low_power_mode:
            return True
        self._recovery_counter = (self._recovery_counter + 1) % 3
        return self._recovery_counter == 0

    def set_low_power_mode(self, enabled):
        self.low_power_mode = bool(enabled)

    def _scale_frame(self, frame, scale):
        if scale >= 0.999:
            return frame
        return cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)

    def _build_gamma_lut(self, gamma):
        table = np.array(
            [((i / 255.0) ** (1.0 / gamma)) * 255 for i in range(256)],
            dtype=np.uint8,
        )
        return table.reshape((1, 256))

    def classify_hands(self, result):
        """
        Classify detected hands into major (dominant) and minor.

        NOTE: Because we flip the frame horizontally before processing,
        the Tasks API handedness labels are from the ORIGINAL (unflipped)
        perspective, so Left/Right are swapped relative to what the user sees.
        We correct for this here.

        Parameters
        ----------
        result : HandLandmarkerResult

        Returns
        -------
        tuple : (major_landmarks_wrapper, minor_landmarks_wrapper)
            Either can be None if not detected.
        """
        if not result.hand_landmarks:
            return None, None

        if not result.handedness or len(result.handedness) != len(result.hand_landmarks):
            # Mismatch between landmarks and handedness — treat as no detection
            return None, None

        left, right = None, None

        for idx, handedness_list in enumerate(result.handedness):
            label = handedness_list[0].category_name
            corrected_label = "Right" if label == "Left" else "Left"
            wrapped = _LandmarkWrapper(result.hand_landmarks[idx], corrected_label)
            # After horizontal flip, Left ↔ Right are swapped
            if label == "Left":
                right = wrapped   # appears as right in flipped display
            else:
                left = wrapped    # appears as left in flipped display

        # Fallback: if only one hand detected, treat it as major
        if right is None and left is not None:
            right = left
            left = None
        elif left is None and right is not None:
            pass  # right already set

        if self.dom_hand_right:
            return right, left
        return left, right


    def draw_landmarks(self, frame, result):
        """
        Draw hand landmarks on the frame.

        Parameters
        ----------
        frame : np.ndarray
        result : HandLandmarkerResult
        """
        if not result.hand_landmarks:
            return

        for hand_lms in result.hand_landmarks:
            if len(hand_lms) < 21:
                continue  # skip incomplete landmark sets

            # Manual drawing since solutions may not be available
            h, w = frame.shape[:2]
            points = []
            for lm in hand_lms:
                px, py = int(lm.x * w), int(lm.y * h)
                points.append((px, py))
                cv2.circle(frame, (px, py), 3, (0, 255, 128), -1)

            # Draw connections
            connections = [
                (0, 1), (1, 2), (2, 3), (3, 4),      # Thumb
                (0, 5), (5, 6), (6, 7), (7, 8),      # Index
                (0, 9), (9, 10), (10, 11), (11, 12),  # Middle
                (0, 13), (13, 14), (14, 15), (15, 16),  # Ring
                (0, 17), (17, 18), (18, 19), (19, 20),  # Pinky
                (5, 9), (9, 13), (13, 17),              # Palm
            ]
            for start, end in connections:
                if start < len(points) and end < len(points):
                    cv2.line(frame, points[start], points[end], (0, 200, 255), 2)

    def release(self):
        """Release resources."""
        if self._closed:
            return
        self._landmarker.close()
        self._recovery_landmarker.close()
        self._closed = True

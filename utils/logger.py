"""
Session Logger Module
Logs every gesture action with timestamp to a CSV file.
Useful for generating analytics and including data in project report.
"""

import csv
import os
import datetime


class SessionLogger:
    """
    Records gesture events to a CSV file for session analytics.
    Each row: [timestamp, gesture_name, action, mode]
    """

    def __init__(self):
        log_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")
        os.makedirs(log_dir, exist_ok=True)
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        self.filepath = os.path.join(log_dir, f"session_{timestamp}.csv")
        self._gesture_counts = {}
        self._total_actions = 0
        self._pending_flush = 0
        self._file = open(self.filepath, "w", newline="", encoding="utf-8")
        self._writer = csv.writer(self._file)

        # Write CSV header
        self._writer.writerow(["Timestamp", "Gesture", "Action", "Mode"])
        self._file.flush()

    def log(self, gesture_name, action, mode="Normal"):
        """
        Log a single gesture event.

        Parameters
        ----------
        gesture_name : str
            Name of the gesture detected.
        action : str
            Description of the action performed.
        mode : str
            Current operating mode (Normal, Air Canvas, etc.)
        """
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        self._writer.writerow([timestamp, gesture_name, action, mode])
        self._pending_flush += 1
        if self._pending_flush >= 5:
            self._file.flush()
            self._pending_flush = 0

        # Track counts
        self._gesture_counts[gesture_name] = self._gesture_counts.get(gesture_name, 0) + 1
        self._total_actions += 1

    def get_counts(self):
        """Return gesture usage counts dict."""
        return self._gesture_counts.copy()

    def get_total(self):
        """Return total number of logged actions."""
        return self._total_actions

    def get_filepath(self):
        """Return the path to the current session log file."""
        return self.filepath

    def close(self):
        """Close open file handle safely."""
        try:
            if getattr(self, "_file", None) and not self._file.closed:
                self._file.flush()
                self._file.close()
        except Exception:
            pass

    def __del__(self):
        """Safety net — close file handle if close() was never called."""
        self.close()

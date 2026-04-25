"""
Voice Announcer Module
Text-to-speech feedback for gesture actions.
Uses Windows built-in SAPI5 via PowerShell (primary) — 100% reliable, no singleton issues.
Falls back to pyttsx3 if PowerShell is unavailable.
Runs in a background thread so TTS never blocks the gesture loop.
"""

import subprocess
import threading
import queue
import time
import sys

try:
    import pyttsx3
    TTS_PYTTSX3_AVAILABLE = True
except ImportError:
    TTS_PYTTSX3_AVAILABLE = False

from utils.config import VOICE_ENABLED, VOICE_RATE


def _speak_powershell(text, rate=3):
    """
    Speak using Windows built-in SAPI5 via PowerShell.
    Stateless — spawns a fresh process each time, zero singleton issues.
    Returns True if launched, False if failed.
    """
    try:
        # Sanitize: remove chars that could break PowerShell string
        safe = text.replace('"', '').replace("'", "").replace("`", "").replace("$", "").strip()
        if not safe:
            return False
        ps_cmd = (
            f'Add-Type -AssemblyName System.Speech; '
            f'$t = New-Object System.Speech.Synthesis.SpeechSynthesizer; '
            f'$t.Rate = {rate}; '
            f'$t.Speak("{safe}")'
        )
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except Exception:
        return False


class VoiceAnnouncer:
    """
    Speaks gesture action names aloud in real-time.
    Non-blocking: uses a background thread + queue.
    Primary: Windows PowerShell SAPI5 (stateless, always works).
    Fallback: pyttsx3 with forced engine re-init.
    """

    def __init__(self):
        self.enabled = VOICE_ENABLED
        self._queue = queue.Queue(maxsize=6)
        self._last_spoken = ""
        self._last_spoken_at = 0.0
        self._thread = None
        self._ps_available = sys.platform == "win32"

        if self.enabled:
            self._start_worker()

    def _start_worker(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def _worker(self):
        """
        Background TTS worker.
        Uses PowerShell SAPI5 by default — each speak is a fresh subprocess call.
        Falls back to pyttsx3 if PowerShell fails.
        """
        ps_works = self._ps_available

        while True:
            try:
                text = self._queue.get(timeout=1.0)
            except queue.Empty:
                continue

            if text is None:
                break

            spoken = False

            # ── Primary: PowerShell SAPI5 ──────────────────────────────────
            if ps_works:
                # Convert VOICE_RATE (words-per-minute ~180) to SAPI rate (-10 to +10)
                # 180 wpm ≈ rate 3 on SAPI scale
                sapi_rate = 3
                spoken = _speak_powershell(text, rate=sapi_rate)
                if spoken:
                    # Wait for approx speech duration before picking next item
                    # (rough estimate: ~12 chars/second at rate=3)
                    est_seconds = max(0.4, len(text) / 12.0)
                    time.sleep(min(est_seconds, 4.0))

            # ── Fallback: pyttsx3 with forced re-init ──────────────────────
            if not spoken and TTS_PYTTSX3_AVAILABLE:
                try:
                    # Force-clear the pyttsx3 singleton cache so we always get a fresh engine
                    try:
                        pyttsx3._activeEngines.pop(None, None)
                        pyttsx3._activeEngines.pop("sapi5", None)
                    except AttributeError:
                        pass
                    engine = pyttsx3.init()
                    engine.setProperty("rate", VOICE_RATE)
                    voices = engine.getProperty("voices")
                    if voices and len(voices) > 1:
                        engine.setProperty("voice", voices[1].id)
                    engine.say(text)
                    engine.runAndWait()
                    try:
                        engine.stop()
                    except Exception:
                        pass
                except Exception:
                    pass

    def speak(self, text):
        """
        Queue text for speech. Deduplicates rapidly repeated identical phrases.
        """
        if not self.enabled:
            return

        text = str(text).strip()
        if not text:
            return

        now = time.monotonic()
        if text == self._last_spoken and now - self._last_spoken_at < 1.0:
            return

        self._last_spoken = text
        self._last_spoken_at = now

        # Ensure worker is alive (auto-restart if it died)
        if self._thread is None or not self._thread.is_alive():
            self._start_worker()

        # Drop oldest if queue is full so new commands go through
        try:
            self._queue.put_nowait(text)
        except queue.Full:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(text)
            except queue.Full:
                pass

    def toggle(self):
        """Toggle voice announcer on/off."""
        self.enabled = not self.enabled
        if self.enabled:
            self._start_worker()
        return self.enabled

    def shutdown(self):
        """Stop the background worker cleanly."""
        if self._thread and self._thread.is_alive():
            try:
                self._queue.put(None, timeout=0.5)
            except Exception:
                pass
            self._thread.join(timeout=2.0)
        self._thread = None
        self.enabled = False

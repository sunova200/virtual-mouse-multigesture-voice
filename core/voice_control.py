"""
Offline voice control for Phase 1 deterministic system commands.

This module intentionally keeps the first implementation focused on reliable,
offline command routing. It is designed so a later local-LLM "agent mode" can
sit behind the same command processor.
"""

import json
import os
import queue
import re
import subprocess
import threading
import time
import urllib.request
import urllib.parse
import webbrowser
import zipfile
from difflib import SequenceMatcher, get_close_matches

import pyautogui

# Point HuggingFace to local models/whisper folder — works offline & portable
# NOTE: Use os.environ[] (force), NOT setdefault — user env vars may override otherwise
# NOTE: Use HUGGINGFACE_HUB_CACHE (not HF_HOME) — HF_HOME adds /hub/ subfolder automatically
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_LOCAL_HF_CACHE = os.path.join(_PROJECT_ROOT, "models", "whisper")
if os.path.isdir(_LOCAL_HF_CACHE):
    os.environ["HUGGINGFACE_HUB_CACHE"] = _LOCAL_HF_CACHE
    os.environ["HF_DATASETS_CACHE"] = _LOCAL_HF_CACHE
# Always use mirror as fallback for any downloads
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

try:
    import sounddevice as sd
    from vosk import KaldiRecognizer, Model as VoskModel

    VOICE_CONTROL_AVAILABLE = True
except ImportError:
    VOICE_CONTROL_AVAILABLE = False
    sd = None
    KaldiRecognizer = None
    VoskModel = None

try:
    from faster_whisper import WhisperModel
    WHISPER_AVAILABLE = True
except ImportError:
    WhisperModel = None
    WHISPER_AVAILABLE = False


DEFAULT_VOSK_MODEL = "vosk-model-small-en-us-0.15"
DEFAULT_VOSK_URL = (
    "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
)
VOICE_SAMPLE_RATE = 16000
VOICE_BLOCKSIZE = 2000            # smaller blocks = faster recognition response
VOICE_QUEUE_MAXSIZE = 16
VOICE_DEDUP_SECONDS = 0.8         # reduced from 1.2 so repeated commands work faster
AUTO_INPUT_DEVICE = "auto"

# Whisper configuration
# tiny.en = ~75MB download, loads in ~2s, transcribes short commands fast on CPU.
# small.en = ~460MB, higher accuracy but ~4x slower load -- overkill for voice commands.
WHISPER_MODEL_SIZE = "small.en"   # 460MB — much better accuracy for natural commands
WHISPER_BEAM_SIZE = 3             # balanced: 3 = good accuracy, low latency
WHISPER_VAD_THRESHOLD = 0.015     # slightly raised to ignore breath/background noise
WHISPER_SILENCE_DURATION = 0.5    # seconds of silence to end segment (was 0.6)
WHISPER_MIN_SPEECH_DURATION = 0.25 # ignore very short noise blips
WHISPER_MAX_SPEECH_DURATION = 6.0 # max recording cap per segment

APP_SPECS = {
    "chrome": {
        "label": "Chrome",
        "launch": "chrome",
        "path_candidates": [
            r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
            r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
            r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
        ],
        "processes": ["chrome.exe"],
    },
    "edge": {
        "label": "Microsoft Edge",
        "launch": "msedge",
        "path_candidates": [
            r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
            r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
            r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe",
        ],
        "processes": ["msedge.exe"],
    },
    "vscode": {
        "label": "VS Code",
        "launch": "code",
        "path_candidates": [
            r"%LocalAppData%\Programs\Microsoft VS Code\Code.exe",
            r"%ProgramFiles%\Microsoft VS Code\Code.exe",
            r"%ProgramFiles(x86)%\Microsoft VS Code\Code.exe",
        ],
        "processes": ["Code.exe"],
    },
    "notepad": {
        "label": "Notepad",
        "launch": "notepad",
        "processes": ["notepad.exe"],
    },
    "calculator": {
        "label": "Calculator",
        "launch": "calc",
        "processes": ["CalculatorApp.exe", "calc.exe"],
    },
    "explorer": {
        "label": "File Explorer",
        "launch": "explorer",
        "processes": ["explorer.exe"],
    },
    "paint": {
        "label": "Paint",
        "launch": "mspaint",
        "processes": ["mspaint.exe"],
    },
    "cmd": {
        "label": "Command Prompt",
        "launch": "cmd",
        "processes": ["cmd.exe"],
    },
    "powershell": {
        "label": "PowerShell",
        "launch": "powershell",
        "processes": ["powershell.exe"],
    },
    "settings": {
        "label": "Settings",
        "launch": "ms-settings:",
        "processes": ["SystemSettings.exe"],
    },
    "discord": {
        "label": "Discord",
        "launch": "discord",
        "path_candidates": [
            r"%LocalAppData%\Discord\Update.exe",
            r"%LocalAppData%\Discord\app-*\Discord.exe",
        ],
        "launch_args": ["--processStart", "Discord.exe"],
        "processes": ["Discord.exe", "Update.exe"],
    },
    "control_panel": {
        "label": "Control Panel",
        "launch": "control",
        "processes": ["control.exe"],
    },
    "device_manager": {
        "label": "Device Manager",
        "launch": "devmgmt.msc",
        "processes": ["mmc.exe"],
    },
    "disk_management": {
        "label": "Disk Management",
        "launch": "diskmgmt.msc",
        "processes": ["mmc.exe"],
    },
    "task_manager": {
        "label": "Task Manager",
        "launch": "taskmgr",
        "processes": ["Taskmgr.exe"],
    },
    "visual_studio": {
        "label": "Visual Studio",
        "launch": "devenv",
        "path_candidates": [
            r"%ProgramFiles%\Microsoft Visual Studio\*\*\Common7\IDE\devenv.exe",
            r"%ProgramFiles(x86)%\Microsoft Visual Studio\*\*\Common7\IDE\devenv.exe",
        ],
        "processes": ["devenv.exe"],
    },
    "spotify": {
        "label": "Spotify",
        "launch": "spotify",
        "path_candidates": [
            r"%AppData%\Spotify\Spotify.exe",
            r"%LocalAppData%\Microsoft\WindowsApps\Spotify.exe",
        ],
        "processes": ["Spotify.exe"],
    },
    "vlc": {
        "label": "VLC",
        "launch": "vlc",
        "path_candidates": [
            r"%ProgramFiles%\VideoLAN\VLC\vlc.exe",
            r"%ProgramFiles(x86)%\VideoLAN\VLC\vlc.exe",
        ],
        "processes": ["vlc.exe"],
    },
    "word": {
        "label": "Microsoft Word",
        "launch": "winword",
        "processes": ["WINWORD.EXE"],
    },
    "excel": {
        "label": "Microsoft Excel",
        "launch": "excel",
        "processes": ["EXCEL.EXE"],
    },
    "terminal": {
        "label": "Windows Terminal",
        "launch": "wt",
        "processes": ["WindowsTerminal.exe"],
    },
    "snipping_tool": {
        "label": "Snipping Tool",
        "launch": "snippingtool",
        "processes": ["SnippingTool.exe"],
    },
    "teams": {
        "label": "Microsoft Teams",
        "launch": "ms-teams:",
        "processes": ["Teams.exe", "ms-teams.exe"],
    },
    "telegram": {
        "label": "Telegram",
        "launch": "telegram",
        "path_candidates": [
            r"%AppData%\Telegram Desktop\Telegram.exe",
            r"%LocalAppData%\Telegram Desktop\Telegram.exe",
        ],
        "processes": ["Telegram.exe"],
    },
    "whatsapp": {
        "label": "WhatsApp",
        "launch": "whatsapp:",
        "processes": ["WhatsApp.exe"],
    },
}

APP_ALIASES = {
    # Browser
    "chrome": "chrome",
    "google chrome": "chrome",
    "google": "chrome",
    "browser": "chrome",
    "edge": "edge",
    "microsoft edge": "edge",
    # Code editors
    "vs code": "vscode",
    "visual studio code": "vscode",
    "vscode": "vscode",
    "code": "vscode",
    "code editor": "vscode",
    "visual studio": "visual_studio",
    # System utilities
    "notepad": "notepad",
    "text editor": "notepad",
    "calculator": "calculator",
    "calc": "calculator",
    "file explorer": "explorer",
    "explorer": "explorer",
    "my computer": "explorer",
    "files": "explorer",
    "paint": "paint",
    "ms paint": "paint",
    "command prompt": "cmd",
    "cmd": "cmd",
    "power shell": "powershell",
    "powershell": "powershell",
    "terminal": "terminal",
    "windows terminal": "terminal",
    # Settings & Management
    "settings": "settings",
    "windows settings": "settings",
    "system settings": "settings",
    "control panel": "control_panel",
    "control": "control_panel",
    "device manager": "device_manager",
    "devices": "device_manager",
    "disk management": "disk_management",
    "disk manager": "disk_management",
    "task manager": "task_manager",
    # Media
    "spotify": "spotify",
    "vlc": "vlc",
    "media player": "vlc",
    "vlc player": "vlc",
    # Office
    "word": "word",
    "microsoft word": "word",
    "excel": "excel",
    "microsoft excel": "excel",
    "spreadsheet": "excel",
    # Communication
    "discord": "discord",
    "teams": "teams",
    "microsoft teams": "teams",
    "telegram": "telegram",
    "whatsapp": "whatsapp",
    "snipping tool": "snipping_tool",
    "screenshot tool": "snipping_tool",
}

MISRECOGNITION_ALIASES = {
    # Common vosk misrecognitions → correct target
    # Chrome
    "broom": "chrome",
    "brohm": "chrome",
    "crome": "chrome",
    "crowm": "chrome",
    "crumb": "chrome",
    "rome": "chrome",
    "chrome um": "chrome",
    "grown": "chrome",
    "brown": "chrome",
    "groom": "chrome",
    # VS Code / Visual Studio
    "visual studio": "vs code",
    "visual studio code": "vs code",
    "v s code": "vs code",
    "we s code": "vs code",
    "visa studio": "visual studio",
    "visual stud": "visual studio",
    # Settings
    "setting": "settings",
    "set things": "settings",
    "your settings": "settings",
    "we all settings": "settings",
    "window settings": "settings",
    "sitting": "settings",
    "sex things": "settings",
    # Notepad
    "no pad": "notepad",
    "note bad": "notepad",
    "not bad": "notepad",
    "note pad": "notepad",
    # Calculator
    "calculate or": "calculator",
    "calculated": "calculator",
    "calcul": "calculator",
    "calculate her": "calculator",
    # Discord
    "discorde": "discord",
    "dis cord": "discord",
    "this cord": "discord",
    "this caught": "discord",
    # Paint
    "pain": "paint",
    "pained": "paint",
    "payne": "paint",
    # Explorer
    "explo": "explorer",
    "explore": "explorer",
    "file explore": "file explorer",
    # PowerShell
    "power show": "powershell",
    "our shell": "powershell",
    "power shall": "powershell",
    # Control Panel
    "control pan": "control panel",
    "control pane": "control panel",
    "controlled panel": "control panel",
    "control pen": "control panel",
    "central panel": "control panel",
    "can troll panel": "control panel",
    # Device Manager
    "device manage": "device manager",
    "device men": "device manager",
    "the wise manager": "device manager",
    "device manger": "device manager",
    "devise manager": "device manager",
    # Disk Management
    "disc management": "disk management",
    "disk manage": "disk management",
    "disk men": "disk management",
    "this management": "disk management",
    "disk managed": "disk management",
    # Task Manager
    "task manage": "task manager",
    "task men": "task manager",
    "tusk manager": "task manager",
    # Spotify
    "spot if i": "spotify",
    "spot a fire": "spotify",
    "spot if eye": "spotify",
    # Teams
    "team": "teams",
    "steam": "teams",
    # Telegram
    "telegram": "telegram",
    "tell a gram": "telegram",
    # Word
    "ward": "word",
    "board": "word",
    # Terminal
    "term in all": "terminal",
    "term final": "terminal",
}

KEY_ALIASES = {
    "enter": "enter",
    "escape": "esc",
    "esc": "esc",
    "tab": "tab",
    "space": "space",
    "backspace": "backspace",
    "delete": "delete",
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
}

COMMAND_FILLERS = {
    "please",
    "can you",
    "could you",
    "would you",
    "for me",
    "jarvis",
    "assistant",
    "virtual mouse",
    "nova",
    "system",
    "computer",
    "hey",
    "okay",
    "ok",
}

COMMAND_HINTS = {
    "open",
    "launch",
    "start",
    "close",
    "quit",
    "exit",
    "volume",
    "brightness",
    "mute",
    "search",
    "find",
    "type",
    "write",
    "press",
    "switch",
    "change",
    "mode",
    "minimize",
    "maximize",
    "camera",
}

NUMBER_WORDS = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}

NUMBER_VOCAB = set(NUMBER_WORDS) | {"hundred", "and"}


def _clean_device_name(name):
    return re.sub(r"\s+", " ", str(name or "")).strip()


def _score_input_device(device):
    name = _clean_device_name(device.get("name", "")).lower()
    score = 0

    if "microphone array" in name:
        score += 180
    if "microphone" in name:
        score += 120
    if "intel" in name or "realtek" in name:
        score += 30
    if "headset" in name or "buds" in name or "hands-free" in name or "bluetooth" in name:
        score -= 140
    if "stereo mix" in name or "sound mapper" in name or "primary sound capture" in name:
        score -= 120
    if "speaker" in name:
        score -= 80

    samplerate = int(device.get("default_samplerate") or 0)
    if samplerate == 16000:
        score += 10
    elif samplerate in {44100, 48000}:
        score += 5

    score += min(int(device.get("max_input_channels", 0)), 4)
    return score


def list_input_devices():
    options = [{"label": "Auto (System Default)", "value": AUTO_INPUT_DEVICE}]
    if sd is None:
        return options

    try:
        devices = sd.query_devices()
    except Exception:
        return options

    ranked = []
    for index, device in enumerate(devices):
        if int(device.get("max_input_channels", 0)) <= 0:
            continue
        ranked.append(
            (
                -_score_input_device(device),
                index,
                _clean_device_name(device.get("name", "")),
            )
        )

    ranked.sort()
    for _, index, name in ranked:
        options.append(
            {
                "label": f"{index}: {name}",
                "value": f"device:{index}",
            }
        )
    return options


def pick_input_device(preferred_value=AUTO_INPUT_DEVICE):
    if not VOICE_CONTROL_AVAILABLE:
        raise RuntimeError("Voice input dependencies are not installed.")

    devices = sd.query_devices()
    preferred_value = str(preferred_value or AUTO_INPUT_DEVICE).strip()

    if preferred_value == AUTO_INPUT_DEVICE:
        default_input = sd.query_devices(kind="input")
        return None, default_input

    if preferred_value.startswith("device:"):
        try:
            preferred_index = int(preferred_value.split(":", 1)[1])
        except Exception:
            preferred_index = None
        if preferred_index is not None and 0 <= preferred_index < len(devices):
            device = devices[preferred_index]
            if int(device.get("max_input_channels", 0)) > 0:
                return preferred_index, device

    # Rank all input devices by quality score and return the best one
    best_index = None
    best_device = None
    best_score = -10**9
    for index, device in enumerate(devices):
        if int(device.get("max_input_channels", 0)) <= 0:
            continue
        score = _score_input_device(device)
        if score > best_score:
            best_score = score
            best_index = index
            best_device = device

    if best_device is not None:
        return best_index, best_device

    # Final fallback: system default
    default_input = sd.query_devices(kind="input")
    return None, default_input


class VoiceCommandProcessor:
    def __init__(
        self,
        keyboard=None,
        custom_apps=None,
        on_start_camera=None,
        on_stop_camera=None,
        on_mode_change=None,
    ):
        self.keyboard = keyboard
        self.custom_apps = custom_apps or {}
        self.on_start_camera = on_start_camera
        self.on_stop_camera = on_stop_camera
        self.on_mode_change = on_mode_change

    def set_custom_apps(self, custom_apps):
        self.custom_apps = custom_apps.copy()

    def execute(self, transcript):
        text = self._normalize_text(transcript)
        if not text:
            return None

        if self._matches_phrase(text, {"start camera", "start the camera"}):
            if self.on_start_camera:
                self.on_start_camera()
            return "Camera Started"

        if self._matches_phrase(text, {"stop camera", "stop the camera"}):
            if self.on_stop_camera:
                self.on_stop_camera()
            return "Camera Stopped"

        mode_label = self._extract_mode_label(text)
        if mode_label:
            if self.on_mode_change:
                self.on_mode_change(mode_label)
            return f"Mode: {mode_label}"

        volume_level = self._extract_level(text, "volume")
        if volume_level is not None:
            level = max(0, min(100, volume_level))
            self._set_volume(level)
            return f"Volume {level} Percent"

        if self._matches_phrase(text, {"volume up", "increase volume", "raise volume"}):
            self._step_volume(8)
            return "Volume Up"

        if self._matches_phrase(text, {"volume down", "decrease volume", "lower volume"}):
            self._step_volume(-8)
            return "Volume Down"

        if self._matches_phrase(text, {"mute", "mute volume", "mute audio"}):
            self._toggle_mute()
            return "Mute Toggled"

        brightness_level = self._extract_level(text, "brightness")
        if brightness_level is not None:
            level = max(0, min(100, brightness_level))
            self._set_brightness(level)
            return f"Brightness {level} Percent"

        if self._matches_phrase(
            text,
            {"brightness up", "increase brightness", "raise brightness"},
        ):
            self._step_brightness(10)
            return "Brightness Up"

        if self._matches_phrase(
            text,
            {"brightness down", "decrease brightness", "lower brightness"},
        ):
            self._step_brightness(-10)
            return "Brightness Down"

        browser_search_match = re.search(
            r"^(?:open|launch|start) (chrome|edge) and search(?: for)? (.+)$",
            text,
        )
        if browser_search_match:
            browser_name = browser_search_match.group(1).strip()
            query = browser_search_match.group(2).strip()
            if self._open_web_search(query, preferred_browser=browser_name):
                browser_label = self._resolve_app_spec(browser_name)["label"]
                return f"Opened {browser_label} Search"
            return None

        open_match = re.search(r"^(?:open|launch|start) (.+)$", text)
        if open_match:
            target = open_match.group(1).strip()
            label = self._open_target(target)
            if label:
                return f"Opened {label}"
            return None

        close_match = re.search(r"^(?:close|quit|exit) (.+)$", text)
        if close_match:
            target = close_match.group(1).strip()
            label = self._close_target(target)
            if label:
                return f"Closed {label}"
            return None

        if self._matches_phrase(text, {"close window", "close current window", "close this window"}):
            pyautogui.hotkey("alt", "f4")
            return "Closed Window"

        # Minimize specific app window (supports both: "minimize discord" and "discord minimize")
        minimize_app_match = re.search(r"^minimize (.+)$", text)
        if not minimize_app_match:
            minimize_app_match = re.search(r"^(.+?) minimize$", text)
        if minimize_app_match:
            app = self._normalize_window_target(minimize_app_match.group(1))
            if app not in {"window", "current window", "this window"}:
                result = self._minimize_app_window(app)
                if result:
                    return result
                return f"Could not minimize {app.title()}"
        if self._matches_phrase(text, {"minimize", "minimize window", "minimize current window", "minimize this"}):
            pyautogui.hotkey("win", "down")
            return "Window Minimized"

        # Maximize specific app window (supports both: "maximize discord" and "discord maximize")
        maximize_app_match = re.search(r"^maximize (.+)$", text)
        if not maximize_app_match:
            maximize_app_match = re.search(r"^(.+?) maximize$", text)
        if maximize_app_match:
            app = self._normalize_window_target(maximize_app_match.group(1))
            if app not in {"window", "current window", "this window"}:
                result = self._maximize_app_window(app)
                if result:
                    return result
                return f"Could not maximize {app.title()}"
        if self._matches_phrase(text, {"maximize", "maximize window", "maximize current window", "maximize this"}):
            pyautogui.hotkey("win", "up")
            return "Window Maximized"

        # ── Browser / Tab Commands ──────────────────────────────────────────
        if self._matches_phrase(text, {"new tab", "open new tab"}):
            pyautogui.hotkey("ctrl", "t")
            return "New Tab"

        if self._matches_phrase(text, {"close tab", "close this tab"}):
            pyautogui.hotkey("ctrl", "w")
            return "Tab Closed"

        if self._matches_phrase(text, {"reopen tab", "reopen closed tab", "restore tab"}):
            pyautogui.hotkey("ctrl", "shift", "t")
            return "Tab Restored"

        if self._matches_phrase(text, {"next tab", "switch tab"}):
            pyautogui.hotkey("ctrl", "tab")
            return "Next Tab"

        if self._matches_phrase(text, {"previous tab", "prev tab", "last tab"}):
            pyautogui.hotkey("ctrl", "shift", "tab")
            return "Previous Tab"

        if self._matches_phrase(text, {"refresh", "reload", "refresh page", "reload page"}):
            pyautogui.hotkey("ctrl", "r")
            return "Page Refreshed"

        if self._matches_phrase(text, {"go back", "back", "previous page"}):
            pyautogui.hotkey("alt", "left")
            return "Gone Back"

        if self._matches_phrase(text, {"go forward", "forward", "next page"}):
            pyautogui.hotkey("alt", "right")
            return "Gone Forward"

        if self._matches_phrase(text, {"new window", "open new window"}):
            pyautogui.hotkey("ctrl", "n")
            return "New Window"

        if self._matches_phrase(text, {"incognito", "private window", "incognito window", "private mode"}):
            pyautogui.hotkey("ctrl", "shift", "n")
            return "Incognito Window"

        if self._matches_phrase(text, {"full screen", "fullscreen", "toggle fullscreen", "toggle full screen"}):
            pyautogui.press("f11")
            return "Fullscreen Toggled"

        if self._matches_phrase(text, {"zoom in", "zoom in page"}):
            pyautogui.hotkey("ctrl", "=")
            return "Zoomed In"

        if self._matches_phrase(text, {"zoom out", "zoom out page"}):
            pyautogui.hotkey("ctrl", "-")
            return "Zoomed Out"

        if self._matches_phrase(text, {"reset zoom", "zoom reset", "zoom normal"}):
            pyautogui.hotkey("ctrl", "0")
            return "Zoom Reset"

        if self._matches_phrase(text, {"find", "find in page", "search in page"}):
            pyautogui.hotkey("ctrl", "f")
            return "Find Opened"

        # ── Edit Commands ───────────────────────────────────────────────────
        if self._matches_phrase(text, {"copy", "copy that", "copy text"}):
            pyautogui.hotkey("ctrl", "c")
            return "Copied"

        if self._matches_phrase(text, {"paste", "paste that", "paste text"}):
            pyautogui.hotkey("ctrl", "v")
            return "Pasted"

        if self._matches_phrase(text, {"cut", "cut that", "cut text"}):
            pyautogui.hotkey("ctrl", "x")
            return "Cut"

        if self._matches_phrase(text, {"undo", "undo that"}):
            pyautogui.hotkey("ctrl", "z")
            return "Undone"

        if self._matches_phrase(text, {"redo", "redo that"}):
            pyautogui.hotkey("ctrl", "y")
            return "Redone"

        if self._matches_phrase(text, {"save", "save file", "save document"}):
            pyautogui.hotkey("ctrl", "s")
            return "Saved"

        if self._matches_phrase(text, {"select all", "select everything"}):
            pyautogui.hotkey("ctrl", "a")
            return "All Selected"

        # ── Scroll Commands ─────────────────────────────────────────────────
        if self._matches_phrase(text, {"scroll up", "page up", "scroll top"}):
            pyautogui.scroll(500)
            return "Scrolled Up"

        if self._matches_phrase(text, {"scroll down", "page down", "scroll bottom"}):
            pyautogui.scroll(-500)
            return "Scrolled Down"

        # ── System Commands ─────────────────────────────────────────────────
        if self._matches_phrase(text, {"screenshot", "take screenshot", "capture screen"}):
            pyautogui.hotkey("win", "shift", "s")
            return "Screenshot"

        if self._matches_phrase(text, {"lock screen", "lock computer", "lock pc"}):
            pyautogui.hotkey("win", "l")
            return "Screen Locked"

        if self._matches_phrase(text, {"show desktop", "go to desktop"}):
            pyautogui.hotkey("win", "d")
            return "Desktop Shown"

        if self._matches_phrase(text, {"task manager", "open task manager"}):
            pyautogui.hotkey("ctrl", "shift", "esc")
            return "Task Manager"

        if self._matches_phrase(text, {"file explorer", "open explorer", "open files", "my computer"}):
            pyautogui.hotkey("win", "e")
            return "File Explorer"

        if self._matches_phrase(text, {"settings", "open settings", "windows settings"}):
            pyautogui.hotkey("win", "i")
            return "Settings Opened"

        if self._matches_phrase(text, {"sleep", "sleep computer", "sleep mode"}):
            subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0", "1", "0"])
            return "Going to Sleep"

        type_match = re.search(r"^(?:type|write) (.+)$", text)
        if type_match:
            payload = type_match.group(1).strip()
            pyautogui.write(payload, interval=0.02)
            return f"Typed {payload[:40]}"

        search_match = re.search(r"^(?:search(?: for)?|find) (.+)$", text)
        if search_match:
            query = search_match.group(1).strip()
            if self._open_web_search(query):
                return f"Searched {query[:40]}"
            return None

        press_match = re.search(r"^press (.+)$", text)
        if press_match:
            key_name = press_match.group(1).strip()
            resolved = KEY_ALIASES.get(key_name)
            if resolved:
                pyautogui.press(resolved)
                return f"Pressed {key_name.title()}"

        # ── Media / Playback ────────────────────────────────────────────────
        if self._matches_phrase(text, {"play", "play pause", "play music", "pause music",
                                       "pause", "play video", "pause video"}):
            pyautogui.press("playpause")
            return "Play/Pause"

        if self._matches_phrase(text, {"next song", "next track", "skip song", "skip track"}):
            pyautogui.press("nexttrack")
            return "Next Track"

        if self._matches_phrase(text, {"previous song", "previous track", "last song",
                                       "go back song", "prev track"}):
            pyautogui.press("prevtrack")
            return "Previous Track"

        if self._matches_phrase(text, {"stop music", "stop song", "stop playback"}):
            pyautogui.press("stop")
            return "Playback Stopped"

        # ── Window Snapping ─────────────────────────────────────────────────
        if self._matches_phrase(text, {"snap left", "snap window left", "move window left"}):
            pyautogui.hotkey("win", "left")
            return "Snapped Left"

        if self._matches_phrase(text, {"snap right", "snap window right", "move window right"}):
            pyautogui.hotkey("win", "right")
            return "Snapped Right"

        if self._matches_phrase(text, {"snap up", "snap window up"}):
            pyautogui.hotkey("win", "up")
            return "Snapped Up"

        if self._matches_phrase(text, {"snap down", "snap window down"}):
            pyautogui.hotkey("win", "down")
            return "Snapped Down"

        # ── Virtual Desktops ────────────────────────────────────────────────
        if self._matches_phrase(text, {"new desktop", "new virtual desktop", "create desktop"}):
            pyautogui.hotkey("win", "ctrl", "d")
            return "New Desktop"

        if self._matches_phrase(text, {"next desktop", "switch desktop", "desktop right"}):
            pyautogui.hotkey("win", "ctrl", "right")
            return "Next Desktop"

        if self._matches_phrase(text, {"previous desktop", "prev desktop", "desktop left"}):
            pyautogui.hotkey("win", "ctrl", "left")
            return "Previous Desktop"

        if self._matches_phrase(text, {"close desktop", "remove desktop"}):
            pyautogui.hotkey("win", "ctrl", "f4")
            return "Desktop Closed"

        if self._matches_phrase(text, {"task view", "show all windows", "mission control"}):
            pyautogui.hotkey("win", "tab")
            return "Task View"

        # ── Clipboard & Emoji ────────────────────────────────────────────────
        if self._matches_phrase(text, {"clipboard", "clipboard history", "open clipboard"}):
            pyautogui.hotkey("win", "v")
            return "Clipboard History"

        if self._matches_phrase(text, {"emoji", "emoji panel", "open emoji", "insert emoji"}):
            pyautogui.hotkey("win", ".")  # Win+. opens emoji panel
            return "Emoji Panel"

        # ── Windows Apps ────────────────────────────────────────────────────
        if self._matches_phrase(text, {"notepad", "open notepad"}):
            subprocess.Popen(["notepad.exe"])
            return "Notepad Opened"

        if self._matches_phrase(text, {"calculator", "open calculator", "calc"}):
            subprocess.Popen(["calc.exe"])
            return "Calculator Opened"

        if self._matches_phrase(text, {"paint", "open paint", "ms paint"}):
            subprocess.Popen(["mspaint.exe"])
            return "Paint Opened"

        if self._matches_phrase(text, {"command prompt", "cmd", "open cmd",
                                       "terminal", "open terminal"}):
            subprocess.Popen(["cmd.exe"])
            return "CMD Opened"

        if self._matches_phrase(text, {"powershell", "open powershell"}):
            subprocess.Popen(["powershell.exe"])
            return "PowerShell Opened"

        if self._matches_phrase(text, {"control panel", "open control panel"}):
            subprocess.Popen(["control.exe"])
            return "Control Panel"

        if self._matches_phrase(text, {"run", "open run", "run dialog"}):
            pyautogui.hotkey("win", "r")
            return "Run Opened"

        if self._matches_phrase(text, {"search bar", "windows search", "start search",
                                       "open search"}):
            pyautogui.hotkey("win", "s")
            return "Search Opened"

        if self._matches_phrase(text, {"action center", "notifications", "notification panel"}):
            pyautogui.hotkey("win", "a")
            return "Action Center"

        # ── Power / System ───────────────────────────────────────────────────
        if self._matches_phrase(text, {"shutdown", "shut down", "shutdown computer",
                                       "power off", "turn off computer"}):
            subprocess.Popen(["shutdown", "/s", "/t", "30", "/c",
                              "Shutting down in 30 seconds. Run 'shutdown /a' to cancel."])
            return "Shutdown in 30s"

        if self._matches_phrase(text, {"cancel shutdown", "abort shutdown"}):
            subprocess.Popen(["shutdown", "/a"])
            return "Shutdown Cancelled"

        if self._matches_phrase(text, {"restart", "reboot", "restart computer",
                                       "reboot computer"}):
            subprocess.Popen(["shutdown", "/r", "/t", "30"])
            return "Restart in 30s"

        # ── App Switching ────────────────────────────────────────────────────
        if self._matches_phrase(text, {"switch app", "alt tab", "next app",
                                       "switch window", "switch application"}):
            pyautogui.hotkey("alt", "tab")
            return "App Switched"

        if self._matches_phrase(text, {"previous app", "last app", "go back app"}):
            pyautogui.hotkey("alt", "shift", "tab")
            return "Previous App"

        # ── Accessibility ────────────────────────────────────────────────────
        if self._matches_phrase(text, {"magnifier", "zoom magnifier", "open magnifier"}):
            pyautogui.hotkey("win", "=")
            return "Magnifier On"

        if self._matches_phrase(text, {"close magnifier", "magnifier off"}):
            pyautogui.hotkey("win", "esc")
            return "Magnifier Off"

        if self._matches_phrase(text, {"narrator", "screen reader", "start narrator"}):
            pyautogui.hotkey("win", "ctrl", "enter")
            return "Narrator Toggled"

        # ── Navigation keys ──────────────────────────────────────────────────
        if self._matches_phrase(text, {"go home", "home", "home key"}):
            pyautogui.press("home")
            return "Home"

        if self._matches_phrase(text, {"go to end", "end", "end key"}):
            pyautogui.press("end")
            return "End"

        if self._matches_phrase(text, {"escape", "cancel", "press escape", "esc"}):
            pyautogui.press("esc")
            return "Escape"

        if self._matches_phrase(text, {"enter", "press enter", "confirm"}):
            pyautogui.press("enter")
            return "Enter"

        if self._matches_phrase(text, {"delete", "press delete", "delete key"}):
            pyautogui.press("delete")
            return "Delete"

        if self._matches_phrase(text, {"backspace", "press backspace"}):
            pyautogui.press("backspace")
            return "Backspace"

        if self._matches_phrase(text, {"tab", "press tab", "tab key"}):
            pyautogui.press("tab")
            return "Tab"

        if self._matches_phrase(text, {"space", "press space", "space bar"}):
            pyautogui.press("space")
            return "Space"

        if self._matches_phrase(text, {"print screen", "print screen key", "prtsc"}):
            pyautogui.press("printscreen")
            return "Print Screen"

        return None

    def build_grammar_phrases(self):
        phrases = {
            "start camera",
            "stop camera",
            "switch to normal mode",
            "switch to air canvas mode",
            "switch to presentation mode",
            "change to normal mode",
            "change to air canvas mode",
            "change to presentation mode",
            "set mode to normal",
            "set mode to air canvas",
            "set mode to presentation",
            "normal mode",
            "air canvas mode",
            "presentation mode",
            "mode normal",
            "mode air canvas",
            "mode presentation",
            "volume up",
            "volume down",
            "increase volume",
            "decrease volume",
            "raise volume",
            "lower volume",
            "mute",
            "mute volume",
            "mute audio",
            "brightness up",
            "brightness down",
            "increase brightness",
            "decrease brightness",
            "raise brightness",
            "lower brightness",
            "close window", "close current window", "close this window",
            "minimize", "minimize window", "minimize current window",
            "maximize", "maximize window", "maximize current window",
            "new tab", "close tab", "next tab", "previous tab",
            "refresh", "reload", "go back", "go forward",
            "new window", "incognito", "full screen", "fullscreen",
            "zoom in", "zoom out", "reset zoom",
            "copy", "paste", "cut", "undo", "redo", "save", "select all",
            "scroll up", "scroll down",
            "screenshot", "lock screen", "show desktop", "task manager",
            "file explorer", "settings", "sleep",
            "play", "pause", "next song", "previous song", "stop music",
            "snap left", "snap right", "snap up", "snap down",
            "new desktop", "next desktop", "previous desktop", "task view",
            "clipboard", "emoji",
            "notepad", "calculator", "paint", "command prompt", "run",
            "shutdown", "restart", "cancel shutdown",
            "switch app", "previous app", "alt tab",
            "escape", "enter", "delete", "backspace", "tab", "space",
            "magnifier", "narrator", "print screen", "action center",
            "type", "write", "search for", "search", "find",
        }

        for alias in set(APP_ALIASES) | set(MISRECOGNITION_ALIASES) | {"custom app 1", "custom app 2"}:
            for verb in ("open", "launch", "start", "close", "quit", "exit"):
                phrases.add(f"{verb} {alias}")

        for browser in ("chrome", "edge"):
            phrases.add(f"open {browser} and search")
            phrases.add(f"launch {browser} and search")
            phrases.add(f"start {browser} and search")

        for key_name in KEY_ALIASES:
            phrases.add(f"press {key_name}")

        for value in range(0, 101):
            digit_text = str(value)
            word_text = _number_to_words(value)
            for prefix in ("set volume to", "volume"):
                phrases.add(f"{prefix} {digit_text}")
                phrases.add(f"{prefix} {word_text}")
                phrases.add(f"{prefix} {digit_text} percent")
                phrases.add(f"{prefix} {word_text} percent")
            for prefix in ("set brightness to", "brightness"):
                phrases.add(f"{prefix} {digit_text}")
                phrases.add(f"{prefix} {word_text}")
                phrases.add(f"{prefix} {digit_text} percent")
                phrases.add(f"{prefix} {word_text} percent")

        return sorted(phrases)

    def looks_like_command(self, transcript):
        text = self._normalize_text(transcript)
        if not text:
            return False

        if re.match(
            r"^(?:open|launch|start|close|quit|exit|press|type|write|search for|find|switch to|change to|set mode to)\b",
            text,
        ):
            return True

        tokens = set(text.split())
        return bool(tokens & COMMAND_HINTS)

    def _normalize_text(self, text):
        normalized = re.sub(r"\s+", " ", str(text).strip().lower())
        normalized = re.sub(r"[^\w\s.%:/\\-]", " ", normalized)
        normalized = re.sub(r"\s+", " ", normalized).strip()

        for filler in sorted(COMMAND_FILLERS, key=len, reverse=True):
            normalized = re.sub(rf"\b{re.escape(filler)}\b", " ", normalized)

        normalized = re.sub(r"\s+", " ", normalized).strip()

        for source, target in sorted(MISRECOGNITION_ALIASES.items(), key=lambda item: len(item[0]), reverse=True):
            normalized = re.sub(rf"\b{re.escape(source)}\b", target, normalized)

        return re.sub(r"\s+", " ", normalized).strip()

    def _matches_phrase(self, text, phrases):
        if text in phrases:
            return True
        for phrase in phrases:
            if re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text):
                return True
        return False

    def _extract_mode_label(self, text):
        mode_aliases = {
            "normal": "Normal",
            "normal mode": "Normal",
            "air canvas": "Air Canvas",
            "air canvas mode": "Air Canvas",
            "canvas": "Air Canvas",
            "canvas mode": "Air Canvas",
            "presentation": "Presentation",
            "presentation mode": "Presentation",
            "present": "Presentation",
            "present mode": "Presentation",
        }

        direct = mode_aliases.get(text)
        if direct:
            return direct

        match = re.search(
            r"^(?:switch to|change to|set mode to|mode|go to)\s+(.+?)$",
            text,
        )
        if not match:
            return None

        candidate = match.group(1).strip()
        return mode_aliases.get(candidate)

    def _best_alias_match(self, target):
        normalized = self._normalize_text(target)
        if not normalized:
            return None

        if normalized in APP_ALIASES:
            return normalized

        close = get_close_matches(normalized, APP_ALIASES.keys(), n=1, cutoff=0.72)
        if close:
            return close[0]

        best_alias = None
        best_score = 0.0
        for alias in APP_ALIASES:
            score = SequenceMatcher(None, normalized, alias).ratio()
            if normalized in alias or alias in normalized:
                score += 0.08
            if score > best_score:
                best_alias = alias
                best_score = score

        if best_score >= 0.70:
            return best_alias

        return None

    def _extract_level(self, text, label):
        digit_match = re.search(
            rf"(?:set )?{re.escape(label)}(?: to)? (\d{{1,3}})(?: percent)?",
            text,
        )
        if digit_match:
            return int(digit_match.group(1))

        tail_match = re.search(
            rf"^(?:set )?{re.escape(label)}(?: to)? (.+)$",
            text,
        )
        if not tail_match:
            return None

        candidate = tail_match.group(1).strip()
        if candidate.endswith(" percent"):
            candidate = candidate[: -len(" percent")].strip()
        return _words_to_number(candidate)

    def _resolve_app_spec(self, target):
        normalized = self._normalize_text(target)
        if normalized in {"custom app 1", "custom one"}:
            path = self.custom_apps.get("custom_app_1", "").strip()
            if path:
                return {"label": "Custom App 1", "launch": path, "processes": []}
        if normalized in {"custom app 2", "custom two"}:
            path = self.custom_apps.get("custom_app_2", "").strip()
            if path:
                return {"label": "Custom App 2", "launch": path, "processes": []}

        alias = self._best_alias_match(normalized)
        key = APP_ALIASES.get(alias) if alias else None
        if key:
            return APP_SPECS[key]
        return None

    def _open_target(self, target):
        spec = self._resolve_app_spec(target)
        if spec:
            if not self._launch_app_spec(spec):
                return None
            return spec["label"]

        raw_target = target.strip()
        if os.path.exists(raw_target):
            os.startfile(raw_target)
            return os.path.basename(raw_target)

        if raw_target.startswith(("http://", "https://")):
            os.startfile(raw_target)
            return raw_target

        if (
            " " in raw_target
            and not any(sep in raw_target for sep in ("\\", "/"))
            and not raw_target.lower().endswith((".exe", ".bat", ".cmd", ".lnk"))
        ):
            return None

        if not self._command_exists(raw_target):
            return None

        subprocess.Popen(
            ["cmd", "/c", "start", "", raw_target],
            shell=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return raw_target.title()

    def _launch_app_spec(self, spec, extra_args=None):
        launch_target = self._resolve_launch_target(spec)
        if not launch_target:
            return False

        extra_args = list(extra_args or [])
        launch_args = list(spec.get("launch_args", []))

        if os.path.exists(launch_target):
            if launch_args or extra_args:
                subprocess.Popen(
                    [launch_target, *launch_args, *extra_args],
                    shell=False,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            else:
                os.startfile(launch_target)
            return True

        if launch_target.endswith(":"):
            os.startfile(launch_target)
            return True

        subprocess.Popen(
            ["cmd", "/c", "start", "", launch_target, *extra_args],
            shell=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return True

    def _resolve_launch_target(self, spec):
        for candidate in spec.get("path_candidates", []):
            expanded = os.path.expandvars(candidate)
            if "*" in expanded:
                import glob

                matches = sorted(glob.glob(expanded), reverse=True)
                if matches:
                    return matches[0]
            elif os.path.exists(expanded):
                return expanded

        launch_target = spec.get("launch", "")
        if os.path.exists(launch_target) or launch_target.endswith(":"):
            return launch_target

        if launch_target and self._command_exists(launch_target):
            return launch_target

        return ""

    def _open_web_search(self, query, preferred_browser=None):
        query = str(query).strip()
        if not query:
            return False

        search_url = f"https://www.google.com/search?q={urllib.parse.quote_plus(query)}"
        if preferred_browser:
            spec = self._resolve_app_spec(preferred_browser)
            if spec and self._launch_app_spec(spec, extra_args=[search_url]):
                return True

        try:
            webbrowser.open(search_url, new=2)
            return True
        except Exception:
            return False

    def _close_target(self, target):
        spec = self._resolve_app_spec(target)
        if not spec:
            return None

        for process_name in spec.get("processes", []):
            subprocess.run(
                ["taskkill", "/IM", process_name, "/F"],
                check=False,
                capture_output=True,
                text=True,
            )
        return spec["label"]

    def _normalize_window_target(self, target):
        normalized = self._normalize_text(target)
        if not normalized:
            return ""
        skip_tokens = {"the", "app", "application", "window", "tab", "maximize", "minimize"}
        cleaned = [token for token in normalized.split() if token not in skip_tokens]
        return " ".join(cleaned).strip()

    def _activate_app_window(self, process_names):
        if not process_names:
            return False

        procs = sorted(
            {
                str(name).replace(".exe", "").strip().lower()
                for name in process_names
                if str(name).strip()
            }
        )
        if not procs:
            return False

        quoted_procs = ",".join([f'"{name}"' for name in procs])
        ps_script = (
            "[void][System.Reflection.Assembly]::LoadWithPartialName('Microsoft.VisualBasic'); "
            f"$targets = @({quoted_procs}); "
            "$p = Get-Process -ErrorAction SilentlyContinue | "
            "Where-Object { $targets -contains $_.Name.ToLower() -and $_.MainWindowHandle -ne 0 } | "
            "Sort-Object StartTime | Select-Object -Last 1; "
            "if ($p -and [Microsoft.VisualBasic.Interaction]::AppActivate($p.Id)) { Write-Output 'OK' } else { Write-Output 'NO' }"
        )
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                check=False,
                capture_output=True,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except Exception:
            return False

        return "OK" in (result.stdout or "").strip().upper()

    def _activate_window_by_title(self, title_hint):
        title_hint = str(title_hint or "").strip().lower()
        if not title_hint:
            return False
        escaped_title = title_hint.replace("'", "''")

        ps_script = (
            '$sig = @"\n'
            "using System;\n"
            "using System.Text;\n"
            "using System.Runtime.InteropServices;\n"
            "public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);\n"
            "public static class Win32 {\n"
            '  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);\n'
            '  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);\n'
            '  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);\n'
            '  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);\n'
            "}\n"
            '"@; '
            "Add-Type -TypeDefinition $sig -ErrorAction SilentlyContinue; "
            f"$needle = '{escaped_title}'; "
            "$best = [IntPtr]::Zero; "
            "$bestLen = 0; "
            "$null = [Win32]::EnumWindows({ param($h,$l) "
            "if (-not [Win32]::IsWindowVisible($h)) { return $true }; "
            "$sb = New-Object System.Text.StringBuilder 512; "
            "$len = [Win32]::GetWindowText($h, $sb, $sb.Capacity); "
            "if ($len -le 0) { return $true }; "
            "$title = $sb.ToString().ToLower(); "
            "if ($title -like ('*' + $needle + '*')) { "
            "  if ($len -gt $bestLen) { $script:best = $h; $script:bestLen = $len } "
            "} "
            "return $true }, [IntPtr]::Zero); "
            "if ($best -ne [IntPtr]::Zero -and [Win32]::SetForegroundWindow($best)) { Write-Output 'OK' } else { Write-Output 'NO' }"
        )
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                check=False,
                capture_output=True,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except Exception:
            return False
        return "OK" in (result.stdout or "").strip().upper()

    def _set_app_window_state(self, process_names, mode, title_hint=""):
        if mode not in {"minimize", "maximize"}:
            return False
        activated = self._activate_app_window(process_names)
        if not activated and title_hint:
            activated = self._activate_window_by_title(title_hint)
        if not activated:
            return False

        try:
            time.sleep(0.12)
            pyautogui.hotkey("alt", "space")
            time.sleep(0.05)
            pyautogui.press("n" if mode == "minimize" else "x")
            return True
        except Exception:
            return False

    def _minimize_app_window(self, target):
        """Minimize a specific app window by process match, then window-title fallback."""
        spec = self._resolve_app_spec(target)
        processes = spec.get("processes", []) if spec else []
        label = spec["label"] if spec else target.title()
        if not self._set_app_window_state(processes, "minimize", title_hint=target):
            return None
        return f"Minimized {label}"

    def _maximize_app_window(self, target):
        """Maximize a specific app window by process match, then window-title fallback."""
        spec = self._resolve_app_spec(target)
        processes = spec.get("processes", []) if spec else []
        label = spec["label"] if spec else target.title()
        if not self._set_app_window_state(processes, "maximize", title_hint=target):
            return None
        return f"Maximized {label}"

    def _command_exists(self, command_name):
        result = subprocess.run(
            ["where", command_name],
            check=False,
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return result.returncode == 0

    def _set_volume(self, percent):
        volume = self._get_endpoint_volume()
        if volume is not None:
            volume.SetMasterVolumeLevelScalar(percent / 100.0, None)
            return
        self._fallback_volume_step(percent)

    def _step_volume(self, delta_percent):
        volume = self._get_endpoint_volume()
        if volume is not None:
            current = volume.GetMasterVolumeLevelScalar()
            current = max(0.0, min(1.0, current + (delta_percent / 100.0)))
            volume.SetMasterVolumeLevelScalar(current, None)
            return
        self._fallback_volume_step(delta_percent, relative=True)

    def _toggle_mute(self):
        pyautogui.press("volumemute")

    def _get_endpoint_volume(self):
        """Get the Windows audio endpoint volume interface via pycaw."""
        try:
            from ctypes import POINTER, cast

            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            return cast(interface, POINTER(IAudioEndpointVolume))
        except Exception:
            return None

    def _fallback_volume_step(self, value, relative=False):
        presses = max(1, int(abs(value) // 2))
        key_name = "volumeup" if value >= 0 else "volumedown"

        if not relative:
            for _ in range(50):
                pyautogui.press("volumedown")
            for _ in range(max(0, min(50, int(value // 2)))):
                pyautogui.press("volumeup")
            return

        for _ in range(presses):
            pyautogui.press(key_name)

    def _set_brightness(self, percent):
        import screen_brightness_control as sbc

        sbc.set_brightness(int(percent), display=0)

    def _step_brightness(self, delta_percent):
        import screen_brightness_control as sbc

        current = sbc.get_brightness(display=0)
        if isinstance(current, list):
            current = current[0]
        sbc.set_brightness(max(0, min(100, int(current + delta_percent))), display=0)


class OfflineVoiceController:
    def __init__(
        self,
        processor,
        on_transcript=None,
        on_action=None,
        on_status=None,
        models_dir=None,
        model_name=DEFAULT_VOSK_MODEL,
        model_url=DEFAULT_VOSK_URL,
        auto_download=True,
        preferred_input_device=AUTO_INPUT_DEVICE,
    ):
        self.processor = processor
        self.on_transcript = on_transcript
        self.on_action = on_action
        self.on_status = on_status
        self.models_dir = models_dir or os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "models",
        )
        self.model_name = model_name
        self.model_url = model_url
        self.auto_download = auto_download
        self.preferred_input_device = str(preferred_input_device or AUTO_INPUT_DEVICE)
        self._thread = None
        self._stop_event = threading.Event()
        self._last_command = ""
        self._last_command_at = 0.0
        self._selected_device = None

    def start(self):
        if self.is_running():
            return True

        if sd is None:
            self._notify_status(
                "Voice control needs 'sounddevice'. Install requirements first."
            )
            return False

        if not VOICE_CONTROL_AVAILABLE and not WHISPER_AVAILABLE:
            self._notify_status(
                "Voice control needs 'faster-whisper' or 'vosk'. Install requirements first."
            )
            return False

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    def is_running(self):
        return bool(self._thread and self._thread.is_alive())

    def set_preferred_input_device(self, preferred_input_device):
        self.preferred_input_device = str(preferred_input_device or AUTO_INPUT_DEVICE)

    def _notify_status(self, message):
        if self.on_status:
            self.on_status(message)

    def _notify_transcript(self, transcript):
        if self.on_transcript:
            self.on_transcript(transcript)

    def _notify_action(self, transcript, action):
        if self.on_action:
            self.on_action(transcript, action)

    def _ensure_model_path(self):
        model_path = os.path.join(self.models_dir, self.model_name)
        if os.path.isdir(model_path):
            return model_path

        if not self.auto_download:
            return None

        os.makedirs(self.models_dir, exist_ok=True)
        zip_path = os.path.join(self.models_dir, f"{self.model_name}.zip")

        self._notify_status("Downloading offline voice model...")
        try:
            urllib.request.urlretrieve(self.model_url, zip_path)
            self._notify_status("Extracting offline voice model...")
            with zipfile.ZipFile(zip_path, "r") as archive:
                archive.extractall(self.models_dir)
        finally:
            if os.path.exists(zip_path):
                try:
                    os.remove(zip_path)
                except OSError:
                    pass

        return model_path if os.path.isdir(model_path) else None

    @staticmethod
    def _whisper_model_is_cached():
        """Check if the Whisper model is already downloaded locally (no network needed).

        Checks 3 locations in order:
          1. Bundled models/whisper/ folder inside the project (portable)
          2. HUGGINGFACE_HUB_CACHE env var (set by us at startup)
          3. Default HuggingFace cache (~/.cache/huggingface/hub)

        IMPORTANT: Do NOT use huggingface_hub.constants.HUGGINGFACE_HUB_CACHE —
        that value is cached at import time, BEFORE our env var is set.
        """
        if not WHISPER_AVAILABLE:
            return False

        # Folder name uses exact model name — keep the dot, NOT dash
        # e.g. "models--Systran--faster-whisper-small.en"  ← correct
        #      "models--Systran--faster-whisper-small-en"  ← WRONG
        folder_name = f"models--Systran--faster-whisper-{WHISPER_MODEL_SIZE}"

        def _has_model_bin(cache_root):
            model_dir = os.path.join(cache_root, folder_name)
            snaps = os.path.join(model_dir, "snapshots")
            if not os.path.isdir(snaps):
                return False
            for snap in os.listdir(snaps):
                if os.path.isfile(os.path.join(snaps, snap, "model.bin")):
                    return True
            return False

        try:
            # 1. Bundled local path
            local = os.path.join(_PROJECT_ROOT, "models", "whisper")
            if _has_model_bin(local):
                return True

            # 2. Env var (read from os.environ at call-time, not import-time)
            env_cache = os.environ.get("HUGGINGFACE_HUB_CACHE", "")
            if env_cache and _has_model_bin(env_cache):
                return True

            # 3. Default HuggingFace cache location
            default = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")
            if _has_model_bin(default):
                return True

        except Exception:
            pass

        return False

    def _run(self):
        """Main voice control loop. Tries Whisper first (if cached), falls back to Vosk."""
        if WHISPER_AVAILABLE and sd is not None:
            if self._whisper_model_is_cached():
                try:
                    self._run_whisper()
                    return
                except Exception as exc:
                    self._notify_status(f"Whisper failed ({exc}), trying Vosk...")
            else:
                # Whisper model not locally cached — skip network download, use Vosk
                self._notify_status("Whisper model not cached locally, using Vosk offline...")

        if VOICE_CONTROL_AVAILABLE:
            try:
                self._run_vosk()
                return
            except Exception as exc:
                self._notify_status(f"Voice control error: {exc}")
        else:
            self._notify_status("No voice backend available. Install vosk or faster-whisper.")

    def _run_whisper(self):
        """Whisper-based voice control with energy VAD.
        
        Flow: record audio → detect speech via energy → transcribe with Whisper → execute.
        Much more accurate than Vosk for natural commands.
        """
        import numpy as np

        size_label = {"tiny.en": "~75MB", "small.en": "~460MB", "base.en": "~145MB"}.get(WHISPER_MODEL_SIZE, "")
        self._notify_status(f"Loading Whisper {WHISPER_MODEL_SIZE} ({size_label}) — first run downloads model...")

        # Load model — try cache first to avoid HuggingFace connection issues
        try:
            model = WhisperModel(
                WHISPER_MODEL_SIZE,
                device="cpu",
                compute_type="int8",
                local_files_only=True,
                num_workers=1,
                cpu_threads=2,
            )
            self._notify_status(f"Whisper ready from cache ({WHISPER_MODEL_SIZE}).")
        except Exception:
            # Not cached yet — download from HuggingFace
            self._notify_status(f"Downloading Whisper {WHISPER_MODEL_SIZE} (~75MB)...")
            model = WhisperModel(
                WHISPER_MODEL_SIZE,
                device="cpu",
                compute_type="int8",
                num_workers=1,
                cpu_threads=2,
            )
            self._notify_status(f"Whisper ready ({WHISPER_MODEL_SIZE}).")

        device_index, device_info = self._pick_input_device()
        self._selected_device = device_info
        device_name = _clean_device_name(device_info.get("name", "Default Microphone"))
        self._notify_status(f"Whisper listening on {device_name}...")

        audio_buffer = []
        is_speaking = False
        silence_start = None
        speech_start = None

        audio_queue = queue.Queue(maxsize=VOICE_QUEUE_MAXSIZE * 2)

        def audio_callback(indata, frames, time_info, status):
            if status:
                pass  # ignore minor status warnings
            try:
                audio_queue.put_nowait(indata.copy())
            except queue.Full:
                try:
                    audio_queue.get_nowait()
                except queue.Empty:
                    pass
                try:
                    audio_queue.put_nowait(indata.copy())
                except queue.Full:
                    pass

        blocksize = int(VOICE_SAMPLE_RATE * 0.1)  # 100ms chunks for smooth VAD

        with sd.InputStream(
            device=device_index,
            samplerate=VOICE_SAMPLE_RATE,
            blocksize=blocksize,
            dtype="float32",
            channels=1,
            callback=audio_callback,
        ):
            while not self._stop_event.is_set():
                try:
                    chunk = audio_queue.get(timeout=0.2)
                except queue.Empty:
                    continue

                # Calculate RMS energy for voice activity detection
                rms = float(np.sqrt(np.mean(chunk ** 2)))
                now = time.monotonic()

                if rms > WHISPER_VAD_THRESHOLD:
                    if not is_speaking:
                        is_speaking = True
                        speech_start = now
                        audio_buffer = []
                    silence_start = None
                    audio_buffer.append(chunk)
                elif is_speaking:
                    audio_buffer.append(chunk)  # keep recording during brief pauses
                    if silence_start is None:
                        silence_start = now
                    elif now - silence_start >= WHISPER_SILENCE_DURATION:
                        # Speech segment complete — transcribe
                        speech_duration = now - speech_start if speech_start else 0
                        is_speaking = False
                        silence_start = None

                        if speech_duration < WHISPER_MIN_SPEECH_DURATION:
                            audio_buffer = []
                            continue

                        # Concatenate audio and transcribe
                        try:
                            audio_data = np.concatenate(audio_buffer, axis=0).flatten()
                            audio_buffer = []

                            segments, _ = model.transcribe(
                                audio_data,
                                beam_size=WHISPER_BEAM_SIZE,
                                language="en",
                                vad_filter=True,
                                without_timestamps=True,
                            )

                            transcript = " ".join(
                                seg.text.strip() for seg in segments
                            ).strip()

                            if transcript and len(transcript) > 1:
                                # Filter out whisper hallucinations
                                lower = transcript.lower()
                                if lower in ("", "you", "the", "a", "i", ".", "...", "thank you",
                                              "thanks for watching", "bye", "thank you for watching"):
                                    continue
                                self._notify_transcript(transcript)
                                self._process_transcript(transcript)
                        except Exception:
                            pass  # skip failed transcriptions silently

                # Safety: cap recording length
                if is_speaking and speech_start and (now - speech_start) > WHISPER_MAX_SPEECH_DURATION:
                    is_speaking = False
                    silence_start = None
                    audio_buffer = []

    def _run_vosk(self):
        """Vosk-based streaming voice control (fallback)."""
        try:
            model_path = self._ensure_model_path()
            if not model_path:
                self._notify_status("Offline voice model not found.")
                return

            model = VoskModel(model_path)
            grammar_phrases = self.processor.build_grammar_phrases()
            audio_queue = queue.Queue(maxsize=VOICE_QUEUE_MAXSIZE)

            def audio_callback(indata, frames, time_info, status):
                if status:
                    self._notify_status(f"Voice audio status: {status}")
                audio_bytes = bytes(indata)
                try:
                    audio_queue.put_nowait(audio_bytes)
                except queue.Full:
                    try:
                        audio_queue.get_nowait()
                    except queue.Empty:
                        pass
                    try:
                        audio_queue.put_nowait(audio_bytes)
                    except queue.Full:
                        pass

            device_index, device_info = self._pick_input_device()
            self._selected_device = device_info
            default_samplerate = int(device_info.get("default_samplerate") or VOICE_SAMPLE_RATE)
            samplerates = [VOICE_SAMPLE_RATE]
            if default_samplerate not in samplerates:
                samplerates.append(default_samplerate)

            last_error = None
            for samplerate in samplerates:
                try:
                    grammar_recognizer = KaldiRecognizer(
                        model,
                        samplerate,
                        json.dumps(grammar_phrases),
                    )
                    free_recognizer = KaldiRecognizer(model, samplerate)
                    with sd.RawInputStream(
                        device=device_index,
                        samplerate=samplerate,
                        blocksize=VOICE_BLOCKSIZE,
                        dtype="int16",
                        channels=1,
                        callback=audio_callback,
                    ):
                        device_name = _clean_device_name(
                            device_info.get("name", "Default Microphone")
                        )
                        self._notify_status(f"Voice control listening on {device_name}...")
                        while not self._stop_event.is_set():
                            try:
                                audio_chunk = audio_queue.get(timeout=0.25)
                            except queue.Empty:
                                continue

                            grammar_text = ""
                            free_text = ""

                            if grammar_recognizer.AcceptWaveform(audio_chunk):
                                payload = json.loads(grammar_recognizer.Result())
                                grammar_text = payload.get("text", "").strip()

                            if free_recognizer.AcceptWaveform(audio_chunk):
                                payload = json.loads(free_recognizer.Result())
                                free_text = payload.get("text", "").strip()

                            handled = False
                            if grammar_text:
                                handled = self._process_transcript(grammar_text)
                            if free_text and (not handled or self._normalize_for_dedupe(free_text) != self._normalize_for_dedupe(grammar_text)):
                                self._process_transcript(free_text)
                    return
                except Exception as exc:
                    last_error = exc
                    if self._stop_event.is_set():
                        return

            if last_error:
                raise last_error
        except Exception as exc:
            self._notify_status(f"Voice control error: {exc}")

    def _normalize_for_dedupe(self, transcript):
        try:
            return self.processor._normalize_text(transcript)
        except Exception:
            return str(transcript).strip().lower()

    def _pick_input_device(self):
        return pick_input_device(self.preferred_input_device)

    def _process_transcript(self, transcript):
        normalized = self._normalize_for_dedupe(transcript)
        if not normalized:
            return False

        now = time.monotonic()
        if (
            normalized == self._last_command
            and now - self._last_command_at < VOICE_DEDUP_SECONDS
        ):
            return False

        self._last_command = normalized
        self._last_command_at = now
        try:
            action = self.processor.execute(transcript)
        except Exception as exc:
            self._notify_status(f"Voice command failed: {exc}")
            return False

        if action:
            self._notify_action(transcript, action)
            return True
        return False


def _words_to_number(text):
    tokens = [token for token in str(text).replace("-", " ").split() if token]
    if not tokens:
        return None

    total = 0
    current = 0
    used = False
    for token in tokens:
        if token == "and":
            continue
        if token == "hundred":
            if current == 0:
                current = 1
            current *= 100
            used = True
            continue
        value = NUMBER_WORDS.get(token)
        if value is None:
            return None
        current += value
        used = True

    total += current
    if not used or total < 0 or total > 100:
        return None
    return total


def _number_to_words(value):
    value = int(value)
    if value < 20:
        reverse = {number: word for word, number in NUMBER_WORDS.items() if number < 20}
        return reverse[value]
    if value == 100:
        return "one hundred"

    tens_lookup = {
        20: "twenty",
        30: "thirty",
        40: "forty",
        50: "fifty",
        60: "sixty",
        70: "seventy",
        80: "eighty",
        90: "ninety",
    }
    ones_lookup = {number: word for word, number in NUMBER_WORDS.items() if 0 < number < 10}
    tens_value = (value // 10) * 10
    ones_value = value % 10
    if ones_value == 0:
        return tens_lookup[tens_value]
    return f"{tens_lookup[tens_value]} {ones_lookup[ones_value]}"

"""
Persistent action and canvas settings for VirtualMouse.
"""

import json
import os

from utils.config import Gesture

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETTINGS_FILE = os.path.join(PROJECT_ROOT, "settings.json")

GESTURE_ORDER = [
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

GESTURE_LABELS = {
    Gesture.THUMB.name: "Thumb Only",
    Gesture.THUMB_PINKY.name: "Thumb + Pinky",
    Gesture.THUMB_RING.name: "Thumb + Ring",
    Gesture.THUMB_RING_PINKY.name: "Thumb + Ring + Pinky",
    Gesture.OK_SIGN.name: "OK Sign",
    Gesture.FOUR_UP.name: "Four Fingers",
    Gesture.THREE_UP.name: "Three Up",
    Gesture.THUMB_INDEX_L.name: "Thumb + Index L",
    Gesture.THREE_MID.name: "Thumb + Three",
    Gesture.THREE_LAST.name: "Last Three Fingers",
    Gesture.THUMB_MIDDLE.name: "Thumb + Middle",
    Gesture.INDEX_PINKY.name: "Index + Pinky",
    Gesture.PINKY.name: "Pinky Only",
    Gesture.RING.name: "Ring Only",
}

ACTION_DEFINITIONS = {
    "none": "No Action",
    "show_desktop": "Show Desktop",
    "task_view": "Task View",
    "switch_app": "Switch App",
    "switch_tab": "Next Tab",
    "previous_tab": "Previous Tab",
    "close_tab": "Close Tab",
    "new_tab": "New Tab",
    "new_window": "New Window",
    "reopen_tab": "Reopen Tab",
    "copy": "Copy",
    "paste": "Paste",
    "cut": "Cut",
    "undo": "Undo",
    "redo": "Redo",
    "save": "Save",
    "save_as": "Save As",
    "print": "Print",
    "select_all": "Select All",
    "refresh": "Refresh",
    "find": "Find",
    "downloads": "Downloads",
    "history": "History",
    "browser_back": "Browser Back",
    "browser_forward": "Browser Forward",
    "browser_home": "Browser Home",
    "developer_tools": "Developer Tools",
    "file_explorer": "Open Explorer",
    "run_dialog": "Run Dialog",
    "emoji_panel": "Emoji Panel",
    "search": "Windows Search",
    "open_settings": "Windows Settings",
    "quick_settings": "Quick Settings",
    "notifications": "Notifications",
    "clipboard_history": "Clipboard History",
    "screenshot_saved": "Save Screenshot",
    "snipping_tool": "Screen Snip",
    "play_pause": "Play/Pause",
    "next_track": "Next Track",
    "prev_track": "Previous Track",
    "mute": "Mute Audio",
    "launch_mail": "Open Mail",
    "maximize_window": "Maximize Window",
    "minimize_window": "Minimize Window",
    "snap_left": "Snap Left",
    "snap_right": "Snap Right",
    "zoom_in": "Zoom In",
    "zoom_out": "Zoom Out",
    "zoom_reset": "Zoom Reset",
    "fullscreen": "Fullscreen",
    "escape": "Escape",
    "enter": "Enter",
    "home": "Home",
    "end": "End",
    "page_up": "Page Up",
    "page_down": "Page Down",
    "lock_pc": "Lock PC",
    "task_manager": "Task Manager",
    "close_window": "Close Window",
    "rename": "Rename",
    "new_desktop": "New Desktop",
    "close_desktop": "Close Desktop",
    "desktop_left": "Desktop Left",
    "desktop_right": "Desktop Right",
    "screenshot_full": "Full Screenshot",
    "context_menu": "Context Menu",
    "custom_app_1": "Launch Custom App 1",
    "custom_app_2": "Launch Custom App 2",
}

DEFAULT_ACTION_BINDINGS = {
    Gesture.THUMB.name: "task_view",
    Gesture.THUMB_PINKY.name: "show_desktop",
    Gesture.THUMB_RING.name: "new_tab",
    Gesture.THUMB_RING_PINKY.name: "mute",
    Gesture.OK_SIGN.name: "open_settings",
    Gesture.FOUR_UP.name: "switch_app",
    Gesture.THREE_UP.name: "switch_tab",
    Gesture.THUMB_INDEX_L.name: "close_tab",
    Gesture.THREE_MID.name: "copy",
    Gesture.THREE_LAST.name: "paste",
    Gesture.THUMB_MIDDLE.name: "screenshot_saved",
    Gesture.INDEX_PINKY.name: "play_pause",
    Gesture.PINKY.name: "minimize_window",
    Gesture.RING.name: "maximize_window",
}

CANVAS_COLORS = {
    # All values are BGR (OpenCV format), not RGB
    "Neon Cyan": (255, 255, 0),       # BGR → cyan
    "Signal Green": (0, 255, 0),      # BGR → green
    "Sunset Orange": (0, 140, 255),   # BGR → orange
    "Hot Pink": (180, 105, 255),      # BGR → pink
    "Royal Blue": (255, 120, 0),      # BGR → blue
    "Clean White": (255, 255, 255),   # BGR → white
}

DEFAULT_CANVAS_SETTINGS = {
    "color_name": "Neon Cyan",
    "thickness": 4,
}


def _default_settings():
    return {
        "action_bindings": DEFAULT_ACTION_BINDINGS.copy(),
        "canvas": DEFAULT_CANVAS_SETTINGS.copy(),
        "custom_apps": {
            "custom_app_1": "",
            "custom_app_2": "",
        },
        "voice": {
            "announcer_enabled": True,
            "control_enabled": False,
            "input_device": "auto",
        },
    }


def load_settings():
    settings = _default_settings()
    if not os.path.exists(SETTINGS_FILE):
        return settings

    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as handle:
            stored = json.load(handle)
    except Exception:
        return settings

    stored_bindings = stored.get("action_bindings", {})
    stored_canvas = stored.get("canvas", {})
    stored_custom_apps = stored.get("custom_apps", {})
    stored_voice = stored.get("voice", {})

    for gesture_name, action_id in stored_bindings.items():
        if gesture_name in GESTURE_LABELS and action_id in ACTION_DEFINITIONS:
            settings["action_bindings"][gesture_name] = action_id

    if stored_canvas.get("color_name") in CANVAS_COLORS:
        settings["canvas"]["color_name"] = stored_canvas["color_name"]

    try:
        thickness = int(stored_canvas.get("thickness", settings["canvas"]["thickness"]))
        settings["canvas"]["thickness"] = max(1, min(12, thickness))
    except Exception:
        pass

    for slot in ("custom_app_1", "custom_app_2"):
        path = stored_custom_apps.get(slot, "")
        if isinstance(path, str):
            settings["custom_apps"][slot] = path

    for key in ("announcer_enabled", "control_enabled"):
        value = stored_voice.get(key)
        if isinstance(value, bool):
            settings["voice"][key] = value
    input_device = stored_voice.get("input_device")
    if isinstance(input_device, str) and input_device.strip():
        settings["voice"]["input_device"] = input_device.strip()

    return settings


def save_settings(settings):
    payload = _default_settings()
    payload["action_bindings"].update(settings.get("action_bindings", {}))
    payload["canvas"].update(settings.get("canvas", {}))
    stored_custom_apps = settings.get("custom_apps", {})
    for slot in ("custom_app_1", "custom_app_2"):
        path = stored_custom_apps.get(slot, "")
        if isinstance(path, str):
            payload["custom_apps"][slot] = path
    stored_voice = settings.get("voice", {})
    for key in ("announcer_enabled", "control_enabled"):
        value = stored_voice.get(key)
        if isinstance(value, bool):
            payload["voice"][key] = value
    input_device = stored_voice.get("input_device")
    if isinstance(input_device, str) and input_device.strip():
        payload["voice"]["input_device"] = input_device.strip()
    with open(SETTINGS_FILE, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)

"""
Keyboard Actions Module
Maps gesture-triggered actions to Windows shortcuts and media commands.
"""

import datetime
import os
import subprocess

import pyautogui

from utils.action_config import ACTION_DEFINITIONS, DEFAULT_ACTION_BINDINGS

SCREENSHOT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "screenshots")
os.makedirs(SCREENSHOT_DIR, exist_ok=True)

# ─── Action Dispatch Table ───
# Maps action_id → callable(controller) that executes the shortcut.
# This replaces the massive if/elif chain for clarity and speed.
def _hotkey(*keys):
    """Return a no-arg callable that presses the given hotkey."""
    def action(_ctrl):
        pyautogui.hotkey(*keys)
    return action

def _press(key):
    """Return a no-arg callable that presses a single key."""
    def action(_ctrl):
        pyautogui.press(key)
    return action

ACTION_DISPATCH = {
    "show_desktop":      _hotkey("win", "d"),
    "task_view":         _hotkey("win", "tab"),
    "switch_app":        _hotkey("alt", "tab"),
    "switch_tab":        _hotkey("ctrl", "tab"),
    "previous_tab":      _hotkey("ctrl", "shift", "tab"),
    "close_tab":         _hotkey("ctrl", "w"),
    "new_tab":           _hotkey("ctrl", "t"),
    "new_window":        _hotkey("ctrl", "n"),
    "reopen_tab":        _hotkey("ctrl", "shift", "t"),
    "copy":              _hotkey("ctrl", "c"),
    "paste":             _hotkey("ctrl", "v"),
    "cut":               _hotkey("ctrl", "x"),
    "undo":              _hotkey("ctrl", "z"),
    "redo":              _hotkey("ctrl", "y"),
    "save":              _hotkey("ctrl", "s"),
    "save_as":           _hotkey("ctrl", "shift", "s"),
    "print":             _hotkey("ctrl", "p"),
    "select_all":        _hotkey("ctrl", "a"),
    "refresh":           _hotkey("ctrl", "r"),
    "find":              _hotkey("ctrl", "f"),
    "downloads":         _hotkey("ctrl", "j"),
    "history":           _hotkey("ctrl", "h"),
    "browser_back":      _press("browserback"),
    "browser_forward":   _press("browserforward"),
    "browser_home":      _hotkey("alt", "home"),
    "developer_tools":   _press("f12"),
    "file_explorer":     _hotkey("win", "e"),
    "run_dialog":        _hotkey("win", "r"),
    "emoji_panel":       _hotkey("win", "."),
    "search":            _hotkey("win", "s"),
    "open_settings":     _hotkey("win", "i"),
    "quick_settings":    _hotkey("win", "a"),
    "notifications":     _hotkey("win", "n"),
    "clipboard_history": _hotkey("win", "v"),
    "snipping_tool":     _hotkey("win", "shift", "s"),
    "play_pause":        _press("playpause"),
    "next_track":        _press("nexttrack"),
    "prev_track":        _press("prevtrack"),
    "mute":              _press("volumemute"),
    "launch_mail":       _press("launchmail"),
    "maximize_window":   _hotkey("win", "up"),
    "minimize_window":   _hotkey("win", "down"),
    "snap_left":         _hotkey("win", "left"),
    "snap_right":        _hotkey("win", "right"),
    "zoom_in":           _hotkey("ctrl", "+"),
    "zoom_out":          _hotkey("ctrl", "-"),
    "zoom_reset":        _hotkey("ctrl", "0"),
    "fullscreen":        _press("f11"),
    "escape":            _press("esc"),
    "enter":             _press("enter"),
    "home":              _press("home"),
    "end":               _press("end"),
    "page_up":           _press("pgup"),
    "page_down":         _press("pgdn"),
    "lock_pc":           _hotkey("win", "l"),
    "task_manager":      _hotkey("ctrl", "shift", "esc"),
    "close_window":      _hotkey("alt", "f4"),
    "rename":            _press("f2"),
    "new_desktop":       _hotkey("win", "ctrl", "d"),
    "close_desktop":     _hotkey("win", "ctrl", "f4"),
    "desktop_left":      _hotkey("win", "ctrl", "left"),
    "desktop_right":     _hotkey("win", "ctrl", "right"),
    "screenshot_full":   _press("printscreen"),
    "context_menu":      _hotkey("shift", "f10"),
}



class KeyboardController:
    """Executes keyboard shortcuts triggered by hand gestures."""

    def __init__(self):
        self._cooldowns = {}
        self._cooldown_frames = 20
        self.action_bindings = DEFAULT_ACTION_BINDINGS.copy()
        self.custom_apps = {
            "custom_app_1": "",
            "custom_app_2": "",
        }

    def set_action_bindings(self, bindings):
        self.action_bindings = DEFAULT_ACTION_BINDINGS.copy()
        for gesture_name, action_id in bindings.items():
            if action_id in ACTION_DEFINITIONS:
                self.action_bindings[gesture_name] = action_id

    def get_action_bindings(self):
        return self.action_bindings.copy()

    def set_custom_apps(self, custom_apps):
        for slot in ("custom_app_1", "custom_app_2"):
            value = custom_apps.get(slot, "")
            self.custom_apps[slot] = value if isinstance(value, str) else ""

    def _can_execute(self, gesture):
        return self._cooldowns.get(gesture, 0) <= 0

    def _set_cooldown(self, gesture):
        self._cooldowns[gesture] = self._cooldown_frames

    def tick_cooldowns(self):
        for gesture, remaining in list(self._cooldowns.items()):
            if remaining > 0:
                self._cooldowns[gesture] = remaining - 1

    def handle_shortcut(self, gesture):
        if not self._can_execute(gesture):
            return None

        action_id = self.action_bindings.get(gesture.name, "none")
        try:
            action_name = self._execute_action(action_id)
        except Exception as exc:
            print(f"Shortcut action failed for {action_id}: {exc}")
            return None
        if action_name:
            self._set_cooldown(gesture)
        return action_name

    def _execute_action(self, action_id):
        if action_id == "none":
            return None

        # Fast dispatch for standard shortcuts
        dispatch_fn = ACTION_DISPATCH.get(action_id)
        if dispatch_fn is not None:
            dispatch_fn(self)
            return ACTION_DEFINITIONS.get(action_id, action_id)

        # Special-case actions that need controller state
        if action_id == "screenshot_saved":
            self._take_screenshot()
            return ACTION_DEFINITIONS.get(action_id, action_id)

        if action_id in {"custom_app_1", "custom_app_2"}:
            app_path = self.custom_apps.get(action_id, "").strip()
            if not app_path:
                return None
            self._launch_custom_app(app_path)
            return ACTION_DEFINITIONS.get(action_id, action_id)

        return None

    def _take_screenshot(self):
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        filename = f"screenshot_{timestamp}.png"
        filepath = os.path.join(SCREENSHOT_DIR, filename)
        pyautogui.screenshot(filepath)
        print(f"Screenshot saved: {filepath}")

    def _launch_custom_app(self, app_path):
        if not os.path.exists(app_path):
            raise FileNotFoundError(app_path)
        try:
            os.startfile(app_path)
        except AttributeError:
            subprocess.Popen([app_path], shell=False)

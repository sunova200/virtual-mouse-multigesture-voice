"""
Dashboard Module
CustomTkinter-based GUI for controlling the Virtual Mouse.
"""

import threading

import customtkinter as ctk

from utils.action_config import (
    ACTION_DEFINITIONS,
    CANVAS_COLORS,
    DEFAULT_ACTION_BINDINGS,
    DEFAULT_CANVAS_SETTINGS,
    GESTURE_LABELS,
    GESTURE_ORDER,
)
from ui.gesture_preview import GesturePreview


class Dashboard:
    """Control dashboard for the VirtualMouse application."""

    def __init__(
        self,
        on_start=None,
        on_stop=None,
        on_close_app=None,
        on_mode_change=None,
        on_pin_camera_change=None,
        on_advanced_change=None,
        on_voice_announcer_change=None,
        on_voice_control_change=None,
        on_voice_input_change=None,
        on_refresh_voice_inputs=None,
        on_action_bindings_change=None,
        on_custom_apps_change=None,
        on_canvas_settings_change=None,
        initial_action_bindings=None,
        initial_canvas_settings=None,
        initial_custom_apps=None,
        initial_voice_announcer_enabled=True,
        initial_voice_control_enabled=False,
        initial_voice_input_options=None,
        initial_voice_input_value="auto",
    ):
        self.on_start = on_start
        self.on_stop = on_stop
        self.on_close_app = on_close_app
        self.on_mode_change = on_mode_change
        self.on_pin_camera_change = on_pin_camera_change
        self.on_advanced_change = on_advanced_change
        self.on_voice_announcer_change = on_voice_announcer_change
        self.on_voice_control_change = on_voice_control_change
        self.on_voice_input_change = on_voice_input_change
        self.on_refresh_voice_inputs = on_refresh_voice_inputs
        self.on_action_bindings_change = on_action_bindings_change
        self.on_custom_apps_change = on_custom_apps_change
        self.on_canvas_settings_change = on_canvas_settings_change

        self.running = False
        self.action_bindings = DEFAULT_ACTION_BINDINGS.copy()
        self.canvas_settings = DEFAULT_CANVAS_SETTINGS.copy()
        if initial_action_bindings:
            self.action_bindings.update(initial_action_bindings)
        if initial_canvas_settings:
            self.canvas_settings.update(initial_canvas_settings)
        self.custom_apps = {
            "custom_app_1": "",
            "custom_app_2": "",
        }
        if initial_custom_apps:
            self.custom_apps.update(initial_custom_apps)

        self.action_id_to_label = ACTION_DEFINITIONS.copy()
        self.action_label_to_id = {label: action_id for action_id, label in ACTION_DEFINITIONS.items()}
        self.action_values = list(self.action_label_to_id.keys())

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.root = ctk.CTk()
        self.root.title("VirtualMouse")
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        # Compact sidebar-style layout — stays out of the way
        self.window_w = min(max(int(screen_w * 0.23), 420), 480)
        self.window_h = min(max(int(screen_h * 0.62), 620), 700)
        x_pos = (screen_w - self.window_w) // 2
        y_pos = (screen_h - self.window_h) // 2
        self.root.geometry(f"{self.window_w}x{self.window_h}+{x_pos}+{y_pos}")
        self.root.minsize(400, 580)
        self.root.resizable(True, True)

        self.gesture_font = ctk.CTkFont("Bahnschrift", 24, "bold")
        self.action_font = ctk.CTkFont("Bahnschrift", 12)

        self._binding_vars = {}
        self.initial_voice_announcer_enabled = bool(initial_voice_announcer_enabled)
        self.initial_voice_control_enabled = bool(initial_voice_control_enabled)
        self.initial_voice_input_options = initial_voice_input_options or [
            {"label": "Auto (System Default)", "value": "auto"}
        ]
        self.initial_voice_input_value = str(initial_voice_input_value or "auto")
        self.voice_input_value_to_label = {}
        self.voice_input_label_to_value = {}
        self._build_ui()
        self.root.bind("<Configure>", self._on_window_resize)

    def _build_ui(self):
        self.root.configure(fg_color="#07111f")

        header = ctk.CTkFrame(self.root, corner_radius=0, fg_color="#0d1b33")
        header.pack(fill="x", pady=(0, 6))

        title_row = ctk.CTkFrame(header, fg_color="transparent")
        title_row.pack(pady=(10, 1))
        ctk.CTkLabel(
            title_row,
            text="🖐️",
            font=ctk.CTkFont(size=22),
        ).pack(side="left", padx=(0, 6))
        ctk.CTkLabel(
            title_row,
            text="VirtualMouse",
            font=ctk.CTkFont("Bahnschrift", 22, "bold"),
            text_color="#79f0ff",
        ).pack(side="left")

        ctk.CTkLabel(
            header,
            text="Hand gesture control for Windows",
            font=ctk.CTkFont("Bahnschrift", 11),
            text_color="#8fa3c1",
        ).pack(pady=(0, 10))

        status_row = ctk.CTkFrame(self.root, corner_radius=12, fg_color="#0f1d34")
        status_row.pack(fill="x", padx=12, pady=(0, 6))

        self.status_label = ctk.CTkLabel(
            status_row,
            text="STOPPED",
            font=ctk.CTkFont("Bahnschrift", 15, "bold"),
            text_color="#ff6b6b",
        )
        self.status_label.pack(side="left", padx=12, pady=10)

        self.status_detail_label = ctk.CTkLabel(
            status_row,
            text="Ready",
            font=ctk.CTkFont("Bahnschrift", 10),
            text_color="#8fa3c1",
        )
        self.status_detail_label.pack(side="left", padx=(0, 4), pady=10)

        self.start_btn = ctk.CTkButton(
            status_row,
            text="▶ Start",
            width=80,
            height=30,
            fg_color="#00b86b",
            hover_color="#00995a",
            font=ctk.CTkFont("Bahnschrift", 12),
            command=self._on_start,
        )
        self.start_btn.pack(side="right", padx=(4, 12), pady=8)

        self.stop_btn = ctk.CTkButton(
            status_row,
            text="■ Stop",
            width=66,
            height=30,
            fg_color="#f43f5e",
            hover_color="#d92c4c",
            font=ctk.CTkFont("Bahnschrift", 12),
            state="disabled",
            command=self._on_stop,
        )
        self.stop_btn.pack(side="right", padx=(0, 0), pady=8)

        self.tabs = ctk.CTkTabview(
            self.root,
            width=self.window_w - 24,
            height=self.window_h - 140,
            segmented_button_fg_color="#122746",
            segmented_button_selected_color="#1f5fbf",
            segmented_button_selected_hover_color="#2759a5",
        )
        self.tabs.pack(fill="both", expand=True, padx=12, pady=(0, 4))

        self.tabs.add("Overview")
        self.tabs.add("Shortcuts")
        self.tabs.add("Canvas")

        self._build_overview_tab()
        self._build_shortcuts_tab()
        self._build_canvas_tab()

        footer = ctk.CTkLabel(
            self.root,
            text="Mumbai University • B.E. Comp Eng • Major Project 2026",
            font=ctk.CTkFont("Bahnschrift", 10),
            text_color="#4a5a72",
        )
        footer.pack(pady=(2, 6))

        self._on_advanced_toggle()
        self._emit_action_bindings_change()
        self._emit_custom_apps_change()
        self._emit_canvas_settings_change()

    def _build_overview_tab(self):
        tab = self.tabs.tab("Overview")
        tab.grid_columnconfigure((0, 1), weight=1, uniform="col")
        tab.grid_rowconfigure(0, weight=3)
        tab.grid_rowconfigure(1, weight=2)
        tab.grid_rowconfigure(2, weight=2)

        quick_card = ctk.CTkFrame(tab, corner_radius=12, fg_color="#0f1d34")
        quick_card.grid(row=0, column=0, sticky="nsew", padx=(6, 4), pady=(6, 4))
        quick_card.grid_propagate(True)

        ctk.CTkLabel(
            quick_card,
            text="Quick Controls",
            font=ctk.CTkFont("Bahnschrift", 13, "bold"),
        ).pack(anchor="w", padx=10, pady=(10, 6))

        self.pin_windows_var = ctk.BooleanVar(value=False)
        self.pin_windows_toggle = ctk.CTkSwitch(
            quick_card,
            text="Keep On Top",
            variable=self.pin_windows_var,
            command=self._on_pin_toggle,
            font=ctk.CTkFont("Bahnschrift", 11),
        )
        self.pin_windows_toggle.pack(anchor="w", padx=10, pady=(0, 4))

        self.advanced_var = ctk.BooleanVar(value=True)
        self.advanced_toggle = ctk.CTkSwitch(
            quick_card,
            text="Advanced Gestures",
            variable=self.advanced_var,
            command=self._on_advanced_toggle,
            font=ctk.CTkFont("Bahnschrift", 11),
        )
        self.advanced_toggle.pack(anchor="w", padx=10, pady=(0, 4))

        self.voice_var = ctk.BooleanVar(value=self.initial_voice_announcer_enabled)
        self.voice_toggle = ctk.CTkSwitch(
            quick_card,
            text="Voice Announcer",
            variable=self.voice_var,
            command=self._on_voice_announcer_toggle,
            font=ctk.CTkFont("Bahnschrift", 11),
        )
        self.voice_toggle.pack(anchor="w", padx=10, pady=(0, 4))

        self.voice_control_var = ctk.BooleanVar(value=self.initial_voice_control_enabled)
        self.voice_control_toggle = ctk.CTkSwitch(
            quick_card,
            text="Voice Control",
            variable=self.voice_control_var,
            command=self._on_voice_control_toggle,
            font=ctk.CTkFont("Bahnschrift", 11),
        )
        self.voice_control_toggle.pack(anchor="w", padx=10, pady=(0, 4))

        ctk.CTkLabel(
            quick_card,
            text="Voice Input",
            font=ctk.CTkFont("Bahnschrift", 10, "bold"),
            text_color="#a7bbd8",
        ).pack(anchor="w", padx=10, pady=(4, 2))

        voice_input_row = ctk.CTkFrame(quick_card, fg_color="transparent")
        voice_input_row.pack(fill="x", padx=10, pady=(0, 4))

        self.voice_input_menu = ctk.CTkOptionMenu(
            voice_input_row,
            values=["Auto (System Default)"],
            command=self._on_voice_input_change,
            dynamic_resizing=False,
            anchor="w",
            height=28,
        )
        self.voice_input_menu.pack(side="left", fill="x", expand=True)

        self.refresh_voice_inputs_btn = ctk.CTkButton(
            voice_input_row,
            text="↻",
            width=32,
            height=28,
            fg_color="#1f5fbf",
            hover_color="#2759a5",
            command=self._on_refresh_voice_inputs,
        )
        self.refresh_voice_inputs_btn.pack(side="left", padx=(4, 0))

        self.set_voice_input_options(
            self.initial_voice_input_options,
            self.initial_voice_input_value,
        )

        self.voice_status_label = ctk.CTkLabel(
            quick_card,
            text="Voice idle",
            font=ctk.CTkFont("Bahnschrift", 10),
            text_color="#8fa3c1",
            wraplength=180,
            justify="left",
        )
        self.voice_status_label.pack(anchor="w", padx=10, pady=(0, 8))

        live_card = ctk.CTkFrame(tab, corner_radius=12, fg_color="#10233f")
        live_card.grid(row=0, column=1, sticky="nsew", padx=(4, 6), pady=(6, 4))

        ctk.CTkLabel(
            live_card,
            text="Live Gesture",
            font=ctk.CTkFont("Bahnschrift", 13, "bold"),
        ).pack(anchor="w", padx=10, pady=(10, 6))

        self.gesture_label = ctk.CTkLabel(
            live_card,
            text="—",
            font=self.gesture_font,
            text_color="#79f0ff",
            wraplength=180,
            justify="center",
        )
        self.gesture_label.pack(fill="x", padx=10, pady=(4, 4))

        self.action_label = ctk.CTkLabel(
            live_card,
            text="No action yet",
            font=self.action_font,
            text_color="#c7d2e5",
            wraplength=180,
            justify="center",
        )
        self.action_label.pack(fill="x", padx=10, pady=(0, 10))

        mode_card = ctk.CTkFrame(tab, corner_radius=12, fg_color="#0f1d34")
        mode_card.grid(row=1, column=0, sticky="nsew", padx=(6, 4), pady=4)

        ctk.CTkLabel(
            mode_card,
            text="Mode & Sensitivity",
            font=ctk.CTkFont("Bahnschrift", 13, "bold"),
        ).pack(anchor="w", padx=10, pady=(10, 6))

        self.mode_var = ctk.StringVar(value="Normal")
        self.mode_menu = ctk.CTkSegmentedButton(
            mode_card,
            values=["Normal", "Canvas", "Present"],
            variable=self.mode_var,
            command=self._on_mode_change,
            font=ctk.CTkFont("Bahnschrift", 11),
        )
        self.mode_menu.pack(fill="x", padx=10, pady=(0, 8))

        self.sensitivity_value = ctk.CTkLabel(
            mode_card,
            text="Sensitivity: 5",
            font=ctk.CTkFont("Bahnschrift", 11),
            text_color="#a7bbd8",
        )
        self.sensitivity_value.pack(anchor="w", padx=10)

        ctk.CTkLabel(
            mode_card,
            text="1=precise  •  10=fast",
            font=ctk.CTkFont("Bahnschrift", 9),
            text_color="#6b7f9c",
        ).pack(anchor="w", padx=10)

        self.sensitivity_slider = ctk.CTkSlider(
            mode_card,
            from_=1,
            to=10,
            number_of_steps=9,
            command=self._on_sensitivity_change,
            height=14,
        )
        self.sensitivity_slider.set(5)
        self.sensitivity_slider.pack(fill="x", padx=10, pady=(4, 10))

        demo_card = ctk.CTkFrame(tab, corner_radius=12, fg_color="#10233f")
        demo_card.grid(row=1, column=1, sticky="nsew", padx=(4, 6), pady=4)

        ctk.CTkLabel(
            demo_card,
            text="Quick Reference",
            font=ctk.CTkFont("Bahnschrift", 13, "bold"),
        ).pack(anchor="w", padx=10, pady=(10, 4))

        tips = ctk.CTkTextbox(demo_card, height=80, font=ctk.CTkFont("Consolas", 10))
        tips.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        tips.insert(
            "1.0",
            "\n".join(
                [
                    "☝ Index   = Cursor",
                    "✌ V-sign  = Arm click",
                    "✋ Palm    = Neutral",
                    "✊ Fist    = Drag",
                    "Pinch   = Vol/Scroll",
                ]
            ),
        )
        tips.configure(state="disabled")

        analytics_card = ctk.CTkFrame(tab, corner_radius=12, fg_color="#0f1d34")
        analytics_card.grid(row=2, column=0, columnspan=2, sticky="nsew", padx=6, pady=(4, 6))

        ctk.CTkLabel(
            analytics_card,
            text="Session Analytics",
            font=ctk.CTkFont("Bahnschrift", 13, "bold"),
        ).pack(anchor="w", padx=10, pady=(10, 4))

        self.analytics_text = ctk.CTkTextbox(
            analytics_card,
            height=80,
            font=ctk.CTkFont("Consolas", 10),
        )
        self.analytics_text.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.analytics_text.insert("1.0", "No data yet...")
        self.analytics_text.configure(state="disabled")

    def _build_shortcuts_tab(self):
        tab = self.tabs.tab("Shortcuts")

        intro = ctk.CTkFrame(tab, corner_radius=14, fg_color="#0f1d34")
        intro.pack(fill="x", padx=8, pady=(10, 6))

        ctk.CTkLabel(
            intro,
            text="Custom Gesture-to-Action Mapping",
            font=ctk.CTkFont("Bahnschrift", 16, "bold"),
        ).pack(anchor="w", padx=14, pady=(14, 4))

        ctk.CTkLabel(
            intro,
            text="Assign your own Windows, browser, media, and productivity actions to the advanced gesture set.",
            wraplength=450,
            justify="left",
            text_color="#b7c3d9",
        ).pack(anchor="w", padx=14, pady=(0, 12))

        stat_row = ctk.CTkFrame(tab, corner_radius=14, fg_color="#091426")
        stat_row.pack(fill="x", padx=8, pady=(0, 6))

        stat_top = ctk.CTkFrame(stat_row, fg_color="transparent")
        stat_top.pack(fill="x", padx=14, pady=(12, 4))

        ctk.CTkLabel(
            stat_top,
            text=f"{len(self.action_values)} actions",
            font=ctk.CTkFont("Bahnschrift", 16, "bold"),
            text_color="#79f0ff",
        ).pack(side="left")

        ctk.CTkLabel(
            stat_top,
            text=f"{len(GESTURE_ORDER)} assignable gestures",
            font=ctk.CTkFont("Bahnschrift", 13, "bold"),
            text_color="#b8c7de",
        ).pack(side="right")

        ctk.CTkLabel(
            stat_row,
            text="Reliable gesture set with saved action mapping",
            text_color="#a7bbd8",
            font=ctk.CTkFont("Bahnschrift", 12),
            anchor="w",
        ).pack(fill="x", padx=14, pady=(0, 2))

        ctk.CTkLabel(
            stat_row,
            text="Live labels match the executed action. Custom apps, media, browser, window, and desktop tasks are supported.",
            text_color="#7f93b1",
            wraplength=430,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=14, pady=(0, 12))

        bindings_frame = ctk.CTkScrollableFrame(tab, corner_radius=14, fg_color="#10233f", height=500)
        bindings_frame.pack(fill="both", expand=True, padx=8, pady=6)
        bindings_frame.grid_columnconfigure(0, weight=1)

        for row, gesture in enumerate(GESTURE_ORDER):
            gesture_name = gesture.name
            shadow = ctk.CTkFrame(bindings_frame, corner_radius=16, fg_color="#08101d")
            shadow.grid(row=row, column=0, sticky="ew", padx=8, pady=6)
            row_frame = ctk.CTkFrame(shadow, corner_radius=14, fg_color="#132b4d")
            row_frame.pack(fill="x", padx=3, pady=3)
            row_frame.grid_columnconfigure(1, weight=1)

            preview_wrap = ctk.CTkFrame(row_frame, width=92, height=78, corner_radius=14, fg_color="#0e213b")
            preview_wrap.grid(row=0, column=0, rowspan=2, sticky="nw", padx=(12, 8), pady=12)
            preview_wrap.grid_propagate(False)

            preview = GesturePreview(preview_wrap, gesture_name)
            preview.place(relx=0.5, rely=0.5, anchor="center")

            text_frame = ctk.CTkFrame(row_frame, fg_color="transparent")
            text_frame.grid(row=0, column=1, sticky="w", padx=4, pady=12)

            ctk.CTkLabel(
                text_frame,
                text=f"Gesture {row + 1}",
                font=ctk.CTkFont("Bahnschrift", 10),
                text_color="#8fb2e8",
            ).pack(anchor="w")

            ctk.CTkLabel(
                text_frame,
                text=GESTURE_LABELS[gesture_name],
                font=ctk.CTkFont("Bahnschrift", 14, "bold"),
            ).pack(anchor="w")

            ctk.CTkLabel(
                text_frame,
                text="Assigned action",
                font=ctk.CTkFont("Bahnschrift", 10),
                text_color="#7f93b1",
            ).pack(anchor="w", pady=(8, 0))

            current_action = self.action_bindings.get(gesture_name, "none")
            var = ctk.StringVar(value=self.action_id_to_label[current_action])
            self._binding_vars[gesture_name] = var

            action_wrap = ctk.CTkFrame(row_frame, fg_color="transparent")
            action_wrap.grid(row=1, column=1, sticky="ew", padx=(4, 12), pady=(0, 12))
            action_wrap.grid_columnconfigure(0, weight=1)

            menu = ctk.CTkOptionMenu(
                action_wrap,
                values=self.action_values,
                variable=var,
                width=240,
                command=lambda selected, name=gesture_name: self._on_binding_change(name, selected),
            )
            menu.grid(row=0, column=0, sticky="ew")

        actions_footer = ctk.CTkFrame(tab, corner_radius=14, fg_color="#0f1d34")
        actions_footer.pack(fill="x", padx=8, pady=(6, 10))

        ctk.CTkButton(
            actions_footer,
            text="Restore Default Bindings",
            command=self._restore_default_bindings,
        ).pack(side="left", padx=14, pady=14)

        ctk.CTkLabel(
            actions_footer,
            text="Tip: switch apps, tabs, media, explorer, emoji panel, screen snip, snap windows, and more are supported.",
            text_color="#9fb0ca",
            wraplength=330,
            justify="left",
        ).pack(side="left", padx=(8, 14), pady=14)

        custom_apps_card = ctk.CTkFrame(tab, corner_radius=14, fg_color="#0f1d34")
        custom_apps_card.pack(fill="x", padx=8, pady=(0, 10))

        ctk.CTkLabel(
            custom_apps_card,
            text="Custom EXE / App Paths",
            font=ctk.CTkFont("Bahnschrift", 15, "bold"),
        ).pack(anchor="w", padx=14, pady=(14, 4))

        ctk.CTkLabel(
            custom_apps_card,
            text="Set an .exe or .lnk path here, then assign Launch Custom App 1 or 2 from the dropdowns above.",
            wraplength=450,
            justify="left",
            text_color="#a7bbd8",
        ).pack(anchor="w", padx=14, pady=(0, 10))

        self.custom_app_1_var = ctk.StringVar(value=self.custom_apps.get("custom_app_1", ""))
        self.custom_app_2_var = ctk.StringVar(value=self.custom_apps.get("custom_app_2", ""))

        for label_text, variable in (
            ("Custom App 1", self.custom_app_1_var),
            ("Custom App 2", self.custom_app_2_var),
        ):
            row = ctk.CTkFrame(custom_apps_card, fg_color="transparent")
            row.pack(fill="x", padx=14, pady=(0, 8))
            ctk.CTkLabel(row, text=label_text, width=110, anchor="w").pack(side="left")
            ctk.CTkEntry(row, textvariable=variable).pack(side="left", fill="x", expand=True)

        ctk.CTkButton(
            custom_apps_card,
            text="Save Custom App Paths",
            command=self._save_custom_app_paths,
        ).pack(anchor="e", padx=14, pady=(4, 14))

    def _build_canvas_tab(self):
        tab = self.tabs.tab("Canvas")

        settings_card = ctk.CTkFrame(tab, corner_radius=14, fg_color="#0f1d34")
        settings_card.pack(fill="x", padx=8, pady=(10, 6))

        ctk.CTkLabel(
            settings_card,
            text="Air Canvas Settings",
            font=ctk.CTkFont("Bahnschrift", 16, "bold"),
        ).pack(anchor="w", padx=14, pady=(14, 6))

        ctk.CTkLabel(
            settings_card,
            text="Use hand gestures in canvas mode to change tools without touching the keyboard.",
            text_color="#b7c3d9",
            wraplength=520,
            justify="left",
        ).pack(anchor="w", padx=14, pady=(0, 12))

        self.canvas_color_var = ctk.StringVar(value=self.canvas_settings.get("color_name", "Neon Cyan"))
        ctk.CTkLabel(settings_card, text="Brush Color").pack(anchor="w", padx=14)
        self.canvas_color_menu = ctk.CTkOptionMenu(
            settings_card,
            values=list(CANVAS_COLORS.keys()),
            variable=self.canvas_color_var,
            width=220,
            command=self._on_canvas_color_change,
        )
        self.canvas_color_menu.pack(anchor="w", padx=14, pady=(6, 12))

        self.canvas_brush_value = ctk.CTkLabel(
            settings_card,
            text=f"Brush Size: {self.canvas_settings.get('thickness', 4)} px",
            text_color="#a7bbd8",
        )
        self.canvas_brush_value.pack(anchor="w", padx=14)

        self.canvas_brush_slider = ctk.CTkSlider(
            settings_card,
            from_=1,
            to=12,
            number_of_steps=11,
            command=self._on_canvas_thickness_change,
        )
        self.canvas_brush_slider.set(self.canvas_settings.get("thickness", 4))
        self.canvas_brush_slider.pack(fill="x", padx=14, pady=(8, 14))

        gesture_help = ctk.CTkFrame(tab, corner_radius=14, fg_color="#10233f")
        gesture_help.pack(fill="both", expand=True, padx=8, pady=(6, 10))

        ctk.CTkLabel(
            gesture_help,
            text="Hands-Only Canvas Tools",
            font=ctk.CTkFont("Bahnschrift", 16, "bold"),
        ).pack(anchor="w", padx=14, pady=(14, 8))

        help_text = ctk.CTkTextbox(gesture_help, height=260, font=ctk.CTkFont("Consolas", 12))
        help_text.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        help_text.insert(
            "1.0",
            "\n".join(
                [
                    "Index only           -> Draw",
                    "Minor hand pinch     -> Erase",
                    "Thumb + Pinky        -> Cycle brush color",
                    "Four fingers         -> Increase brush size",
                    "Three up             -> Decrease brush size",
                    "Thumb + Middle       -> Save canvas image",
                    "Hold fist            -> Clear canvas",
                ]
            ),
        )
        help_text.configure(state="disabled")

    def _on_start(self):
        self.set_runtime_state("STARTING", "Opening camera...")
        if self.on_start:
            self.on_start()

    def _on_stop(self):
        self.set_runtime_state("STOPPED", "Stopping camera...")
        if self.on_stop:
            self.on_stop()

    def set_runtime_state(self, state, detail=""):
        state = str(state).upper()
        palette = {
            "STOPPED": ("#ff6b6b", "normal", "disabled"),
            "STARTING": ("#fbbf24", "disabled", "normal"),
            "RUNNING": ("#22c55e", "disabled", "normal"),
            "ERROR": ("#ff6b6b", "normal", "disabled"),
        }
        color, start_state, stop_state = palette.get(
            state,
            ("#79f0ff", "normal", "disabled"),
        )
        self.running = state == "RUNNING"
        self.status_label.configure(text=state, text_color=color)
        self.status_detail_label.configure(text=detail or "")
        self.start_btn.configure(state=start_state)
        self.stop_btn.configure(state=stop_state)

    def _on_mode_change(self, value):
        # Map compact button labels → full mode names used by the engine
        MODE_MAP = {"Canvas": "Air Canvas", "Present": "Presentation"}
        full_mode = MODE_MAP.get(value, value)
        if self.on_mode_change:
            self.on_mode_change(full_mode)

    def _on_sensitivity_change(self, value):
        self.sensitivity_value.configure(text=f"Sensitivity: {int(round(value))}")

    def _on_pin_toggle(self):
        try:
            enabled = bool(self.pin_windows_var.get())
            self.root.attributes("-topmost", enabled)
            if self.on_pin_camera_change:
                self.on_pin_camera_change(enabled)
        except Exception:
            pass

    def _on_advanced_toggle(self):
        if self.on_advanced_change:
            try:
                self.on_advanced_change(bool(self.advanced_var.get()))
            except Exception:
                pass

    def _on_voice_announcer_toggle(self):
        if self.on_voice_announcer_change:
            try:
                self.on_voice_announcer_change(bool(self.voice_var.get()))
            except Exception:
                pass

    def _on_voice_control_toggle(self):
        if self.on_voice_control_change:
            try:
                self.on_voice_control_change(bool(self.voice_control_var.get()))
            except Exception:
                pass

    def _on_voice_input_change(self, selected_label):
        if self.on_voice_input_change:
            try:
                selected_value = self.voice_input_label_to_value.get(
                    str(selected_label),
                    "auto",
                )
                self.on_voice_input_change(selected_value)
            except Exception:
                pass

    def _on_refresh_voice_inputs(self):
        if self.on_refresh_voice_inputs:
            try:
                payload = self.on_refresh_voice_inputs()
                options = payload.get("options") if isinstance(payload, dict) else payload
                selected_value = (
                    payload.get("selected_value")
                    if isinstance(payload, dict)
                    else self.get_selected_voice_input_value()
                )
                self.set_voice_input_options(options, selected_value)
            except Exception:
                pass

    def _on_binding_change(self, gesture_name, selected_label):
        self.action_bindings[gesture_name] = self.action_label_to_id[selected_label]
        self._emit_action_bindings_change()

    def _on_canvas_color_change(self, selected_color):
        self.canvas_settings["color_name"] = selected_color
        self._emit_canvas_settings_change()

    def _on_canvas_thickness_change(self, value):
        thickness = int(round(value))
        self.canvas_settings["thickness"] = thickness
        self.canvas_brush_value.configure(text=f"Brush Size: {thickness} px")
        self._emit_canvas_settings_change()

    def _restore_default_bindings(self):
        self.action_bindings = DEFAULT_ACTION_BINDINGS.copy()
        for gesture_name, var in self._binding_vars.items():
            var.set(self.action_id_to_label[self.action_bindings[gesture_name]])
        self._emit_action_bindings_change()

    def _emit_action_bindings_change(self):
        if self.on_action_bindings_change:
            try:
                self.on_action_bindings_change(self.action_bindings.copy())
            except Exception:
                pass

    def _save_custom_app_paths(self):
        self.custom_apps["custom_app_1"] = self.custom_app_1_var.get().strip()
        self.custom_apps["custom_app_2"] = self.custom_app_2_var.get().strip()
        self._emit_custom_apps_change()

    def _emit_custom_apps_change(self):
        if self.on_custom_apps_change:
            try:
                self.on_custom_apps_change(self.custom_apps.copy())
            except Exception:
                pass

    def _emit_canvas_settings_change(self):
        if self.on_canvas_settings_change:
            try:
                self.on_canvas_settings_change(self.canvas_settings.copy())
            except Exception:
                pass

    def update_gesture(self, name, action=""):
        try:
            self.gesture_label.configure(text=name)
            self.action_label.configure(text=action or "No action yet")
            self._apply_responsive_metrics()
        except Exception:
            pass

    def update_analytics(self, counts):
        try:
            self.analytics_text.configure(state="normal")
            self.analytics_text.delete("1.0", "end")
            if not counts:
                self.analytics_text.insert("1.0", "No data yet...")
            else:
                sorted_counts = sorted(counts.items(), key=lambda item: item[1], reverse=True)
                lines = [f"{name:<22} {'#' * min(count, 18)} ({count})" for name, count in sorted_counts[:10]]
                self.analytics_text.insert("1.0", "\n".join(lines))
            self.analytics_text.configure(state="disabled")
        except Exception:
            pass

    def get_voice_enabled(self):
        return self.voice_var.get()

    def get_selected_voice_input_value(self):
        selected_label = self.voice_input_menu.get()
        return self.voice_input_label_to_value.get(str(selected_label), "auto")

    def set_voice_input_options(self, options, selected_value=None):
        normalized_options = []
        for option in options or []:
            if isinstance(option, dict):
                label = str(option.get("label", "")).strip()
                value = str(option.get("value", "")).strip()
            elif isinstance(option, (tuple, list)) and len(option) >= 2:
                label = str(option[0]).strip()
                value = str(option[1]).strip()
            else:
                continue
            if label and value:
                normalized_options.append({"label": label, "value": value})

        if not normalized_options:
            normalized_options = [{"label": "Auto (System Default)", "value": "auto"}]

        if not any(item["value"] == "auto" for item in normalized_options):
            normalized_options.insert(0, {"label": "Auto (System Default)", "value": "auto"})

        self.voice_input_value_to_label = {
            item["value"]: item["label"] for item in normalized_options
        }
        self.voice_input_label_to_value = {
            item["label"]: item["value"] for item in normalized_options
        }

        labels = [item["label"] for item in normalized_options]
        selected_value = str(selected_value or "auto")
        selected_label = self.voice_input_value_to_label.get(selected_value, labels[0])

        self.voice_input_menu.configure(
            values=labels,
            state="normal" if labels else "disabled",
        )
        self.voice_input_menu.set(selected_label)

    def set_voice_control_status(self, text):
        try:
            self.voice_status_label.configure(text=text)
            self._apply_responsive_metrics()
        except Exception:
            pass

    def get_sensitivity(self):
        return self.sensitivity_slider.get()

    def is_minimized(self):
        try:
            return self.root.state() == "iconic"
        except Exception:
            return False

    def run(self):
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.mainloop()

    def _on_window_resize(self, _event=None):
        self._apply_responsive_metrics()

    def _apply_responsive_metrics(self):
        try:
            width = max(400, self.root.winfo_width())
            live_wrap = max(140, int((width * 0.32)))
            status_wrap = max(140, int((width * 0.28)))

            gesture_text = str(self.gesture_label.cget("text") or "")
            text_len = len(gesture_text)
            if text_len <= 8:
                gesture_size = 24
            elif text_len <= 14:
                gesture_size = 20
            elif text_len <= 20:
                gesture_size = 16
            else:
                gesture_size = 13

            action_text = str(self.action_label.cget("text") or "")
            action_len = len(action_text)
            action_size = 12 if action_len <= 20 else 10

            self.tabs.configure(width=width - 24)
            self.gesture_font.configure(size=gesture_size)
            self.action_font.configure(size=action_size)
            self.gesture_label.configure(wraplength=live_wrap)
            self.action_label.configure(wraplength=live_wrap)
            self.voice_status_label.configure(wraplength=status_wrap)
        except Exception:
            pass

    def _on_close(self):
        """Robust shutdown: stop everything before destroying the window."""
        self.running = False
        try:
            if self.on_close_app:
                self.on_close_app()
            elif self.on_stop:
                self.on_stop()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass

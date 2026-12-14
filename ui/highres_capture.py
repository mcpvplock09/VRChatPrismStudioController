from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any

from core.camera.adapters.virtual_lens2 import VL2Resolution
from core.camera.highres_capture import (
    BRACKET_PRESET_CUSTOM,
    BRACKET_PRESET_OFFSETS_EV,
    BRACKET_PRESETS_EV,
    CapturePhase,
    CaptureUpdate,
    bracket_ev_options,
    bracket_offsets_for_preset,
    normalize_bracket_offsets,
)


def format_ev(value: float) -> str:
    if abs(value) < 0.0005:
        value = 0.0
    return f"{value:+.2f} EV"


class HighresResolutionMenu:
    """A themed 4K/8K popup that starts a single high-resolution capture."""

    def __init__(self, app: Any, parent: tk.Misc) -> None:
        self.app = app
        self.button = ttk.Button(parent, command=self.toggle)
        self.popup: tk.Toplevel | None = None
        self.item_buttons: dict[str, ttk.Button] = {}
        self._enabled = True
        self._focus_after: str | None = None
        self.refresh()

    def refresh(self) -> None:
        if self.button.winfo_exists():
            self.button.configure(
                text=self.app.tr("vrchat.highres_capture_menu"),
                state="normal" if self._enabled else "disabled",
            )
        if self.popup is not None and self.popup.winfo_exists():
            self._refresh_items()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        if self.button.winfo_exists():
            self.button.configure(state="normal" if self._enabled else "disabled")
        if not self._enabled:
            self.close()

    def toggle(self) -> None:
        if not self._enabled:
            return
        if self.popup is not None and self.popup.winfo_exists():
            self.close()
        else:
            self._open()

    def _open(self) -> None:
        if self.popup is not None:
            return
        palette = self.app.palette
        popup = tk.Toplevel(self.app.root)
        self.popup = popup
        popup.withdraw()
        popup.overrideredirect(True)
        popup.transient(self.app.root)
        popup.configure(
            background=palette.border,
            highlightthickness=1,
            highlightbackground=palette.border,
            highlightcolor=palette.accent_light,
        )
        popup.bind("<Escape>", lambda _event: self.close())
        popup.bind("<FocusOut>", self._schedule_focus_check)
        frame = ttk.Frame(popup, padding=3)
        frame.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)
        for value in ("4k", "8k"):
            button = ttk.Button(
                frame,
                width=24,
                command=lambda selected=value: self._select(selected),
            )
            button.pack(fill=tk.X, pady=1)
            self.item_buttons[value] = button
        self._refresh_items()
        popup.update_idletasks()
        width = max(
            self.button.winfo_width(),
            int(popup.winfo_reqwidth()),
        )
        height = int(popup.winfo_reqheight())
        x = int(self.button.winfo_rootx())
        below = int(self.button.winfo_rooty() + self.button.winfo_height())
        screen_height = int(self.button.winfo_screenheight())
        y = below if below + height <= screen_height else max(
            0,
            int(self.button.winfo_rooty()) - height,
        )
        x = min(
            max(0, x),
            max(0, int(self.button.winfo_screenwidth()) - width),
        )
        popup.geometry(f"{width}x{height}+{x}+{y}")
        popup.deiconify()
        popup.lift()
        selected = self.item_buttons.get(
            self.app.config.camera.highres_capture_resolution
        )
        if selected is not None:
            selected.focus_set()

    def _refresh_items(self) -> None:
        selected = self.app.config.camera.highres_capture_resolution
        for value, button in self.item_buttons.items():
            if not button.winfo_exists():
                continue
            label_key = (
                "vrchat.highres_capture_4k"
                if value == "4k"
                else "vrchat.highres_capture_8k"
            )
            text = self.app.tr(label_key)
            button.configure(
                text=f"✓  {text}" if value == selected else text,
                style=(
                    "Accent.TButton"
                    if value == selected
                    else "TButton"
                ),
            )

    def _select(self, value: str) -> None:
        self.close()
        self.app.config.camera.highres_capture_resolution = value
        self.app._schedule_save()
        self.app._start_highres_capture(VL2Resolution(value))

    def _schedule_focus_check(self, _event: tk.Event | None = None) -> None:
        if self.popup is None or self._focus_after is not None:
            return
        self._focus_after = self.app.root.after(20, self._check_focus)

    def _check_focus(self) -> None:
        self._focus_after = None
        if self.popup is None or not self.popup.winfo_exists():
            return
        try:
            focused = self.popup.focus_get()
        except (KeyError, tk.TclError):
            focused = None
        if focused is None:
            return
        if focused is self.popup or str(focused).startswith(f"{self.popup}."):
            return
        self.close()

    def apply_theme(self, palette: Any) -> None:
        if self.popup is not None and self.popup.winfo_exists():
            self.popup.configure(
                background=palette.border,
                highlightbackground=palette.border,
                highlightcolor=palette.accent_light,
            )

    def close(self) -> None:
        if self._focus_after is not None:
            try:
                self.app.root.after_cancel(self._focus_after)
            except Exception:
                pass
            self._focus_after = None
        popup = self.popup
        self.popup = None
        self.item_buttons.clear()
        if popup is not None and popup.winfo_exists():
            try:
                popup.grab_release()
            except tk.TclError:
                pass
            popup.destroy()

    def destroy(self) -> None:
        self.close()


class BracketExposurePanel:
    """Theme-aware preset and custom-offset exposure bracket window."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self.window: tk.Toplevel | None = None
        self._mode = self._configured_mode()
        self._mode_before_edit = self._mode
        self._editing_custom = False
        self.resolution_var = tk.StringVar(
            value=self.app.config.camera.highres_capture_resolution
        )
        self.offset_vars: dict[float, tk.BooleanVar] = {}
        self.offset_labels: dict[float, tk.StringVar] = {}
        self.offset_checks: dict[float, ttk.Checkbutton] = {}
        self._text_vars: dict[str, tk.StringVar] = {}
        self._poll_after: str | None = None
        self.preset_buttons: dict[str, ttk.Button] = {}
        self.custom_button: ttk.Button | None = None
        self.complete_button: ttk.Button | None = None
        self.cancel_custom_button: ttk.Button | None = None
        self.start_button: ttk.Button | None = None
        self.cancel_capture_button: ttk.Button | None = None
        self.close_button: ttk.Button | None = None
        self.resolution_radios: list[ttk.Radiobutton] = []
        self.quick_frame: ttk.LabelFrame | None = None
        self.custom_editor_frame: ttk.LabelFrame | None = None
        for offset in bracket_ev_options():
            self.offset_vars[offset] = tk.BooleanVar(value=False)
            self.offset_labels[offset] = tk.StringVar()

    def _configured_mode(self) -> str:
        mode = self.app.config.camera.exposure_bracket_preset
        if mode in BRACKET_PRESETS_EV or mode == BRACKET_PRESET_CUSTOM:
            return mode
        return "standard"

    def show(self) -> None:
        if self.window is None or not self.window.winfo_exists():
            self._build()
        if self.window is None:
            return
        if not self._editing_custom:
            self._mode = self._configured_mode()
        self.resolution_var.set(
            self.app.config.camera.highres_capture_resolution
        )
        self.window.deiconify()
        self.window.lift()
        self.refresh()
        self._start_polling()

    def hide(self) -> None:
        self._stop_polling()
        if self.window is not None and self.window.winfo_exists():
            self.window.withdraw()

    def destroy(self) -> None:
        self._stop_polling()
        if self.window is not None and self.window.winfo_exists():
            self.window.destroy()
        self.window = None

    def apply_theme(self, palette: Any) -> None:
        if self.window is not None and self.window.winfo_exists():
            self.window.configure(background=palette.bg_dock)

    def refresh(self) -> None:
        if self.window is None or not self.window.winfo_exists():
            return
        self._refresh_texts()
        self._refresh_values()

    def _var(self, name: str) -> tk.StringVar:
        variable = self._text_vars.get(name)
        if variable is None:
            variable = tk.StringVar()
            self._text_vars[name] = variable
        return variable

    def _build(self) -> None:
        palette = self.app.palette
        window = tk.Toplevel(self.app.root)
        self.window = window
        window.transient(self.app.root)
        window.resizable(True, True)
        window.minsize(650, 450)
        window.configure(background=palette.bg_dock)
        window.protocol("WM_DELETE_WINDOW", self.hide)
        window.bind("<Escape>", self._on_escape)

        body = ttk.Frame(window, padding=12)
        body.pack(fill=tk.BOTH, expand=True)
        body.columnconfigure(0, weight=1)
        ttk.Label(
            body,
            textvariable=self._var("title"),
            style="Heading.TLabel",
        ).grid(row=0, column=0, sticky="w")
        ttk.Label(
            body,
            textvariable=self._var("description"),
            style="Secondary.TLabel",
            wraplength=690,
            justify=tk.LEFT,
        ).grid(row=1, column=0, sticky="ew", pady=(2, 10))

        settings = ttk.LabelFrame(
            body,
            text=self.app.tr("vrchat.highres_settings"),
            padding=8,
        )
        settings.grid(row=2, column=0, sticky="ew")
        settings.columnconfigure(2, weight=1)
        ttk.Label(
            settings,
            textvariable=self._var("resolution"),
        ).grid(row=0, column=0, sticky="w", padx=(0, 8))
        resolution_row = ttk.Frame(settings)
        resolution_row.grid(row=0, column=1, columnspan=2, sticky="w")
        for value in ("4k", "8k"):
            radio = ttk.Radiobutton(
                resolution_row,
                value=value,
                variable=self.resolution_var,
                command=self._on_resolution_changed,
            )
            radio.pack(side=tk.LEFT, padx=(0, 16))
            self.resolution_radios.append(radio)
        ttk.Label(
            settings,
            textvariable=self._var("base_label"),
        ).grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(7, 0))
        ttk.Label(
            settings,
            textvariable=self._var("base_value"),
            style="Accent.TLabel",
        ).grid(row=1, column=1, sticky="w", pady=(7, 0))

        self.quick_frame = ttk.LabelFrame(
            body,
            text=self.app.tr("vrchat.bracket_quick"),
            padding=8,
        )
        self.quick_frame.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        for column, preset in enumerate(BRACKET_PRESETS_EV):
            self.quick_frame.columnconfigure(column, weight=1)
            button = ttk.Button(
                self.quick_frame,
                command=lambda selected=preset: self._select_preset(selected),
            )
            button.grid(
                row=0,
                column=column,
                sticky="nsew",
                padx=(0 if column == 0 else 3, 0 if column == 2 else 3),
                pady=2,
            )
            self.preset_buttons[preset] = button

        custom_row = ttk.Frame(body)
        custom_row.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        custom_row.columnconfigure(1, weight=1)
        self.custom_button = ttk.Button(
            custom_row,
            command=self._begin_custom,
        )
        self.custom_button.grid(row=0, column=0, sticky="w")
        ttk.Label(
            custom_row,
            textvariable=self._var("custom_summary"),
            style="Secondary.TLabel",
            wraplength=530,
            justify=tk.LEFT,
        ).grid(row=0, column=1, sticky="ew", padx=(10, 0))

        self.custom_editor_frame = ttk.LabelFrame(
            body,
            text=self.app.tr("vrchat.bracket_custom_editor"),
            padding=8,
        )
        self.custom_editor_frame.grid(row=5, column=0, sticky="ew", pady=(8, 0))
        for column in range(3):
            self.custom_editor_frame.columnconfigure(column, weight=1)
        for index, offset in enumerate(self.offset_labels):
            check = ttk.Checkbutton(
                self.custom_editor_frame,
                textvariable=self.offset_labels[offset],
                variable=self.offset_vars[offset],
                command=self._refresh_values,
            )
            check.grid(
                row=index // 3,
                column=index % 3,
                sticky="w",
                padx=3,
                pady=2,
            )
            self.offset_checks[offset] = check
        custom_actions = ttk.Frame(self.custom_editor_frame)
        custom_actions.grid(
            row=7,
            column=0,
            columnspan=3,
            sticky="w",
            pady=(6, 0),
        )
        self.complete_button = ttk.Button(
            custom_actions,
            style="Accent.TButton",
            command=self._finish_custom,
        )
        self.complete_button.pack(side=tk.LEFT, padx=(0, 6))
        self.cancel_custom_button = ttk.Button(
            custom_actions,
            command=self._cancel_custom,
        )
        self.cancel_custom_button.pack(side=tk.LEFT)
        self.custom_editor_frame.grid_remove()

        ttk.Label(
            body,
            textvariable=self._var("validation"),
            style="Secondary.TLabel",
            wraplength=690,
            justify=tk.LEFT,
        ).grid(row=6, column=0, sticky="ew", pady=(8, 2))
        ttk.Label(
            body,
            textvariable=self._var("progress"),
            style="Accent.TLabel",
            wraplength=690,
            justify=tk.LEFT,
        ).grid(row=7, column=0, sticky="ew", pady=(2, 8))

        buttons = ttk.Frame(body)
        buttons.grid(row=8, column=0, sticky="ew")
        self.start_button = ttk.Button(
            buttons,
            style="Accent.TButton",
            command=self._start,
        )
        self.start_button.pack(side=tk.LEFT)
        ttk.Label(
            buttons,
            textvariable=self._var("total"),
            style="Secondary.TLabel",
        ).pack(side=tk.LEFT, padx=(10, 6))
        self.cancel_capture_button = ttk.Button(
            buttons,
            command=self.app._cancel_highres_capture,
        )
        self.cancel_capture_button.pack(side=tk.LEFT, padx=(0, 6))
        self.close_button = ttk.Button(
            buttons,
            command=self.hide,
        )
        self.close_button.pack(side=tk.RIGHT)

    def _refresh_texts(self) -> None:
        tr = self.app.tr
        self.window.title(tr("vrchat.bracket_title"))
        values = {
            "title": tr("vrchat.bracket_title"),
            "description": tr("vrchat.bracket_description"),
            "resolution": tr("vrchat.highres_resolution"),
            "base_label": tr("vrchat.highres_base"),
        }
        for key, value in values.items():
            self._var(key).set(value)
        if self.quick_frame is not None:
            self.quick_frame.configure(text=tr("vrchat.bracket_quick"))
        if self.custom_editor_frame is not None:
            self.custom_editor_frame.configure(
                text=tr("vrchat.bracket_custom_editor")
            )
        self.resolution_radios[0].configure(
            text=tr("vrchat.highres_capture_4k")
        )
        self.resolution_radios[1].configure(
            text=tr("vrchat.highres_capture_8k")
        )
        for preset in BRACKET_PRESETS_EV:
            offsets = BRACKET_PRESET_OFFSETS_EV[preset]
            title = tr(f"vrchat.bracket_preset_{preset}")
            formatted = ", ".join(
                f"{value:+g}".replace("+0", "0")
                for value in offsets
            )
            self.preset_buttons[preset].configure(
                text=tr(
                    "vrchat.bracket_preset_card",
                    title=title,
                    offsets=formatted,
                    count=len(offsets),
                )
            )
        if self.complete_button is not None:
            self.complete_button.configure(
                text=tr("vrchat.bracket_complete")
            )
        if self.cancel_custom_button is not None:
            self.cancel_custom_button.configure(
                text=tr("vrchat.bracket_cancel_custom")
            )
        if self.start_button is not None:
            self.start_button.configure(text=tr("vrchat.bracket_start"))
        if self.cancel_capture_button is not None:
            self.cancel_capture_button.configure(
                text=tr("vrchat.highres_cancel")
            )
        if self.close_button is not None:
            self.close_button.configure(text=tr("vrchat.highres_close"))

    def _on_resolution_changed(self) -> None:
        value = self.resolution_var.get()
        self.app.config.camera.highres_capture_resolution = value
        self.app._schedule_save()
        self._refresh_values()

    def _select_preset(self, preset: str) -> None:
        if (
            self._editing_custom
            or self.app.highres_capture_session.is_active
            or preset not in BRACKET_PRESETS_EV
        ):
            return
        self._mode = preset
        self.app.config.camera.exposure_bracket_preset = preset
        self.app._schedule_save()
        self._refresh_values()

    def _begin_custom(self) -> None:
        if (
            self._editing_custom
            or self.app.highres_capture_session.is_active
        ):
            return
        self._mode_before_edit = self._configured_mode()
        selected = set(
            self.app.config.camera.exposure_bracket_offsets_ev
        )
        for offset, variable in self.offset_vars.items():
            variable.set(offset in selected)
        self._editing_custom = True
        if self.custom_editor_frame is not None:
            self.custom_editor_frame.grid()
        self._refresh_values()

    def _finish_custom(self) -> None:
        selected = self._selected_draft()
        if self._validation_message(
            self._current_base_ev(),
            selected,
        ) is not None:
            self._refresh_values()
            return
        offsets = normalize_bracket_offsets(selected)
        self.app.config.camera.exposure_bracket_offsets_ev = offsets
        self.app.config.camera.exposure_bracket_preset = BRACKET_PRESET_CUSTOM
        self.app._schedule_save()
        self._mode = BRACKET_PRESET_CUSTOM
        self._editing_custom = False
        if self.custom_editor_frame is not None:
            self.custom_editor_frame.grid_remove()
        self._refresh_values()

    def _cancel_custom(self) -> None:
        if not self._editing_custom:
            return
        self._editing_custom = False
        self._mode = self._mode_before_edit
        if self.custom_editor_frame is not None:
            self.custom_editor_frame.grid_remove()
        self._refresh_values()

    def _selected_draft(self) -> tuple[float, ...]:
        return tuple(
            sorted(
                offset
                for offset, variable in self.offset_vars.items()
                if variable.get()
            )
        )

    def _effective_offsets(self) -> tuple[float, ...]:
        if self._configured_mode() == BRACKET_PRESET_CUSTOM:
            return bracket_offsets_for_preset(
                BRACKET_PRESET_CUSTOM,
                self.app.config.camera.exposure_bracket_offsets_ev,
            )
        return BRACKET_PRESET_OFFSETS_EV.get(
            self._configured_mode(),
            BRACKET_PRESET_OFFSETS_EV["standard"],
        )

    def _validation_message(
        self,
        base_ev: float,
        offsets: tuple[float, ...],
    ) -> str | None:
        tr = self.app.tr
        try:
            normalized = normalize_bracket_offsets(offsets)
        except ValueError:
            return tr("vrchat.highres_need_two")
        calibration = self.app.camera.calibration
        outside = [
            offset
            for offset in normalized
            if not (
                calibration.min_exposure_ev - 1e-6
                <= base_ev + offset
                <= calibration.max_exposure_ev + 1e-6
            )
        ]
        if outside:
            joined = ", ".join(format_ev(value) for value in outside)
            return tr("vrchat.highres_out_of_range", offsets=joined)
        return None

    def _current_base_ev(self) -> float:
        session = self.app.highres_capture_session
        baseline = session.baseline
        if session.is_active and baseline is not None:
            return baseline.exposure_ev
        try:
            return float(self.app.camera.current_exposure_ev)
        except Exception:
            return 0.0

    def _refresh_values(self) -> None:
        if self.window is None or not self.window.winfo_exists():
            return
        tr = self.app.tr
        session = self.app.highres_capture_session
        active = session.is_active
        if not active:
            configured_resolution = (
                self.app.config.camera.highres_capture_resolution
            )
            if self.resolution_var.get() != configured_resolution:
                self.resolution_var.set(configured_resolution)
        base_ev = self._current_base_ev()
        calibration = self.app.camera.calibration
        offsets = (
            self._selected_draft()
            if self._editing_custom
            else self._effective_offsets()
        )
        self._var("base_value").set(format_ev(base_ev))
        if self._editing_custom:
            for offset, label in self.offset_labels.items():
                target = base_ev + offset
                available = (
                    calibration.min_exposure_ev - 1e-6
                    <= target
                    <= calibration.max_exposure_ev + 1e-6
                )
                label.set(
                    tr(
                        "vrchat.highres_offset_target"
                        if available
                        else "vrchat.highres_offset_invalid",
                        delta=format_ev(offset),
                        target=format_ev(target),
                    )
                )
                self.offset_checks[offset].configure(
                    state="disabled" if active else "normal"
                )

        validation = self._validation_message(base_ev, offsets)
        if self._editing_custom:
            custom_summary = tr(
                "vrchat.bracket_custom_editing",
                count=len(offsets),
            )
            self._var("validation").set(validation or "")
        elif self._configured_mode() == BRACKET_PRESET_CUSTOM:
            custom_summary = tr(
                "vrchat.bracket_custom_summary",
                offsets=", ".join(format_ev(value) for value in offsets),
            )
            self._var("validation").set(validation or "")
        else:
            custom_summary = ""
            self._var("validation").set(validation or "")
        self._var("custom_summary").set(custom_summary)
        self._var("total").set(
            tr(
                "vrchat.bracket_total",
                count=session.update.total if active else len(offsets),
            )
        )
        self._var("progress").set(self._progress_text(session.update))

        for preset, button in self.preset_buttons.items():
            selected = (
                preset == self._configured_mode()
                and not self._editing_custom
            )
            button.configure(
                style="Accent.TButton" if selected else "TButton",
                state="disabled" if active or self._editing_custom else "normal",
            )
        if self.custom_button is not None:
            self.custom_button.configure(
                text=tr(
                    "vrchat.bracket_custom_edit"
                    if self._configured_mode() == BRACKET_PRESET_CUSTOM
                    else "vrchat.bracket_custom"
                ),
                style=(
                    "Accent.TButton"
                    if self._configured_mode() == BRACKET_PRESET_CUSTOM
                    and not self._editing_custom
                    else "TButton"
                ),
                state="disabled" if active or self._editing_custom else "normal",
            )
        if self.complete_button is not None:
            self.complete_button.configure(
                state=(
                    "normal"
                    if self._editing_custom and validation is None and not active
                    else "disabled"
                )
            )
        if self.cancel_custom_button is not None:
            self.cancel_custom_button.configure(
                state="normal" if self._editing_custom and not active else "disabled"
            )
        for radio in self.resolution_radios:
            radio.configure(state="disabled" if active else "normal")
        if self.start_button is not None:
            self.start_button.configure(
                state=(
                    "normal"
                    if not active and not self._editing_custom and validation is None
                    else "disabled"
                )
            )
        if self.cancel_capture_button is not None:
            self.cancel_capture_button.configure(
                state="normal" if active else "disabled"
            )

    def _progress_text(self, update: CaptureUpdate) -> str:
        tr = self.app.tr
        phase = update.phase
        if update.restore_errors:
            return tr(
                "vrchat.highres_restore_failed",
                errors="; ".join(update.restore_errors),
            )
        if phase in (
            CapturePhase.PREPARING,
            CapturePhase.GUARDING,
            CapturePhase.WAITING,
        ) and update.shot is not None:
            return tr(
                "vrchat.highres_progress",
                index=update.shot.index,
                total=update.total,
                exposure=format_ev(update.shot.exposure_ev),
                delta=format_ev(update.shot.delta_ev),
            )
        if phase == CapturePhase.COMPLETED:
            return tr(
                "vrchat.highres_finished",
                completed=update.completed_count,
                total=update.total,
            )
        if phase == CapturePhase.ERROR:
            return tr(
                "vrchat.highres_failed_many",
                completed=update.completed_count,
                total=update.total,
                error=update.failure or tr("vrchat.highres_unknown_error"),
            )
        if phase in (
            CapturePhase.CANCELLED,
            CapturePhase.TIMEOUT,
        ):
            return tr(
                "vrchat.highres_stopped",
                completed=update.completed_count,
                total=update.total,
            )
        return ""

    def _start(self) -> None:
        offsets = self._effective_offsets()
        if self._validation_message(self._current_base_ev(), offsets) is not None:
            self._refresh_values()
            return
        self.app._start_exposure_bracket(
            VL2Resolution(self.resolution_var.get()),
            offsets,
        )
        self.refresh()

    def _on_escape(self, _event: tk.Event | None = None) -> str:
        if self._editing_custom:
            self._cancel_custom()
        else:
            self.hide()
        return "break"

    def _start_polling(self) -> None:
        if self._poll_after is not None:
            return
        self._poll_after = self.app.root.after(200, self._poll)

    def _poll(self) -> None:
        self._poll_after = None
        if self.window is None or not self.window.winfo_exists():
            return
        if self.window.state() == "withdrawn":
            return
        self._refresh_values()
        self._poll_after = self.app.root.after(200, self._poll)

    def _stop_polling(self) -> None:
        if self._poll_after is None:
            return
        try:
            self.app.root.after_cancel(self._poll_after)
        except Exception:
            pass
        self._poll_after = None

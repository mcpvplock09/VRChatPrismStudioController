from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import os
import sys
from typing import Any, Tuple

from core.windows import apply_win32_titlebar_dark_mode

# ============================================================================
# 0.5 深色模式 / 淺色模式配色系統與系統自動偵測
# ============================================================================

class ThemeMode(str, Enum):
    """應用程式主題配色模式 (啟動時自動偵測作業系統深色模式/淺色模式)。"""
    AUTO = "auto"
    OBS_YAMI_DARK = "dark"
    OBS_LIGHT = "light"


@dataclass(frozen=True)
class OBSThemePalette:
    """深色模式與淺色模式標準配色結構。"""
    name: str
    is_dark: bool
    bg_window: str
    bg_preview_well: str
    bg_dock: str
    bg_dock_header: str
    bg_control: str
    bg_control_hover: str
    bg_control_active: str
    bg_input: str
    fg_primary: str
    fg_secondary: str
    fg_disabled: str
    accent: str
    accent_light: str
    border: str
    status_bg: str
    preview_canvas_rgb: Tuple[int, int, int]
    osd_bar_rgb: Tuple[int, int, int]
    osd_text_rgb: Tuple[int, int, int]
    osd_subtext_rgb: Tuple[int, int, int]
    view0_border_rgb: Tuple[int, int, int]
    view90_border_rgb: Tuple[int, int, int]


OBS_YAMI_DARK_PALETTE = OBSThemePalette(
    name="dark",
    is_dark=True,
    bg_window="#1d1f26",
    bg_preview_well="#0f1014",
    bg_dock="#272a33",
    bg_dock_header="#1f2229",
    bg_control="#3c404d",
    bg_control_hover="#4c5263",
    bg_control_active="#284cb8",
    bg_input="#15171e",
    fg_primary="#ebedf2",
    fg_secondary="#9da3b4",
    fg_disabled="#5e6472",
    accent="#284cb8",
    accent_light="#4772f5",
    border="#363a47",
    status_bg="#15171e",
    preview_canvas_rgb=(21, 23, 30),
    osd_bar_rgb=(19, 21, 27),
    osd_text_rgb=(238, 242, 250),
    osd_subtext_rgb=(145, 185, 255),
    view0_border_rgb=(71, 114, 245),
    view90_border_rgb=(235, 175, 75),
)

OBS_LIGHT_PALETTE = OBSThemePalette(
    name="light",
    is_dark=False,
    bg_window="#e4e6ec",
    bg_preview_well="#191b22",
    bg_dock="#f2f4f8",
    bg_dock_header="#d9dde7",
    bg_control="#dfe3ec",
    bg_control_hover="#cfd5e2",
    bg_control_active="#284cb8",
    bg_input="#ffffff",
    fg_primary="#1c1e26",
    fg_secondary="#4e5568",
    fg_disabled="#969db0",
    accent="#284cb8",
    accent_light="#3b66e6",
    border="#c2c8d6",
    status_bg="#d9dde7",
    preview_canvas_rgb=(32, 35, 44),
    osd_bar_rgb=(26, 29, 36),
    osd_text_rgb=(242, 245, 252),
    osd_subtext_rgb=(155, 198, 255),
    view0_border_rgb=(59, 102, 230),
    view90_border_rgb=(215, 145, 40),
)


def detect_system_dark_mode() -> bool:
    """自動偵測作業系統目前是否處於深色模式 (Dark Mode)。"""
    env_override = os.environ.get("VRC_PSC_SYSTEM_DARK_MODE", "").strip().lower()
    if env_override in ("1", "true", "dark", "yes"):
        return True
    if env_override in ("0", "false", "light", "no"):
        return False

    if sys.platform == "win32":
        try:
            import winreg  # type: ignore
            key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                try:
                    val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                    return int(val) == 0
                except FileNotFoundError:
                    val, _ = winreg.QueryValueEx(key, "SystemUsesLightTheme")
                    return int(val) == 0
        except Exception:
            return True

    if sys.platform == "darwin":
        try:
            proc = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            return proc.returncode == 0 and "dark" in (proc.stdout or "").strip().lower()
        except Exception:
            return True

    for env_key in ("GTK_THEME", "QT_STYLE_OVERRIDE"):
        env_val = os.environ.get(env_key, "").strip().lower()
        if env_val:
            if "light" in env_val:
                return False
            if "dark" in env_val:
                return True

    try:
        proc = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
            capture_output=True,
            text=True,
            timeout=1.0,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout:
            out = proc.stdout.strip().lower()
            if "prefer-dark" in out or "dark" in out:
                return True
            if "prefer-light" in out or "light" in out:
                return False
    except Exception:
        pass

    return True


def resolve_obs_palette(theme_mode: ThemeMode | str = ThemeMode.AUTO) -> OBSThemePalette:
    """根據選擇的 `ThemeMode` 或系統深淺色狀態回傳對應的 `OBSThemePalette`。"""
    try:
        mode = ThemeMode(theme_mode) if not isinstance(theme_mode, ThemeMode) else theme_mode
    except ValueError:
        mode = ThemeMode.AUTO

    if mode == ThemeMode.OBS_YAMI_DARK:
        return OBS_YAMI_DARK_PALETTE
    if mode == ThemeMode.OBS_LIGHT:
        return OBS_LIGHT_PALETTE
    return OBS_YAMI_DARK_PALETTE if detect_system_dark_mode() else OBS_LIGHT_PALETTE


def apply_obs_ttk_theme(
    root: Any,
    style: Any,
    palette: OBSThemePalette,
    dock_canvas: Any = None,
    video_label: Any = None,
    status_bar: Any = None,
) -> None:
    try:
        if "clam" in style.theme_names():
            style.theme_use("clam")
    except Exception:
        pass

    root.configure(bg=palette.bg_window)
    try:
        apply_win32_titlebar_dark_mode(root.winfo_id(), palette.is_dark)
    except Exception:
        pass

    root.option_add("*TCombobox*Listbox*Background", palette.bg_input)
    root.option_add("*TCombobox*Listbox*Foreground", palette.fg_primary)
    root.option_add("*TCombobox*Listbox*selectBackground", palette.accent)
    root.option_add("*TCombobox*Listbox*selectForeground", "#ffffff")

    style.configure(
        ".",
        background=palette.bg_dock,
        foreground=palette.fg_primary,
        fieldbackground=palette.bg_input,
        troughcolor=palette.bg_window,
        bordercolor=palette.border,
        darkcolor=palette.bg_dock_header,
        lightcolor=palette.bg_control,
        focuscolor=palette.accent_light,
    )
    style.configure("TPanedwindow", background=palette.bg_window)
    style.configure("Sash", sashthickness=5, gripcount=10, background=palette.border)
    style.configure("TFrame", background=palette.bg_dock)
    style.configure("Preview.TFrame", background=palette.bg_preview_well)
    style.configure(
        "TNotebook",
        background=palette.bg_window,
        bordercolor=palette.border,
        lightcolor=palette.border,
        darkcolor=palette.border,
        tabmargins=(3, 3, 3, 0),
    )
    style.configure(
        "TNotebook.Tab",
        background=palette.bg_control,
        foreground=palette.fg_secondary,
        bordercolor=palette.border,
        padding=(10, 4),
    )
    style.map(
        "TNotebook.Tab",
        background=[
            ("selected", palette.bg_dock),
            ("active", palette.bg_control_hover),
        ],
        foreground=[
            ("selected", palette.fg_primary),
            ("active", palette.fg_primary),
        ],
    )

    style.configure(
        "TLabelframe",
        background=palette.bg_dock,
        foreground=palette.fg_primary,
        bordercolor=palette.border,
        lightcolor=palette.border,
        darkcolor=palette.border,
        borderwidth=1,
        relief="solid",
    )
    style.configure(
        "TLabelframe.Label",
        background=palette.bg_dock_header,
        foreground=palette.fg_primary,
        padding=(6, 2),
    )
    style.configure("TLabel", background=palette.bg_dock, foreground=palette.fg_primary)
    style.configure(
        "Heading.TLabel",
        background=palette.bg_dock,
        foreground=palette.fg_primary,
    )
    style.configure(
        "Accent.TLabel",
        background=palette.bg_dock,
        foreground=palette.accent_light,
    )
    style.configure(
        "Secondary.TLabel",
        background=palette.bg_dock,
        foreground=palette.fg_secondary,
    )
    style.configure(
        "StatusBar.TLabel",
        background=palette.status_bg,
        foreground=palette.fg_secondary,
        bordercolor=palette.border,
        padding=(6, 3),
    )

    style.configure(
        "TButton",
        background=palette.bg_control,
        foreground=palette.fg_primary,
        bordercolor=palette.border,
        lightcolor=palette.bg_control,
        darkcolor=palette.bg_control,
        padding=(6, 3),
        relief="flat",
    )
    style.map(
        "TButton",
        background=[
            ("pressed", palette.bg_control_active),
            ("active", palette.bg_control_hover),
            ("disabled", palette.bg_dock),
        ],
        foreground=[
            ("pressed", "#ffffff"),
            ("active", palette.fg_primary),
            ("disabled", palette.fg_disabled),
        ],
    )

    style.configure(
        "WorkspaceTab.TButton",
        background=palette.bg_control,
        foreground=palette.fg_secondary,
        bordercolor=palette.border,
        padding=(10, 2),
    )
    style.map(
        "WorkspaceTab.TButton",
        background=[
            ("active", palette.bg_control_hover),
            ("pressed", palette.bg_control_active),
        ],
        foreground=[
            ("active", palette.fg_primary),
            ("pressed", "#ffffff"),
        ],
    )
    style.configure(
        "WorkspaceTabActive.TButton",
        background=palette.accent,
        foreground="#ffffff",
        bordercolor=palette.accent_light,
        padding=(10, 2),
    )
    style.map(
        "WorkspaceTabActive.TButton",
        background=[
            ("active", palette.accent_light),
            ("pressed", palette.accent_light),
        ],
        foreground=[("active", "#ffffff"), ("pressed", "#ffffff")],
    )

    style.configure(
        "Accent.TButton",
        background=palette.accent,
        foreground="#ffffff",
        bordercolor=palette.accent_light,
        padding=(6, 3),
    )

    style.configure(
        "PluginTab.TButton",
        background=palette.bg_control,
        foreground=palette.fg_secondary,
        padding=(8, 2),
    )
    style.map(
        "PluginTab.TButton",
        background=[
            ("active", palette.bg_control_hover),
            ("pressed", palette.bg_control_active),
        ],
        foreground=[
            ("active", palette.fg_primary),
            ("pressed", "#ffffff"),
        ],
    )
    style.configure(
        "PluginTabActive.TButton",
        background=palette.accent,
        foreground="#ffffff",
        bordercolor=palette.accent_light,
        padding=(8, 2),
    )
    style.map(
        "PluginTabActive.TButton",
        background=[
            ("active", palette.accent_light),
            ("pressed", palette.accent_light),
        ],
        foreground=[("active", "#ffffff"), ("pressed", "#ffffff")],
    )
    style.map(
        "Accent.TButton",
        background=[
            ("pressed", palette.accent_light),
            ("active", palette.accent_light),
        ],
        foreground=[("pressed", "#ffffff"), ("active", "#ffffff")],
    )

    style.configure(
        "TCheckbutton",
        background=palette.bg_dock,
        foreground=palette.fg_primary,
        indicatorbackground=palette.bg_input,
        indicatorforeground=palette.accent_light,
    )
    style.map(
        "TCheckbutton",
        background=[("active", palette.bg_dock)],
        foreground=[("disabled", palette.fg_disabled)],
        indicatorbackground=[
            ("selected", palette.accent),
            ("active", palette.bg_control_hover),
        ],
    )
    style.configure(
        "TRadiobutton",
        background=palette.bg_dock,
        foreground=palette.fg_primary,
        indicatorbackground=palette.bg_input,
        indicatorforeground=palette.accent_light,
    )
    style.map(
        "TRadiobutton",
        background=[("active", palette.bg_dock)],
        foreground=[("disabled", palette.fg_disabled)],
        indicatorbackground=[
            ("selected", palette.accent),
            ("active", palette.bg_control_hover),
        ],
    )

    style.configure(
        "TEntry",
        fieldbackground=palette.bg_input,
        foreground=palette.fg_primary,
        insertcolor=palette.fg_primary,
        bordercolor=palette.border,
        lightcolor=palette.border,
        darkcolor=palette.border,
        padding=(4, 2),
    )

    style.configure(
        "TCombobox",
        fieldbackground=palette.bg_input,
        background=palette.bg_control,
        foreground=palette.fg_primary,
        arrowcolor=palette.fg_primary,
        bordercolor=palette.border,
        lightcolor=palette.border,
        darkcolor=palette.border,
        padding=(4, 2),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", palette.bg_input), ("disabled", palette.bg_dock)],
        background=[("active", palette.bg_control_hover), ("readonly", palette.bg_control)],
        foreground=[("readonly", palette.fg_primary), ("disabled", palette.fg_disabled)],
        selectbackground=[("readonly", palette.bg_input)],
        selectforeground=[("readonly", palette.fg_primary)],
    )

    style.configure(
        "Horizontal.TScale",
        background=palette.bg_dock,
        troughcolor=palette.bg_input,
        bordercolor=palette.border,
        lightcolor=palette.accent,
        darkcolor=palette.accent,
    )
    style.map(
        "Horizontal.TScale",
        background=[("active", palette.accent_light), ("!disabled", palette.accent), ("disabled", palette.fg_disabled)],
        troughcolor=[("disabled", palette.bg_window)],
    )

    for scrollbar_style in (
        "Vertical.TScrollbar",
        "Horizontal.TScrollbar",
    ):
        style.configure(
            scrollbar_style,
            background=palette.bg_control,
            troughcolor=palette.bg_window,
            bordercolor=palette.border,
            arrowcolor=palette.fg_secondary,
        )
        style.map(
            scrollbar_style,
            background=[
                ("disabled", palette.bg_dock),
                ("active", palette.bg_control_hover),
                ("pressed", palette.accent),
            ],
            troughcolor=[
                ("disabled", palette.bg_window),
                ("active", palette.bg_window),
                ("pressed", palette.bg_window),
            ],
            arrowcolor=[
                ("disabled", palette.fg_disabled),
                ("active", palette.fg_primary),
                ("pressed", "#ffffff"),
            ],
        )
    style.configure(
        "Treeview",
        background=palette.bg_input,
        fieldbackground=palette.bg_input,
        foreground=palette.fg_primary,
        bordercolor=palette.border,
        lightcolor=palette.border,
        darkcolor=palette.border,
        rowheight=25,
    )
    style.map(
        "Treeview",
        background=[("selected", palette.accent)],
        foreground=[("selected", "#ffffff")],
    )
    style.configure(
        "Treeview.Heading",
        background=palette.bg_dock_header,
        foreground=palette.fg_primary,
        bordercolor=palette.border,
        padding=(5, 3),
    )

    if dock_canvas is not None:
        dock_canvas.configure(bg=palette.bg_window)
    if video_label is not None:
        video_label.configure(bg=palette.bg_preview_well)
    if status_bar is not None:
        status_bar.configure(style="StatusBar.TLabel")

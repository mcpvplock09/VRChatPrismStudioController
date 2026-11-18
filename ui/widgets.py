from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any, Callable, Iterable


class PositionScale(ttk.Scale):
    """A scale whose primary click jumps to the clicked position."""

    def __init__(self, parent: tk.Misc, **kwargs: Any) -> None:
        super().__init__(parent, **kwargs)
        self._position_dragging = False
        self.bind("<ButtonPress-1>", self._press, add="+")
        self.bind("<B1-Motion>", self._drag, add="+")
        self.bind("<ButtonRelease-1>", self._release, add="+")

    def _press(self, event: tk.Event) -> str:
        if self.instate(("disabled",)):
            return "break"
        self.focus_set()
        self._position_dragging = True
        self.set(self._pointer_value(event))
        return "break"

    def _drag(self, event: tk.Event) -> str:
        if self._position_dragging and not self.instate(("disabled",)):
            self.set(self._pointer_value(event))
        return "break"

    def _release(self, _event: tk.Event) -> str:
        self._position_dragging = False
        return "break"

    def _pointer_value(self, event: tk.Event) -> float:
        if self.identify(event.x, event.y):
            return float(self.get(event.x, event.y))
        start = float(self.cget("from"))
        end = float(self.cget("to"))
        if str(self.cget("orient")) == "vertical":
            extent = max(1, self.winfo_height() - 1)
            fraction = event.y / extent
        else:
            extent = max(1, self.winfo_width() - 1)
            fraction = event.x / extent
        fraction = max(0.0, min(1.0, fraction))
        return start + (end - start) * fraction


class CyclicPositionScale(PositionScale):
    """Horizontal scale that wraps once the pointer crosses either edge."""

    def _pointer_value(self, event: tk.Event) -> float:
        start = float(self.cget("from"))
        end = float(self.cget("to"))
        orient = str(self.cget("orient"))
        if orient == "vertical":
            return super()._pointer_value(event)
        extent = max(1, self.winfo_width() - 1)
        fraction = event.x / extent
        if 0.0 <= event.x <= extent:
            fraction = max(0.0, min(1.0, fraction))
        else:
            fraction %= 1.0
        return start + (end - start) * fraction


class AdaptivePreviewWorkspace(ttk.Frame):
    """Keep a preview pane beside scrollable details, stacking when narrow."""

    BREAKPOINT = 360
    COMPACT_HEIGHT = 170

    def __init__(self, parent: tk.Misc, **kwargs: Any) -> None:
        super().__init__(parent, **kwargs)
        self.preview: tk.Widget | None = None
        self.detail: tk.Widget | None = None
        self._preview_visible = True
        self._side_by_side = True
        self._layout_mode = ""
        self._layout_width = 0
        self._preview_width = 0
        self.bind("<Configure>", self._on_configure)

    def set_panes(
        self,
        preview: tk.Widget,
        detail: tk.Widget,
    ) -> None:
        self.preview = preview
        self.detail = detail
        self._layout_mode = ""
        self.layout_now()

    def set_preview_visible(self, visible: bool) -> None:
        self._preview_visible = bool(visible)
        self._layout_mode = ""
        self.layout_now()

    def layout_now(self) -> None:
        if self.preview is None or self.detail is None:
            return
        width = max(1, self.winfo_width())
        self._layout(width)

    @classmethod
    def preview_width(cls, width: int) -> int:
        if width >= 560:
            return 220
        if width >= 420:
            return 180
        return 150

    def _on_configure(self, event: tk.Event) -> None:
        self._layout(int(event.width))

    def _layout(self, width: int) -> None:
        preview = self.preview
        detail = self.detail
        if preview is None or detail is None:
            return
        if not self._preview_visible:
            if self._layout_mode == "hidden":
                return
            self._layout_mode = "hidden"
            self._side_by_side = False
            for child in (preview, detail):
                child.grid_forget()
            for column in (0, 1):
                self.columnconfigure(column, weight=0, minsize=0)
            for row in (0, 1):
                self.rowconfigure(row, weight=0, minsize=0)
            self.columnconfigure(0, weight=1)
            self.rowconfigure(0, weight=1)
            detail.grid(
                row=0,
                column=0,
                sticky="nsew",
            )
            return
        if width < self.BREAKPOINT:
            if self._layout_mode == "narrow":
                if width != self._layout_width:
                    preview.configure(width=max(1, width))
                    self._layout_width = width
                return
            self._layout_mode = "narrow"
            self._side_by_side = False
            self._layout_width = width
            for child in (preview, detail):
                child.grid_forget()
            for column in (0, 1):
                self.columnconfigure(column, weight=0, minsize=0)
            for row in (0, 1):
                self.rowconfigure(row, weight=0, minsize=0)
            preview.grid_propagate(False)
            preview.configure(
                width=max(1, width),
                height=self.COMPACT_HEIGHT,
            )
            self.columnconfigure(0, weight=1)
            self.rowconfigure(0, minsize=self.COMPACT_HEIGHT)
            self.rowconfigure(1, weight=1)
            preview.grid(
                row=0,
                column=0,
                sticky="nsew",
                pady=(0, 3),
            )
            detail.grid(
                row=1,
                column=0,
                sticky="nsew",
            )
            return
        preview_width = self.preview_width(width)
        if self._layout_mode == "side":
            if preview_width != self._preview_width:
                self._preview_width = preview_width
                preview.configure(width=preview_width)
                self.columnconfigure(0, minsize=preview_width)
            return
        self._layout_mode = "side"
        self._side_by_side = True
        self._preview_width = preview_width
        for child in (preview, detail):
            child.grid_forget()
        for column in (0, 1):
            self.columnconfigure(column, weight=0, minsize=0)
        for row in (0, 1):
            self.rowconfigure(row, weight=0, minsize=0)
        preview.grid_propagate(False)
        preview.configure(
            width=preview_width,
            height=1,
        )
        self.columnconfigure(
            0,
            minsize=self.preview_width(width),
        )
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        preview.grid(
            row=0,
            column=0,
            sticky="nsew",
            padx=(0, 4),
        )
        detail.grid(
            row=0,
            column=1,
            sticky="nsew",
        )


class VerticalScrolledFrame(ttk.Frame):
    """A reusable vertical scroll area with a ttk content body."""

    def __init__(self, parent: tk.Misc, **kwargs: Any) -> None:
        super().__init__(parent, **kwargs)
        style = ttk.Style(self)
        canvas_bg = style.lookup("TFrame", "background") or self.cget(
            "background"
        )
        self.canvas = tk.Canvas(
            self,
            highlightthickness=0,
            borderwidth=0,
            bg=canvas_bg,
        )
        self._bbox_after_id: str | None = None
        self.scrollbar = ttk.Scrollbar(
            self,
            orient=tk.VERTICAL,
            command=self.canvas.yview,
        )
        self.body = ttk.Frame(self.canvas)
        self.window_id = self.canvas.create_window(
            (0, 0),
            window=self.body,
            anchor="nw",
        )
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.body.bind("<Configure>", self._on_body_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.body.bind("<MouseWheel>", self._on_mousewheel)

    def apply_palette(self, palette: Any) -> None:
        self.canvas.configure(
            bg=palette.bg_dock,
            highlightbackground=palette.border,
        )

    def _on_body_configure(self, _event: tk.Event) -> None:
        if self._bbox_after_id is None:
            self._bbox_after_id = self.after_idle(self._refresh_scrollregion)

    def _refresh_scrollregion(self) -> None:
        self._bbox_after_id = None
        try:
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        except tk.TclError:
            pass

    def _on_canvas_configure(self, event: tk.Event) -> None:
        self.canvas.itemconfigure(self.window_id, width=event.width)

    def _on_mousewheel(self, event: tk.Event) -> str | None:
        if int(getattr(event, "state", 0) or 0) & 0x0004:
            return None
        delta = int(getattr(event, "delta", 0) or 0)
        if not delta:
            number = getattr(event, "num", None)
            delta = 120 if number == 4 else -120 if number == 5 else 0
        if not delta:
            return None
        self.canvas.yview_scroll(-1 if delta > 0 else 1, "units")
        return "break"


class ScrollableTabStrip(ttk.Frame):
    """A compact horizontal tab row with overflow buttons."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        label_key: str,
        label: str,
        on_select: Callable[[str], None],
    ) -> None:
        super().__init__(parent)
        style = ttk.Style(self)
        self.label_key = label_key
        self.on_select = on_select
        self._items: tuple[tuple[str, str], ...] = ()
        self._active_id = ""
        self._buttons: dict[str, ttk.Button] = {}

        self.label = ttk.Label(
            self,
            text=label,
            width=8,
            style="Secondary.TLabel",
        )
        self.label.pack(side=tk.LEFT, padx=(3, 2))
        self.previous_button = ttk.Button(
            self,
            text="‹",
            width=2,
            command=lambda: self.canvas.xview_scroll(-1, "units"),
        )
        self.previous_button.pack(side=tk.LEFT, padx=1)
        self.canvas = tk.Canvas(
            self,
            height=32,
            highlightthickness=0,
            borderwidth=0,
            bg=style.lookup("TFrame", "background")
            or self.cget("background"),
        )
        self.canvas.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.inner = ttk.Frame(self.canvas)
        self.window_id = self.canvas.create_window(
            (0, 0),
            window=self.inner,
            anchor="nw",
        )
        self.next_button = ttk.Button(
            self,
            text="›",
            width=2,
            command=lambda: self.canvas.xview_scroll(1, "units"),
        )
        self.next_button.pack(side=tk.LEFT, padx=(1, 3))
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)

    def set_items(
        self,
        items: Iterable[tuple[str, str]],
        active_id: str,
        *,
        label: str | None = None,
    ) -> None:
        self._items = tuple(items)
        self._active_id = active_id
        if label is not None:
            self.label.configure(text=label)
        for child in self.inner.winfo_children():
            child.destroy()
        self._buttons.clear()
        for item_id, text in self._items:
            button = ttk.Button(
                self.inner,
                text=text,
                command=lambda value=item_id: self.on_select(value),
                style=(
                    "PluginTabActive.TButton"
                    if item_id == active_id
                    else "PluginTab.TButton"
                ),
            )
            button.pack(side=tk.LEFT, padx=(0, 3), pady=1)
            self._buttons[item_id] = button
        self.after_idle(self._ensure_active_visible)

    def set_active(self, active_id: str) -> None:
        self._active_id = active_id
        for item_id, button in self._buttons.items():
            button.configure(
                style=(
                    "PluginTabActive.TButton"
                    if item_id == active_id
                    else "PluginTab.TButton"
                )
            )
        self.after_idle(self._ensure_active_visible)

    def apply_palette(self, palette: Any) -> None:
        self.canvas.configure(bg=palette.bg_dock)

    def _on_inner_configure(self, _event: tk.Event) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event: tk.Event) -> None:
        self.canvas.itemconfigure(self.window_id, height=event.height)

    def _ensure_active_visible(self) -> None:
        button = self._buttons.get(self._active_id)
        if button is None:
            return
        try:
            self.canvas.update_idletasks()
            total = max(1, self.inner.winfo_width())
            x = max(0, button.winfo_x())
            width = max(1, button.winfo_width())
            view_width = max(1, self.canvas.winfo_width())
            left = int(self.canvas.canvasx(0))
            if x < left:
                self.canvas.xview_moveto(x / total)
            elif x + width > left + view_width:
                self.canvas.xview_moveto(
                    max(0.0, (x + width - view_width) / total)
                )
        except tk.TclError:
            pass

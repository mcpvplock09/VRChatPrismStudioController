from __future__ import annotations

import logging
from pathlib import Path
import threading
import tkinter as tk
from tkinter import ttk
from typing import Any, Callable, Sequence

from core.plugins.api import (
    OscValue,
    PluginManifest,
    PluginRuntime,
)
from core.plugins.registry import PluginLoadError, PluginRegistry
from ui.widgets import ScrollableTabStrip

logger = logging.getLogger(__name__)


class _PluginHostAdapter:
    """PluginHost facade scoped to one plugin namespace."""

    def __init__(self, workspace: "PluginWorkspace", plugin_id: str) -> None:
        self._workspace = workspace
        self.plugin_id = plugin_id

    def send_parameter(self, address: str, value: OscValue) -> None:
        self._workspace.send_parameter(address, value)

    def send_parameters(
        self,
        messages: Sequence[tuple[str, OscValue]],
    ) -> None:
        self._workspace.send_parameters(messages)

    def schedule_ui(self, delay_ms: int, callback: Callable[[], None]) -> str:
        return self._workspace.schedule_ui(delay_ms, callback)

    def cancel_ui(self, after_id: str | None) -> None:
        self._workspace.cancel_ui(after_id)

    def plugin_data_dir(self, plugin_id: str) -> Path:
        return self._workspace.plugin_data_dir(plugin_id)

    def translate(self, key: str, **values: Any) -> str:
        return self._workspace.translator_for(self.plugin_id).translate(
            key,
            **values,
        )

    def get_plugin_page(self, plugin_id: str, default: str) -> str:
        return self._workspace.get_plugin_page(plugin_id, default)

    def set_plugin_page(self, plugin_id: str, page_id: str) -> None:
        self._workspace.set_plugin_page(plugin_id, page_id)


class PluginWorkspace(ttk.Frame):
    """Generic plugin navigation and lifecycle host."""

    def __init__(self, parent: tk.Misc, app: Any) -> None:
        super().__init__(parent)
        self.app = app
        self._ui_thread_id = threading.get_ident()
        self.registry = PluginRegistry.discover()
        self.errors: list[PluginLoadError] = list(self.registry.errors)
        self.runtimes: dict[str, PluginRuntime] = {}
        self._views: dict[str, tk.Widget] = {}
        self._active_plugin = ""
        self._shutdown_plugins: set[str] = set()

        for manifest in self.registry.manifests:
            try:
                locale_errors = self.app.translator.register_plugin_locales(
                    manifest.plugin_id,
                    self.app.paths.plugin_locales_dir(manifest.plugin_id),
                )
                if locale_errors:
                    self.errors.append(
                        PluginLoadError(
                            manifest.plugin_id,
                            "; ".join(locale_errors),
                        )
                    )
                runtime = manifest.factory(
                    _PluginHostAdapter(self, manifest.plugin_id)
                )
                runtime_errors = self._validate_runtime(runtime, manifest)
                if runtime_errors:
                    self.errors.append(
                        PluginLoadError(
                            manifest.plugin_id,
                            "; ".join(runtime_errors),
                        )
                    )
                    continue
                self.runtimes[manifest.plugin_id] = runtime
            except Exception as exc:
                self.errors.append(
                    PluginLoadError(manifest.plugin_id, str(exc))
                )

        self.plugin_strip = ScrollableTabStrip(
            self,
            label_key="plugins.plugin_label",
            label=self.translate("plugins.plugin_label"),
            on_select=self.select_plugin,
        )
        self.plugin_strip.pack(fill=tk.X, padx=3, pady=(3, 2))
        self.content = ttk.Frame(self)
        self.content.pack(fill=tk.BOTH, expand=True, padx=3, pady=(0, 3))
        self.content.columnconfigure(0, weight=1)
        self.content.rowconfigure(0, weight=1)
        self.empty_label = ttk.Label(
            self.content,
            text=self.translate("plugins.empty"),
            style="Secondary.TLabel",
            anchor="center",
        )
        self.error_label = ttk.Label(
            self,
            text="",
            style="Secondary.TLabel",
            anchor="w",
        )
        self.error_label.pack(fill=tk.X, padx=6)

        self.app.camera.add_parameter_listener(self._on_incoming_osc)
        self._refresh_navigation()
        self._refresh_error_text()

    @staticmethod
    def _validate_runtime(
        runtime: PluginRuntime,
        manifest: PluginManifest,
    ) -> list[str]:
        errors: list[str] = []
        runtime_manifest = getattr(runtime, "manifest", None)
        if runtime_manifest is None:
            errors.append("runtime is missing manifest")
        elif runtime_manifest.plugin_id != manifest.plugin_id:
            errors.append(
                f"runtime manifest plugin_id mismatch: "
                f"{runtime_manifest.plugin_id!r}"
            )
        for method_name in (
            "build_view",
            "on_osc",
            "on_ui_event",
            "restore_state",
            "on_avatar_change",
            "refresh_texts",
            "apply_theme",
            "shutdown",
        ):
            if not callable(getattr(runtime, method_name, None)):
                errors.append(f"runtime is missing {method_name}()")
        return errors

    def translator_for(self, plugin_id: str) -> Any:
        return self.app.translator.for_plugin(plugin_id)

    def on_listener_started(self) -> None:
        self.app.root.after_idle(self._restore_states)

    def drain_event(self, event: str, value: Any) -> None:
        if event == "plugin_osc":
            plugin_id, address, incoming = value
            runtime = self.runtimes.get(str(plugin_id))
            if runtime is not None:
                try:
                    runtime.on_ui_event(str(address), incoming)
                except Exception:
                    logger.exception(
                        "Plugin %s failed in on_ui_event",
                        plugin_id,
                    )
        elif event == "plugin_avatar_change":
            avatar_id = str(value or "")
            for runtime in self.runtimes.values():
                try:
                    runtime.on_avatar_change(avatar_id)
                except Exception:
                    logger.exception("Plugin failed in on_avatar_change")

    def select_plugin(self, plugin_id: str) -> None:
        manifest = self.registry.find(plugin_id)
        runtime = self.runtimes.get(plugin_id)
        if manifest is None or runtime is None:
            return
        self._active_plugin = plugin_id
        self.app.config.plugins.active_plugin = plugin_id
        self.plugin_strip.set_active(plugin_id)
        for view in self._views.values():
            view.grid_remove()
        view = self._views.get(plugin_id)
        if view is None:
            try:
                view = runtime.build_view(self.content)
                self._views[plugin_id] = view
                palette = getattr(self.app, "palette", None)
                if palette is not None:
                    runtime.apply_theme(palette)
            except Exception as exc:
                self.errors.append(PluginLoadError(plugin_id, str(exc)))
                self._refresh_error_text()
                return
        view.grid(row=0, column=0, sticky="nsew")
        self.empty_label.grid_remove()
        self.app._schedule_save()

    def refresh_texts(self) -> None:
        self._refresh_navigation()
        self.empty_label.configure(text=self.translate("plugins.empty"))
        self._refresh_error_text()
        for plugin_id, runtime in self.runtimes.items():
            try:
                runtime.refresh_texts()
            except Exception:
                logger.exception(
                    "Plugin %s failed in refresh_texts",
                    plugin_id,
                )

    def apply_theme(self, palette: Any) -> None:
        self.plugin_strip.apply_palette(palette)
        for plugin_id, runtime in self.runtimes.items():
            try:
                runtime.apply_theme(palette)
            except Exception:
                logger.exception(
                    "Plugin %s failed in apply_theme",
                    plugin_id,
                )

    def shutdown(self) -> None:
        try:
            self.app.camera.remove_parameter_listener(self._on_incoming_osc)
        except Exception:
            pass
        for plugin_id, runtime in self.runtimes.items():
            if plugin_id in self._shutdown_plugins:
                continue
            self._shutdown_plugins.add(plugin_id)
            try:
                runtime.shutdown()
            except Exception:
                logger.exception(
                    "Plugin %s failed in shutdown",
                    plugin_id,
                )

    def send_parameter(self, address: str, value: OscValue) -> None:
        self.app.camera.send_parameter(address, value)

    def send_parameters(
        self,
        messages: Sequence[tuple[str, OscValue]],
    ) -> None:
        self.app.camera.send_parameters(messages)

    def schedule_ui(self, delay_ms: int, callback: Callable[[], None]) -> str:
        if threading.get_ident() != self._ui_thread_id:
            logger.error(
                "schedule_ui called from a non-UI thread; "
                "plugin must use on_ui_event() instead"
            )
            return ""
        return self.app.root.after(delay_ms, callback)

    def cancel_ui(self, after_id: str | None) -> None:
        if not after_id:
            return
        try:
            self.app.root.after_cancel(after_id)
        except tk.TclError:
            pass

    def plugin_data_dir(self, plugin_id: str) -> Path:
        root = self.app.paths.plugin_data_dir.resolve()
        path = (root / plugin_id).resolve()
        if path == root or root not in path.parents:
            raise ValueError("plugin id escapes the plugin data directory")
        path.mkdir(parents=True, exist_ok=True)
        return path

    def translate(self, key: str, **values: Any) -> str:
        return self.app.tr(key, **values)

    def get_plugin_page(self, plugin_id: str, default: str) -> str:
        value = self.app.config.plugins.plugin_pages.get(plugin_id, default)
        return value if isinstance(value, str) and value else default

    def set_plugin_page(self, plugin_id: str, page_id: str) -> None:
        self.app.config.plugins.plugin_pages[plugin_id] = page_id
        self.app._schedule_save()

    def _refresh_navigation(self) -> None:
        manifests = tuple(
            manifest
            for manifest in self.registry.manifests
            if manifest.plugin_id in self.runtimes
        )
        if not manifests:
            self.plugin_strip.set_items(
                (),
                "",
                label=self.translate("plugins.plugin_label"),
            )
            for view in self._views.values():
                view.grid_remove()
            self.empty_label.grid(row=0, column=0, sticky="nsew")
            return
        requested_plugin = self.app.config.plugins.active_plugin
        plugin_id = (
            requested_plugin
            if any(item.plugin_id == requested_plugin for item in manifests)
            else manifests[0].plugin_id
            if manifests
            else ""
        )
        self._refresh_plugin_strip(manifests, plugin_id)
        if plugin_id:
            self.select_plugin(plugin_id)
        else:
            self.empty_label.grid(row=0, column=0, sticky="nsew")

    def _refresh_plugin_strip(
        self,
        manifests: Sequence[PluginManifest],
        selected: str,
    ) -> None:
        self.plugin_strip.set_items(
            (
                (
                    manifest.plugin_id,
                    self.translator_for(manifest.plugin_id).translate(
                        manifest.label_key
                    ),
                )
                for manifest in manifests
            ),
            selected,
            label=self.translate("plugins.plugin_label"),
        )

    def _refresh_error_text(self) -> None:
        if not self.errors:
            self.error_label.configure(text="")
            return
        self.error_label.configure(
            text=self.translate(
                "plugins.load_errors",
                count=len(self.errors),
            )
        )

    def _restore_states(self) -> None:
        for runtime in self.runtimes.values():
            try:
                runtime.restore_state()
            except Exception:
                pass

    def _on_incoming_osc(
        self,
        address: str,
        args: Sequence[Any],
    ) -> bool:
        if address == "/avatar/change":
            avatar_id = str(args[0]) if args else ""
            self.app._service_queue.put(
                ("plugin_avatar_change", avatar_id)
            )
            return True
        if not args:
            return False
        handled = False
        for plugin_id, runtime in tuple(self.runtimes.items()):
            try:
                if runtime.on_osc(address, args):
                    self.app._service_queue.put(
                        ("plugin_osc", (plugin_id, address, args[0]))
                    )
                    handled = True
            except Exception:
                continue
        return handled

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol, Sequence, runtime_checkable


OscValue = bool | int | float


@runtime_checkable
class PluginHost(Protocol):
    """Services exposed by the main application to built-in plugins."""

    def send_parameter(self, address: str, value: OscValue) -> None:
        """Send one VRChat avatar parameter value."""

    def send_parameters(
        self,
        messages: Sequence[tuple[str, OscValue]],
    ) -> None:
        """Send avatar parameter values in one ordered OSC bundle."""

    def schedule_ui(self, delay_ms: int, callback: Callable[[], None]) -> str:
        """Schedule work on the Tk main thread and return its after id.

        Must only be called from the Tk main thread. Plugins receiving OSC
        on the receiver thread must go through on_ui_event() instead.
        """

    def cancel_ui(self, after_id: str | None) -> None:
        """Cancel a previously scheduled UI callback."""

    def plugin_data_dir(self, plugin_id: str) -> Path:
        """Return the writable data directory for one plugin."""

    def translate(self, key: str, **values: Any) -> str:
        """Translate a plugin-relative key inside this plugin's namespace.

        The host composes the full plugins.<plugin_id>.<key> namespace, so
        plugins must not read locale files or manage languages themselves.
        """

    def get_plugin_page(self, plugin_id: str, default: str) -> str:
        """Return the persisted local page for a plugin."""

    def set_plugin_page(self, plugin_id: str, page_id: str) -> None:
        """Persist the selected local page for a plugin."""


@runtime_checkable
class PluginRuntime(Protocol):
    """Controller and view lifecycle for one built-in plugin."""

    manifest: "PluginManifest"

    def build_view(self, parent: Any) -> Any:
        """Build and return the plugin's Tk widget."""

    def on_osc(self, address: str, args: Sequence[Any]) -> bool:
        """Consume one incoming OSC message from the receiver thread."""

    def on_ui_event(self, address: str, value: Any) -> None:
        """Apply a queued OSC update on the Tk main thread."""

    def restore_state(self) -> None:
        """Re-send the last known plugin state after OSC becomes available."""

    def on_avatar_change(self, avatar_id: str) -> None:
        """React to VRChat loading a new local avatar."""

    def refresh_texts(self) -> None:
        """Refresh localized text in the plugin view."""

    def apply_theme(self, palette: Any) -> None:
        """Apply the current application palette to custom widgets."""

    def shutdown(self) -> None:
        """Flush data and release plugin resources."""


PluginFactory = Callable[[PluginHost], PluginRuntime]


@dataclass(frozen=True, slots=True)
class PluginManifest:
    """Immutable plugin registration metadata."""

    plugin_id: str
    label_key: str
    version: str
    order: int
    factory: PluginFactory
    self_test: Callable[[], Sequence[str]] | None = None

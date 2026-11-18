from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Sequence

from core.plugins.api import PluginManifest, PluginRuntime


REQUIRED_RUNTIME_METHODS = (
    "build_view",
    "on_osc",
    "on_ui_event",
    "restore_state",
    "on_avatar_change",
    "refresh_texts",
    "apply_theme",
    "shutdown",
)


class PluginHostProbe:
    """No-op PluginHost used by headless contract checks."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.sent: list[tuple[str, Any]] = []
        self.scheduled: list[str] = []
        self.cancelled: list[str] = []
        self.pages: dict[str, str] = {}
        self._counter = 0

    def send_parameter(self, address: str, value: Any) -> None:
        if not address.startswith("/avatar/parameters/"):
            raise ValueError("invalid avatar parameter address")
        self.sent.append((address, value))

    def send_parameters(
        self,
        messages: Sequence[tuple[str, Any]],
    ) -> None:
        for address, value in messages:
            self.send_parameter(address, value)

    def schedule_ui(self, delay_ms: int, callback: Callable[[], None]) -> str:
        self._counter += 1
        after_id = f"probe-{self._counter}"
        self.scheduled.append(after_id)
        return after_id

    def cancel_ui(self, after_id: str | None) -> None:
        if after_id:
            self.cancelled.append(after_id)

    def plugin_data_dir(self, plugin_id: str) -> Path:
        path = (self.root / plugin_id).resolve()
        if path.parent != self.root.resolve():
            raise ValueError("plugin id escapes the data directory")
        path.mkdir(parents=True, exist_ok=True)
        return path

    def translate(self, key: str, **values: Any) -> str:
        return key

    def get_plugin_page(self, plugin_id: str, default: str) -> str:
        return self.pages.get(plugin_id, default)

    def set_plugin_page(self, plugin_id: str, page_id: str) -> None:
        self.pages[plugin_id] = page_id


def check_runtime_contract(
    manifest: PluginManifest,
    probe: PluginHostProbe,
) -> list[str]:
    """Instantiate a plugin runtime with a probe host and validate it."""
    errors: list[str] = []
    runtime: PluginRuntime | None = None
    try:
        runtime = manifest.factory(probe)
    except Exception as exc:
        errors.append(f"factory failed: {exc}")
        return errors
    runtime_manifest = getattr(runtime, "manifest", None)
    if runtime_manifest is None:
        errors.append("runtime is missing manifest")
    elif runtime_manifest.plugin_id != manifest.plugin_id:
        errors.append(
            f"runtime manifest plugin_id mismatch: "
            f"{runtime_manifest.plugin_id!r}"
        )
    for method_name in REQUIRED_RUNTIME_METHODS:
        if not callable(getattr(runtime, method_name, None)):
            errors.append(f"runtime is missing {method_name}()")
    try:
        runtime.on_osc("/avatar/parameters/unmapped", [1.0])
    except Exception as exc:
        errors.append(f"on_osc raised for unknown address: {exc}")
    try:
        runtime.shutdown()
        runtime.shutdown()
    except Exception as exc:
        errors.append(f"shutdown raised: {exc}")
    return errors


def check_plugin_manifests(
    manifests: Sequence[PluginManifest],
    probe_root: Path,
) -> list[str]:
    errors: list[str] = []
    for manifest in manifests:
        if manifest.self_test is not None:
            try:
                plugin_errors = list(manifest.self_test())
            except Exception as exc:
                plugin_errors = [f"self_test raised: {exc}"]
            errors.extend(
                f"{manifest.plugin_id}: {message}"
                for message in plugin_errors
            )
        probe = PluginHostProbe(probe_root)
        errors.extend(
            f"{manifest.plugin_id}: {message}"
            for message in check_runtime_contract(manifest, probe)
        )
    return errors

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import time

from core.camera.calibration import LensCalibrationConfig
from core.config.store import ConfigStore
from core.i18n import Translator
from core.logging_setup import configure_logging
from core.paths import AppPaths


APP_VERSION = "2.7.1"


def _protect_stdout() -> None:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _enable_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def headless_self_test() -> int:
    from core.camera.controller import CameraController
    from core.camera.osc_codec import decode_osc_packet, encode_osc_message
    from core.camera.registry import (
        clear_adapter_cache,
        get_camera_adapter,
    )
    from core.camera.types import ClientCameraType
    from core.capture.types import NormalizedCrop
    from core.capture.window import HAS_WINDOWS_CAPTURE
    from core.plugins.probe import check_plugin_manifests
    from core.plugins.registry import PluginRegistry

    started = time.perf_counter()
    paths = AppPaths.discover()
    registry = PluginRegistry.discover()
    plugin_ids = [item.plugin_id for item in registry.manifests]
    errors = Translator.validate_catalogues(
        paths.lang_dir,
        plugin_ids=plugin_ids,
    )
    for plugin_id in plugin_ids:
        errors.extend(
            f"locales.{message}"
            for message in Translator.validate_plugin_locales(
                plugin_id,
                paths.plugin_locales_dir(plugin_id),
            )
        )
    errors.extend(
        f"registry: {item.module_name}: {item.error}"
        for item in registry.errors
    )
    if not registry.manifests:
        errors.append("no built-in plugins discovered")
    calibration = LensCalibrationConfig()
    if not 49.0 < calibration.radial_to_focal_mm(0.4441) < 51.0:
        errors.append("lens calibration failed")
    packet = encode_osc_message("/test/value", 1.25)
    decoded = decode_osc_packet(packet)
    if not decoded or decoded[0][0] != "/test/value":
        errors.append("OSC round-trip failed")
    clear_adapter_cache()
    vl2_schema = get_camera_adapter(
        ClientCameraType.VIRTUALLENS2
    ).settings_schema()
    integral_schema = get_camera_adapter(
        ClientCameraType.INTEGRAL
    ).settings_schema()
    vl2_fields = {field.key for field in vl2_schema.fields}
    integral_fields = {field.key for field in integral_schema.fields}
    if "resolution" not in vl2_fields or "resolution" in integral_fields:
        errors.append("adapter settings schema failed")
    crop = NormalizedCrop.from_values((0.6, 0.1, 0.9, 0.4))
    if crop.pixel_rect(1920, 1080)[2] <= crop.pixel_rect(1920, 1080)[0]:
        errors.append("normalized crop failed")
    if not HAS_WINDOWS_CAPTURE:
        errors.append("Windows Graphics Capture dependency missing")
    with tempfile.TemporaryDirectory(
        prefix="vrcpsc-plugin-probe-"
    ) as probe_dir:
        errors.extend(
            check_plugin_manifests(
                registry.manifests,
                Path(probe_dir),
            )
        )
    clear_adapter_cache()
    del CameraController, ClientCameraType
    elapsed = (time.perf_counter() - started) * 1000.0
    if errors:
        for error in errors:
            print(f"[SelfTest] ERROR: {error}")
        return 1
    print(
        f"[SelfTest] version={APP_VERSION} "
        f"languages=4 osc=ok camera=ok capture=ok plugins=ok "
        f"elapsed_ms={elapsed:.1f}"
    )
    return 0


def config_migration_test() -> int:
    paths = AppPaths.discover()
    with tempfile.TemporaryDirectory(prefix="vrcpsc-config-") as temp_dir:
        source = Path(temp_dir) / "config.json"
        source.write_text(
            '{"schema_version":1,"camera_type":"VirtualLens2",'
            '"vrchat_password":"must-not-survive","world_name_cache":{"x":"y"},'
            '"photo_dir":"C:\\\\Photos","ai_enabled":true,'
            '"model_dir":"C:\\\\OldModels"}',
            encoding="utf-8",
        )
        store = ConfigStore(source)
        data = store.load()
        text = source.read_text(encoding="utf-8")
        if (
            "must-not-survive" in text
            or "world_name_cache" in text
            or '"ai"' in text
            or "model_dir" in text
        ):
            return 1
        if data.camera.profile != "virtual_lens2":
            return 1
        if "virtual_lens2" not in data.camera.adapters:
            return 1
        if '"schema_version": 5' not in text:
            return 1
    print("[SelfTest] config migration ok")
    del paths
    return 0


def run_gui(config_path: str | Path | None = None, *, smoke_seconds: float = 0.0) -> int:
    paths = AppPaths.discover()
    configure_logging(paths.log_path)
    store = ConfigStore(config_path or paths.config_path)
    config = store.load()
    translator = Translator(config.app.language, lang_dir=paths.lang_dir)
    from ui.main_window import DesktopApplication
    import tkinter as tk

    root = tk.Tk()
    application = DesktopApplication(
        root,
        paths=paths,
        config_store=store,
        config=config,
        translator=translator,
    )
    if smoke_seconds > 0:
        application.preserve_geometry_on_close = True
        root.geometry("1120x820+80+80")
        root.update_idletasks()
        root.after(int(smoke_seconds * 1000), application._on_close)
    root.mainloop()
    if smoke_seconds > 0:
        print(
            f"[GUISelfTest] first_paint_ms={application.first_paint_ms or -1:.1f} "
            f"preview_ready_ms={application.preview_ready_ms or -1:.1f} "
            f"frames={application._displayed_seq} "
            f"preview_status={application.preview_status_var.get()!r}"
        )
    del application
    return 0


def run_release_smoke(report_path: str | Path | None = None) -> int:
    """Exercise every language and every plugin page, then report."""
    paths = AppPaths.discover()
    configure_logging(paths.log_path)
    from ui.main_window import DesktopApplication
    import tkinter as tk

    errors: list[str] = []
    loaded_plugins: list[str] = []
    languages = ("en", "ja", "zh-TW", "zh-CN")
    with tempfile.TemporaryDirectory(prefix="vrcpsc-smoke-") as temp_dir:
        config_path = Path(temp_dir) / "config.json"
        store = ConfigStore(config_path)
        config = store.load()
        translator = Translator(config.app.language, lang_dir=paths.lang_dir)
        root = tk.Tk()
        application = DesktopApplication(
            root,
            paths=paths,
            config_store=store,
            config=config,
            translator=translator,
        )
        application.preserve_geometry_on_close = True
        root.geometry("1120x820+80+80")

        def run_checks() -> None:
            try:
                for language in languages:
                    application.translator.set_language(language)
                    application._refresh_texts()
                    for manifest in (
                        application.plugin_workspace.registry.manifests
                    ):
                        application.plugin_workspace.select_plugin(
                            manifest.plugin_id
                        )
                        root.update_idletasks()
                        if manifest.plugin_id not in loaded_plugins:
                            loaded_plugins.append(manifest.plugin_id)
                        view = application.plugin_workspace._views.get(
                            manifest.plugin_id
                        )
                        if view is None:
                            errors.append(
                                f"{manifest.plugin_id}: view failed to build"
                            )
                        label = (
                            application.plugin_workspace.translator_for(
                                manifest.plugin_id
                            ).translate(manifest.label_key)
                        )
                        if label == (
                            f"plugins.{manifest.plugin_id}."
                            f"{manifest.label_key}"
                        ):
                            errors.append(
                                f"{manifest.plugin_id}: label key missing "
                                f"for {language}"
                            )
                application.plugin_workspace.apply_theme(
                    application.palette
                )
            except Exception as exc:
                errors.append(f"smoke raised: {exc}")
            finally:
                report = {
                    "ok": not errors,
                    "languages": list(languages),
                    "plugins": loaded_plugins,
                    "errors": errors
                    + [
                        f"{item.module_name}: {item.error}"
                        for item in application.plugin_workspace.errors
                    ],
                }
                if report_path is not None:
                    Path(report_path).write_text(
                        json.dumps(report, ensure_ascii=False, indent=2)
                        + "\n",
                        encoding="utf-8",
                    )
                application._on_close()

        def force_close() -> None:
            if not application.closing:
                errors.append("smoke timed out")
                application._on_close()

        root.after(500, run_checks)
        root.after(30000, force_close)
        root.mainloop()

    report = {
        "ok": not errors,
        "languages": list(languages),
        "plugins": loaded_plugins,
        "errors": errors,
    }
    if report_path is None and errors:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


def main(argv: list[str] | None = None) -> int:
    _protect_stdout()
    _enable_dpi_awareness()
    parser = argparse.ArgumentParser(prog="VRChatPrismStudioController")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--headless-self-test", action="store_true")
    parser.add_argument("--config-migration-test", action="store_true")
    parser.add_argument("--smoke-test-seconds", type=float, default=0.0)
    parser.add_argument("--release-smoke-test", action="store_true")
    parser.add_argument("--smoke-report", type=Path)
    parser.add_argument("--version", action="store_true")
    args = parser.parse_args(argv)
    if args.version:
        print(APP_VERSION)
        return 0
    if args.headless_self_test:
        return headless_self_test()
    if args.config_migration_test:
        return config_migration_test()
    if args.release_smoke_test:
        return run_release_smoke(args.smoke_report)
    return run_gui(args.config, smoke_seconds=max(0.0, args.smoke_test_seconds))


if __name__ == "__main__":
    raise SystemExit(main())

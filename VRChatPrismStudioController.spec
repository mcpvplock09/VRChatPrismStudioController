# -*- mode: python ; coding: utf-8 -*-
import os
import shutil
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs, collect_submodules


ROOT = Path(SPECPATH).resolve()
ICON = ROOT / "build" / "logo.ico"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.release_policy import (  # noqa: E402
    filter_release_modules,
    is_release_excluded_plugin,
)


def ensure_usable_tcl_runtime():
    """Stage bundled Tcl data when the interpreter cannot initialize it in place."""
    try:
        import tkinter

        tkinter.Tcl()
        return
    except Exception:
        pass

    import _tkinter

    python_root = Path(sys.base_prefix)
    source_root = python_root / "tcl"
    staged_root = ROOT / "build" / "tcl-runtime"
    tcl_version = str(_tkinter.TCL_VERSION)
    tk_version = str(_tkinter.TK_VERSION)
    tcl_major = tcl_version.split(".", 1)[0]
    runtime_dirs = (
        (source_root / f"tcl{tcl_version}", staged_root / f"tcl{tcl_version}"),
        (source_root / f"tk{tk_version}", staged_root / f"tk{tk_version}"),
        (source_root / f"tcl{tcl_major}", staged_root / f"tcl{tcl_major}"),
    )

    for source, destination in runtime_dirs:
        if not source.is_dir():
            raise RuntimeError(f"Required Tcl/Tk runtime directory is missing: {source}")
        if not destination.is_dir():
            shutil.copytree(source, destination)

    os.environ["TCL_LIBRARY"] = str(runtime_dirs[0][1])
    os.environ["TK_LIBRARY"] = str(runtime_dirs[1][1])

    import tkinter

    tkinter.Tcl()


ensure_usable_tcl_runtime()

datas = [
    (str(ROOT / "lang"), "lang"),
    (str(ROOT / "assets"), "assets"),
    (str(ROOT / "LICENSE"), "."),
]
for readme in sorted(ROOT.glob("README*.md")):
    datas.append((str(readme), "."))
plugins_root = ROOT / "plugins"
for locale_file in sorted(plugins_root.glob("*/locales/*.json")):
    plugin_id = locale_file.relative_to(plugins_root).parts[0]
    if is_release_excluded_plugin(plugin_id):
        continue
    datas.append(
        (str(locale_file), locale_file.parent.relative_to(ROOT).as_posix())
    )
TRANSPARENT_LOGO = ROOT / "build" / "logo-transparent.png"
if TRANSPARENT_LOGO.exists():
    datas.append((str(TRANSPARENT_LOGO), "assets"))

plugin_modules = collect_submodules("plugins")
release_plugin_modules = filter_release_modules(plugin_modules)
release_plugin_module_set = set(release_plugin_modules)
excluded_modules = [
    module_name
    for module_name in plugin_modules
    if module_name not in release_plugin_module_set
]
hiddenimports = (
    collect_submodules("core")
    + collect_submodules("ui")
    + release_plugin_modules
)

windows_datas, windows_binaries, windows_hidden = collect_all("wgc_python")
datas.extend(windows_datas)
binaries = collect_dynamic_libs("SpoutGL") + windows_binaries
hiddenimports += windows_hidden

a = Analysis(
    [str(ROOT / "start.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excluded_modules,
    noarchive=False,
    optimize=1,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VRChatPrismStudioController",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ICON) if ICON.exists() else None,
    version=str(ROOT / "installer" / "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="VRChatPrismStudioController",
)

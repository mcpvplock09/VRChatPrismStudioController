# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules


ROOT = Path(SPECPATH).resolve()
ICON = ROOT / "build" / "logo.ico"

datas = [
    (str(ROOT / "lang"), "lang"),
    (str(ROOT / "assets"), "assets"),
    (str(ROOT / "LICENSE"), "."),
]
for readme in sorted(ROOT.glob("README*.md")):
    datas.append((str(readme), "."))
TRANSPARENT_LOGO = ROOT / "build" / "logo-transparent.png"
if TRANSPARENT_LOGO.exists():
    datas.append((str(TRANSPARENT_LOGO), "assets"))

hiddenimports = (
    collect_submodules("core")
    + collect_submodules("ui")
    + collect_submodules("ai")
)

binaries = collect_dynamic_libs("SpoutGL")

a = Analysis(
    [str(ROOT / "start.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["torch", "onnxruntime", "cv2"],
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

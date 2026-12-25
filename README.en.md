<p align="center">
  <img src="assets/icon.png" width="128" alt="VRChat Prism Studio Controller icon">
</p>

<h1 align="center">VRChat Prism Studio Controller</h1>

<p align="center">
  <a href="README.md">繁體中文</a> |
  <a href="README.zh-CN.md">简体中文</a> |
  <a href="README.ja.md">日本語</a> |
  <strong>English</strong>
</p>

<p align="center">
  <img alt="Windows" src="https://img.shields.io/badge/Windows-10%20%2F%2011%20x64-0078D4">
  <img alt="Version" src="https://img.shields.io/badge/version-2.9.0-blue">
  <img alt="License" src="https://img.shields.io/badge/license-MPL--2.0-green">
</p>

> **Independent tool notice**
>
> VRChat Prism Studio Controller is an independent third-party tool. It has no official affiliation, partnership, sponsorship, or endorsement relationship with VRChat Inc., any camera add-on author, or VRCPrismStudio/haruna.

VRChat Prism Studio Controller (PSC) is a Windows desktop workspace for VRChat camera control, Spout2 monitoring, and photo metadata. It is designed to be used with [VRCPrismStudio](https://github.com/github-harunadev/VRCPrismStudio) (PrismStudio), but it does not include, sell, or relicense PrismStudio.

PSC does not modify or inject code into VRChat. Camera commands are sent over OSC, primary camera frames are received through Spout2, and the Integral live viewfinder captures the VRChat window with Windows Graphics Capture when available and falls back to Win32 capture when needed. PrismStudio and the third-party camera assets remain the low-level VRChat/Avatar camera control and image source.

## What Does PrismStudio Handle?

According to haruna's official documentation, PrismStudio:

- Runs separately from VRChat and sends camera position and related data to VRChat in real time.
- Makes supported camera gimmicks such as VRCLens, VirtualLens2, Integral, and FlexFishEye work with PrismStudio through UniversalPatcher.
- Controls an avatar's camera from the PrismStudio Unity Project.
- Supports advanced camera movement through Unity Animation, Cinemachine, or custom C#.

PrismStudio already provides the powerful low-level camera framework. PSC does not duplicate that work; it improves the desktop shooting workflow around it.

## How PSC Improves the Desktop Workflow

Desktop shooting often requires switching between VRChat, camera controls, the PrismStudio Unity Project, and the photo folder. PSC brings common tasks into one desktop window.

| Situation | How PSC helps |
| --- | --- |
| The VRChat camera UI obstructs the scene | Shows an independent Spout2 preview |
| The camera needs precise movement | Hold RMB to enable WASD, R/F, Q/E, arrow keys, RMB look, and wheel focal control |
| Opening the avatar menu repeatedly is slow | Centralizes camera profile, focal length, aperture, exposure, focus, and VL2 resolution |
| Composition needs reference tools | Dual view, rule of thirds, golden ratio, diagonals, safe area, RGB histogram, and OSD |
| Focus needs to be set quickly | Click the preview in Point AF or Manual Focus |
| Accidental controls must be avoided | Camera keyboard and wheel controls are active only while RMB is held |
| Sensitivity needs quick adjustment | `Ctrl+Wheel` works anywhere in the window |
| The workspace needs adjustment | Resize the bottom dock and the bottom-right monitor panel; settings are remembered |
| Photo information needs to be organized | Reads local VRChat logs and writes EXIF/XMP metadata |
| The interface language needs to change | Switch between Auto, Traditional Chinese, Simplified Chinese, Japanese, and English from the global toolbar |

## Data Flow

```mermaid
flowchart LR
    A[Patched avatar camera] --> PS[PrismStudio Unity Project]
    PS -->|real-time camera data| V[VRChat Desktop]
    V <-->|OSC 9000 / 9001| P[PSC]
    V -->|Spout2 camera frame| P
    P -->|preview and controls| U[Desktop user]
    P -->|EXIF / XMP| W[VRChat photo folder]
```

## Requirements

### Required

- Windows 10 or Windows 11, 64-bit.
- The latest stable Steam release of VRChat, desktop mode.
- The latest official [PrismStudio](https://docs.haruna.dev/en/vrcprismstudio/).
- A supported third-party camera installed on the avatar:
  - VRCLens
  - VirtualLens2
  - Integral
  - FlexFishEye
- The avatar camera has been patched with PrismStudio's official UniversalPatcher.

> PrismStudio and third-party cameras are separate products. The camera gimmick version must match UniversalPatcher's supported version range. Unsupported combinations are not guaranteed to work.

> For complete PrismStudio, UniversalPatcher, avatar, Unity, and OSC installation and first-run setup, use the [official PrismStudio documentation](https://docs.haruna.dev/en/vrcprismstudio/). This README does not duplicate the official tutorial.

### Get a Spout2 Preview

PrismStudio/the third-party camera or VRChat Native Streaming must publish a frame that Spout2 can receive.

1. In PSC's Preview settings, select a source such as `VRCSender1`, `VRCSender2`, `Auto`, `VRChat`, or `VL2_Spout`.
2. Click `Scan / reconnect`.
3. A camera image indicates that the Spout2 path is working.

For the VRChat Native camera, click `Enable VRChat Spout stream` in PSC to send `/usercamera/Streaming`, then select an available sender.

### Integral Viewfinder + Captured Result

> [!WARNING]
> `IntegralCaptureBridge-1.1.0` passes a Unity 2022.3 synthetic NDMF build with NDMF 1.14.1 and Modular Avatar 1.17.1, including `.unitypackage` import. It has not been tested in VRChat itself for final HUD placement and `VRCSender1` isolation. Back up the Unity project before use.

1. Add the extracted `IntegralCaptureBridge-1.1.0.zip` under ALCOM/VCC User Packages; if the PSC VPM repository is published, it can also be installed directly from that repository. Dependency resolution installs NDMF `1.14.1+` and Modular Avatar `1.17.1+` when missing. Manual installation can import `IntegralCaptureBridge-1.1.0.unitypackage`, but external dependencies still need VPM.
2. Patch Integral with PrismStudio 1.17 UniversalPatcher.
3. Drag `PSC Integral Capture Bridge.prefab` onto the Avatar and keep **Install bridge** enabled. Adjust the prefab's `Display Anchor` when a different HUD position or size is required.
4. Build the Avatar normally with NDMF and upload it. The bridge prefab, marker, and MA Bone Proxy are removed from the build; remove the prefab or disable **Install bridge** to opt out.
5. Run VRChat windowed or borderless. Open the official camera in Stream Camera mode and confirm `VRCSender1` is available.
6. Select Integral in PSC and enable "Viewfinder + result". The live viewfinder is the main view and the captured result is a top-right inset; click the inset or use "Swap".
7. If FOV, aspect ratio, or Avatar layout changes, use "Calibrate viewfinder" to frame the PrismStudio Integral Preview HUD again. The normalized crop is persisted.

When upgrading from 1.0.0, remove the old standalone editor script or duplicate installation, import 1.1.0, and add the packaged prefab. Version 1.1.0 is strictly prefab-only: no enabled prefab means no automatic Avatar modification.

The viewfinder uses Windows Graphics Capture when available and falls back to Win32 `PrintWindow`/`BitBlt` if the capture service is unavailable or fails to initialize. The result comes from VRChat's official-camera Spout output. PSC disables the user-camera UI mask before enabling its result stream so the UI-layer viewfinder does not contaminate the captured result.

### Ochikage OSC Unity Bridge

`OchikageOscBridge-1.0.0.unitypackage` is an **optional** NDMF/Modular Avatar bridge. It is not required for Ochikage's native controls.

Install it only when you need:

- Exact numeric control of shadow azimuth and elevation from PSC instead of only Ochikage's right-hand capture.
- XYZ framing offsets and orthographic scale.
- Lighting presets that include the bridge parameters.

You do not need it when:

- You only use native Ochikage Enable, Blur, RGBA, Local, Solid, or right-hand direction.
- You do not use Ochikage or operate only through VRChat's native menus.
- You use DecoVision, UMHL, or LLC; none of those plugins requires the Ochikage bridge.

Setup:

1. Install NDMF `1.14.1` or newer, below `2.0`, and Modular Avatar `1.17.1` or newer, below `2.0`, through VPM.
2. Install Ochikage `1.3.x` and place its `OchikageMA` prefab under the Avatar.
3. Import `OchikageOscBridge-1.0.0.unitypackage` through `Assets → Import Package → Custom Package`.
4. Place `PSC Ochikage OSC Bridge.prefab` under the Avatar root and keep **Install bridge** enabled.
5. Build normally with NDMF and upload the Avatar.
6. If VRChat does not expose the new parameters, run `Options → OSC → Reset Config`, then select **Redetect** in PSC's Ochikage OSC plugin.

The bridge adds six normalized, local-only, non-network-synced floats: Azimuth (`-180°..180°`), Elevation (`-90°..90°`), OffsetX/Y/Z (`-100..100 cm`), and Scale (orthographic size `2..50`).

While the bridge is installed, PSC hides Ochikage's native right-hand direction button. To opt out, disable **Install bridge** or remove the prefab, then rebuild and reupload the Avatar. The bridge does not rewrite the source Ochikage prefab, materials, or Animator Controller, and it does not bundle Ochikage assets.

> The Unity 2022.3 synthetic NDMF and `.unitypackage` import checks pass. The Ochikage bridge has not been tested in VRChat itself. Back up the Unity project before use.

## Install PSC

### Installer: Recommended for Most Users

1. Open [GitHub Releases](https://github.com/mcpvplock09/VRChatPrismStudioController/releases).
2. Download `VRChatPrismStudioController-2.9.0-Setup.exe`.
3. Run the installer.
4. Select a desktop shortcut if desired and finish installation.

- Installs to `%LOCALAPPDATA%\Programs\VRChatPrismStudioController`.
- No administrator privileges or system Python are required.
- Does not create or install an AI model directory.
- Creates `config.json` on first launch.
- Keeps `config.json` and `plugin-data/` during upgrades and removes the legacy `model/` directory.
- Keeps user settings and plugin favorites by default during uninstall. They are removed only when `Yes` is explicitly selected in the interactive uninstaller.

> The current executable is unsigned, so Windows SmartScreen may show an "Unknown publisher" warning. Verify that the file comes from this project's GitHub Releases.

### Portable ZIP

1. Download `VRChatPrismStudioController-portable-2.9.0.zip`.
2. **Extract it completely** to a local folder.
3. Run `VRChatPrismStudioController.exe`.

Do not run the executable directly inside the ZIP preview.

### Run from Source

This path is only needed for development or code changes.

1. Install 64-bit Python `3.10.6` and keep Tcl/Tk and pip enabled.
2. Open PowerShell and enter the project folder.
3. Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

4. Install the dependencies used in the verified environment:

```powershell
python -m pip install numpy==2.2.6 Pillow==11.3.0 SpoutGL==0.1.1 wgc-python==2.1.1
```

5. Start:

```powershell
python start.py
```

You can also double-click `start.bat`. The old `python vrc_psc.py` entry point has been removed.

`requirements.txt` contains compatible version ranges. The versions above are the versions actually verified for this release.

## Versions and Dependencies

Last manual verification: **2026-12-15**.

| Component | Version | Purpose |
| --- | --- | --- |
| PSC | `2.9.0` | Project version |
| Windows | 10 Pro 24H2 build `26100.4770`, AMD64 | Verified OS |
| VRChat | Latest stable Steam release | Auto-updating; no fixed build |
| PrismStudio | Latest official stable release | Not pinned; check official release notes |
| Python | `3.10.6` x64 | Source mode only |
| Tcl/Tk | `8.6.12` | Tkinter UI |
| NumPy | `2.2.6` | Image and numerical processing |
| Pillow | `11.3.0` | Images and metadata |
| SpoutGL | `0.1.1` | Spout2 receiving |
| wgc-python | `2.1.1` | Windows Graphics Capture |
| PyInstaller | `6.22.3` | Release build |
| Inno Setup | `6.7.3` | Windows installer build |

## Version History

### 2.9.0 — 2026-12-25

- Added the experimental ToneLoom OSC v0.4.0 plugin, which directly controls ToneLoom 1.3.00 lighting, grading, backlight, rimlight, shadow, direction, and AudioLink intensity without a Unity bridge. Uncompressed controls use native parameters; compressed 4-bit, 5-bit, and cycled mappings automatically use the matching `…/Raw` endpoints without sending ToneLoom's internal synchronization bits.
- ToneLoom provides a persistent direction preview with an overall direction dome and vertical/horizontal sliders, hue/saturation palettes for backlight and rimlight, PCS defaults reset, and a favorites library with create, apply, rename, duplicate, delete, reorder, import, and export.
- ToneLoom has not completed local or remote synchronization verification on a real uploaded VRChat Avatar and should be treated as experimental.
- Expanded automated coverage to 299 tests and added public-release plugin exclusion checks so private local-only plugins never enter the bundled application or Portable ZIP.

### 2.8.0 — 2026-12-15

- Added VirtualLens2 high-resolution exposure bracketing: Standard `-1/0/+1 EV`, High Contrast `-2/0/+2 EV`, a five-shot Fine sequence, and Custom combinations from `-3` to `+3 EV` in 1/3-stop increments.
- Brackets use the current exposure as their baseline and restore the original resolution and raw OSC exposure on completion, timeout, cancellation, or application shutdown. Each photo freezes its planned exposure and actual image dimensions in metadata.
- The photo watcher now waits for a complete decodable image before tagging, rejecting wrong-size, stale, and unfinished files.
- Updated LLC Shader Controller to v2.1.0 with HSV color fields, HDR intensity, and optional opacity for backlight and rimlight color groups.
- Expanded automated coverage to 276 tests for exposure brackets, raw baseline restoration, capture races, complete-file checks, and LLC color groups.

### 2.7.1 — 2026-12-03

- Fixed Portable ZIP packaging order so the packaged EXE smoke cannot leave `plugin-data/`, `config.json`, or `vrcpsc.log` inside the public archive.
- Release packaging now removes runtime user data again immediately before creating the download.

### 2.7.0 — 2026-12-03

- Added 4K/8K menu capture for VirtualLens2; PSC switches resolution, waits 750 ms, then triggers the VRChat official-camera capture.
- High-resolution capture restores 1080p after the photo arrives, after the 15-second timeout, on cancellation, or when the application closes.
- The high-resolution menu appears only for the VirtualLens2 profile and remembers the preferred 4K/8K choice.
- Fixed the photo watcher missing new files inside an existing dated subfolder because its root-directory mtime cache never changed.
- Expanded automated coverage to 261 tests for the high-resolution sequence, timers, cancellation, camera restrictions, and nested-folder photo detection.

### 2.6.0 — 2026-11-22

- Added ShadowField OSC v1.0.0 with direct control of ShadowField 1.2.2 direction offsets, shadow, AO, exposure, bloom, volume effects, hatching, visibility modes, and favorites. No additional Unity bridge is required.
- Upgraded Integral Capture Bridge to v1.1.0 with a removable Modular Avatar prefab and MA Bone Proxy; the NDMF build leaves no bridge prefab, marker, or runtime component behind.
- Verified the Integral bridge with a Unity 2022.3, NDMF 1.14.1, and Modular Avatar 1.17.1 synthetic build and `.unitypackage` import; final in-game HUD placement and `VRCSender1` isolation remain unverified.
- Added Integral bridge Unity compile/package-import verification scripts and clean package builds; automated coverage is now 254 tests.

### 2.5.0 — 2026-11-19

- Updated LLC Shader Controller to v2.0.1 with an LLC 2.12.2 static catalog covering 79 light, color, direction, lilToon, and Poiyomi controls.
- Added expanded/compressed OSC capability detection, per-Avatar capability caching and redetection, shader diagnostics, and cross-shader lighting presets to LLC.
- Added Ochikage OSC v1.0.2 and an optional Unity bridge with native shadow controls, precise angles, XYZ framing, scale, HSVA, favorites, and per-Avatar local state.
- Isolated plugin runtime loading and contract probing, and moved localized resources into each plugin so a broken plugin or locale cannot break the others.
- Added source/packaged release smoke tests, plugin locale packaging checks, and both Unity bridge packages; automated coverage is now 226 tests.

### 2.4.0 — 2026-11-18

- Added LLC Shader Controller v1.0.0 with 13 direct LLC controls and lighting presets.
- Updated UMHL LightingEnhancer to v1.3.0 with Light, Backlight, and Presets tabs, a fixed direction dome, and narrow-layout stacking.
- Changed the horizontal direction controls in UMHL and LLC to wrap continuously across 0–100%.
- Improved responsive scrolling and plugin theming, and expanded automated coverage to 143 tests.

### 2.3.0 — 2026-11-18

- Refactored the preview worker, camera input, and presenter; restored the stable Spout2 receiving path, batched OSC sends, and paced the preview at approximately 30 FPS.
- Removed retired AI candidate framing, model loading, the scoring timeline, and related settings; Config is now schema v5 and strips legacy AI fields.
- Moved language and theme switching to the global toolbar, added a resizable bottom-right Monitor / VRChat workspace, and improved scroll-frame and scrollbar theming.
- Added UMHL LightingEnhancer v1.2.2 with 20 OSC controls, an HSV color field, hemisphere dome sun-direction preview, angle sliders, and a favorites library.
- Expanded automated coverage to 121 tests across the new plugin manifest, OSC, favorites, color and direction conversion, and UI contracts.

### 2.2.0 — 2026-11-16

- Split camera control into independently loaded adapters so VRCLens, VirtualLens2, Integral, FlexFishEye, and VRChat Native can retain their own compatible settings.
- Added the Integral live viewfinder plus captured-result dual view, picture-in-picture swapping, persistent viewfinder calibration, and automatic Win32 fallback when Windows Graphics Capture fails.
- Added the built-in plugin workspace and DecoVision v1.3.5b with 65 OSC controls and a searchable, sortable, importable, and exportable favorites library.
- Added Camera, Monitor/VRChat, and Plugins workspace tabs with improved responsive layout, scrolling, theming, and control interaction.
- Upgraded Config to schema v4 with v1–v3 migrations, per-camera adapter settings, and plugin workspace state.
- Added `wgc-python`, Tcl/Tk runtime fixes, and `IntegralCaptureBridge-1.0.0` ZIP/Unity package outputs to release builds.
- `IntegralCaptureBridge-1.0.0` has not been tested in the Unity Editor or VRChat; only package structure, metadata, and automated tests have been verified.

### 2.0.0 — 2026-11-14

- Modularized camera, Spout2, photo metadata, world tracking, AI, UI, config, and localization code.
- Added Traditional Chinese, Simplified Chinese, Japanese, and English documentation, MPL-2.0, progressive UI loading, a per-user installer, a portable ZIP, and SHA256 checksums.
- Removed the runtime dependency on VRChat login credentials and API access.

## First Run

1. Start VRChat.
2. Load an avatar with a supported camera and the PrismStudio patch.
3. Enable `Toggle PrismStudio`.
4. Start the PrismStudio Unity Project in Play Mode or Build & Run.
5. Start PSC.
6. Select VRCLens, VirtualLens2, Integral, FlexFishEye, or VRChat Native.
7. Select a Spout2 source and click `Scan / reconnect`.
8. Confirm that the preview appears.
9. Set the VRChat photo folder, photographer, copyright, and keywords.
10. Adjust the lens, exposure, focus, composition guides, and workspace size.

## Controls

### Camera Control

To avoid moving the camera while typing or operating normal UI, **camera keyboard and wheel controls are enabled only while RMB is held over the preview**.

| Input | Action |
| --- | --- |
| Hold RMB | Enable camera keyboard/mouse control |
| RMB drag | Rotate the view |
| `W` / `A` / `S` / `D` | Move forward, back, left, or right |
| `R` / `F` | Move up or down |
| `Q` / `E` | Roll |
| Arrow keys | Adjust pitch/yaw |
| Hold `Shift` | Increase movement speed |
| Wheel while RMB is held | Adjust focal length |
| `Ctrl+Wheel` | Adjust sensitivity anywhere in the window without zooming |
| `Home` while RMB is held | Reset camera position and rotation |
| Left click on preview | Set focus in Point AF or Manual Focus |

Releasing RMB stops keyboard control and focal-length wheel input.

### VirtualLens2 High-Resolution Capture

The VirtualLens2 profile exposes a 4K/8K capture menu. After selecting a resolution, PSC:

1. Temporarily switches the VirtualLens2 resolution.
2. Waits 750 ms for the new resolution to settle.
3. Triggers VRChat's official-camera capture.
4. Waits for the new photo and restores 1080p on success, after 15 seconds, on cancellation, or when the application closes.

Normal and high-resolution capture controls are disabled while the sequence is active. Other camera profiles do not show this menu.

The high-resolution panel also provides exposure brackets:

- Standard: `-1 / 0 / +1 EV`
- High Contrast: `-2 / 0 / +2 EV`
- Fine: `-2 / -1 / 0 / +1 / +2 EV`
- Custom: at least two distinct offsets in 1/3-EV increments over `-3..+3 EV`

Brackets capture the unchanged zero-offset baseline first and then the remaining offsets. PSC freezes each photo's planned exposure and actual dimensions and accepts only complete files matching the target resolution.

### Focus Box

- The VirtualLens2 Point AF box remains visible after a click.
- Manual Focus can also set focus by clicking the preview.
- Face Detection and Selfie AF do not show the clickable Point AF box.

### Workspace

- Drag the sash between the preview and bottom dock to resize the dock.
- The bottom-left workspace uses Master-Detail navigation: Camera and Plugins form the master list, with the selected content shown to the right.
- Monitor / VRChat is a separate bottom-right panel whose width can be resized.
- The bottom-right cards prefer a vertical layout and switch side by side when vertical space is limited.
- The global toolbar switches the interface language and theme.
- Plugins uses one scrollable plugin row. DecoVision v1.3.5b exposes 65 OSC controls, UMHL LightingEnhancer v1.3.0 adds 20 more, LLC Shader Controller v2.1.0 adds uncompressed direct LLC controls with HSV color groups, Ochikage OSC v1.0.2 adds native shadow controls with an optional bridge, ShadowField OSC v1.0.0 adds a pure-OSC ShadowField workbench, and experimental ToneLoom OSC v0.4.0 adds a native ToneLoom workbench.
- DecoVision includes filter controls and a favorites library with save, rename, apply, search, reorder, import, and export.
- DecoVision uses the Avatar's generated OSC parameters directly and requires no Unity component.
- UMHL LightingEnhancer now uses LLC-style Light, Backlight, and Presets tabs with a fixed dome; Sunshine Flare is grouped into the Light page while all 20 OSC controls remain available.
- LLC Shader Controller v2.1.0 uses an LLC 2.12.2 static catalog to drive generated light, Kelvin temperature, direction, and advanced shader controls. Backlight and rimlight groups expose HSV fields, HDR intensity, and optional opacity, while per-Avatar capability profiles are reused until redetection is requested.
- Ochikage OSC controls Ochikage 1.3.x Enable, Blur, RGBA, Local, Solid, and native right-hand direction capture. The optional `OchikageOscBridge-1.0.0.unitypackage` adds azimuth, elevation, XYZ framing, and orthographic scale; see "Ochikage OSC Unity Bridge" above for setup and use cases.
- Native Ochikage controls work without the bridge. To opt in, import the bridge, add `PSC Ochikage OSC Bridge.prefab` under the Avatar, and keep **Install bridge** enabled. Uncheck it or remove the prefab to opt out. Vendor Ochikage assets are never rewritten or bundled.
- ShadowField OSC uses the `ShF_*` parameters already exposed by ShadowField 1.2.2. Built-in looks preserve sync, local-only, camera, and world-fix modes, while favorites store the complete supported state.
- ToneLoom OSC v0.4.0 (experimental) directly controls ToneLoom 1.3.00's native light, grading, backlight, rimlight, shadow, direction, and AudioLink intensity without a Unity bridge. Uncompressed controls use native parameters, while compressed 4-bit, 5-bit, and cycled mappings automatically use the matching `…/Raw` endpoints and never send ToneLoom's internal synchronization bits.
- ToneLoom's light direction uses a persistent preview area with an overall direction dome plus vertical and horizontal sliders; editing other effects does not reset it. The first direction interaction opens ToneLoom's required direction gates in the same OSC bundle. Backlight and rimlight use hue/saturation palettes converted through ToneLoom's native curves.
- ToneLoom includes PCS defaults reset and a favorites library for create, apply, rename, duplicate, delete, reorder, import, and export. This plugin is experimental and has not completed local or remote synchronization verification on a real uploaded VRChat Avatar.
- UMHL, LLC, and Ochikage use a fixed left-side direction preview. The UMHL and LLC horizontal controls wrap 0–100%, and all three automatically stack the preview above the details in narrow layouts.
- Valid sizes are saved and restored on the next launch.

## Photo Metadata

Set `Photo folder` to VRChat's photo output folder. PSC processes photos that appear after its watcher starts.

- IFD0: Make, Model, Software, DateTime, optional Artist/Copyright.
- Exif SubIFD: DateTimeOriginal, OffsetTimeOriginal, FNumber, FocalLength, FocalLengthIn35mmFilm, ExposureBiasValue, Lens, Colour Space, and VRC metadata JSON.
- XMP: CreatorTool, date, lens, photographer, keywords, world ID/name, instance, focus mode, and raw OSC state.

`FocalLengthIn35mmFilm` currently mirrors the focal length shown in the UI at capture time as a compatibility field. It is not an exact full-frame-equivalent calculation based on a physical sensor.

PSC does not invent ISO or exposure time. JPEG only replaces metadata segments, and PNG only updates metadata chunks. The original compressed image data is not re-encoded.

If the automatic watcher misses a photo, set the folder and use `Tag latest photo`.

## World Information

- PSC reads the latest `output_log_*.txt` only while VRChat is running.
- Supports public group instances and private `~private(...)` instances.
- No historical world is displayed after VRChat closes.
- World names come from local logs and do not require login credentials.
- A custom log directory can be configured.

## Troubleshooting

### Preview Is Blank

- Confirm VRChat is running.
- Confirm the avatar is loaded and `Toggle PrismStudio` is enabled.
- Run `Options → OSC → Reset Config`, then reset the avatar.
- Disable VRCLens `Stabilize`.
- Confirm PrismStudio or VRChat Native Streaming is publishing Spout2.
- Rescan in PSC and try `VRCSender1`, `VRCSender2`, `Auto`, or the detected sender name.

### Camera Keys or Wheel Do Not Respond

- Hold RMB over the preview.
- Confirm OSC is enabled and the avatar was not reset to an unpatched state.
- Confirm the PSC camera profile matches the actual camera.
- Check for conflicts on OSC ports `9000/9001`.

### World Information Is Empty

- VRChat must be running.
- Confirm the log directory is `%USERPROFILE%\AppData\LocalLow\VRChat\VRChat`.
- After changing worlds, wait for the latest log entry.

### Frame Jitter or Instability

Read PrismStudio's official [Frame Stabilize Guide](https://docs.haruna.dev/en/vrcprismstudio/laggy/). A common setup is VRChat at 60 FPS and PrismStudio at 120 FPS, but tune it for your PC and recording workflow.

### Python/Tkinter Cannot Find `init.tcl`

This is a local Python Tcl/Tk installation issue, not a missing PSC package. Repair the official Python installation and verify Tcl/Tk. The installed release does not use system Python.

## Development and Testing

```powershell
python -m unittest discover -s tests -v
python start.py --headless-self-test
python start.py --config-migration-test
python start.py --smoke-test-seconds 5
```

The current release uses 299 automated tests covering camera conversion, OSC, config, plugins, favorites, world logs, EXIF/XMP, preview rendering, and UI interactions.

Build a release:

```powershell
python -m pip install -r requirements-dev.txt
.\scripts\build_release.ps1
```

Build only the onedir/portable ZIP:

```powershell
.\scripts\build_release.ps1 -SkipInstaller
```

## Project Layout

```text
start.py / start.bat       Entry points
core/camera/               OSC, calibration, camera profiles, control
core/camera/adapters/      Independent VRCLens, VirtualLens2, Integral, FlexFishEye, and Native modules
core/capture/              VRChat window capture and normalized crops
core/spout2/               Spout2 receiver and Windows OpenGL context
core/photo/                EXIF, XMP, and photo watcher
core/world/                Local VRChat process and world log tracking
core/config/               Config v5, atomic writes, legacy migration
core/startup/              Background tasks and service state
ui/                        Tk UI, themes, and fonts
plugins/                   Auto-discovered built-in plugins (DecoVision, UMHL, LLC Shader, Ochikage, ShadowField, and experimental ToneLoom)
lang/                      Four-language strings
installer/                 Inno Setup and installer translations
tests/                     Automated tests
unity/IntegralCaptureBridge  MA prefab and NDMF build bridge for the Integral Preview HUD
unity/OchikageOscBridge     Optional NDMF/Modular Avatar OSC bridge for Ochikage
```

### Camera Adapter Settings

Focal length, aperture, calibration ranges, sensitivity, and pose controls stay in the shared area. VirtualLens2, Integral, and future cameras declare dedicated fields through `settings_schema()` and manage values/OSC through `read_setting()`/`write_setting()`. Per-camera values are stored under `camera.adapters.<profile>` and restored when switching. Cameras without a schema show a fallback; adding one requires an enum entry, OSC adapter, schema, and `ADAPTER_SPECS` loader rather than editing the Camera Dock.

## Contributing

Maintainer:

- **湊しずむ**

When submitting an Issue or Pull Request, include:

- Windows version.
- PSC version.
- Last confirmed PrismStudio version.
- Camera gimmick and avatar patch state.
- Spout sender name and OSC settings.
- Full error text and reproduction steps.

Do not upload passwords, cookies, private logs, or sensitive photos. After changing code, run all 299 tests, the headless self-test, and a real Windows GUI smoke test.

## AI Assistance

AI collaboration on this project is disclosed centrally here:

- **Initial framework and feature completion: Gemini**
- **Subsequent code refactoring: DeepSeek**
- Except for `IntegralCaptureBridge`, `OchikageOscBridge`, and experimental ToneLoom OSC, which are explicitly marked as not fully verified in VRChat, delivered features have been manually integrated and automatically tested.
- The current application contains no AI framing, model loading, or AI control panel.

Manual testing is not a guarantee that the program is error-free. AI-assisted code can be especially prone to:

- Invented APIs, packages, parameters, or versions.
- Incorrect assumptions about Windows, Unity, or VRChat behavior.
- Threading, Tkinter callback, race-condition, or shutdown-order bugs.
- Errors in error handling, fallbacks, data preservation, security, or privacy.
- Duplicated, overcomplicated, or inconsistent implementations.
- Tests covering only the happy path.

Contributors should judge quality through code review, the 299 tests, real VRChat/PrismStudio testing, and manual photo inspection rather than treating AI generation or passing tests as a complete guarantee.

## License

The project source code is licensed under the [Mozilla Public License 2.0](LICENSE).

Copyright (c) 2026 mcpvplock09.

This license applies only to this project's own code. PrismStudio, VRChat, VRCLens, VirtualLens2, Integral, FlexFishEye, Spout2, and other third-party names, assets, and licenses remain with their respective owners.

## Special Thanks

- **[haruna](https://github.com/github-harunadev)**: creator of PrismStudio and the external real-time camera control, Unity workflow, and UniversalPatcher foundation used with this project.
- **[Official VRCPrismStudio documentation](https://docs.haruna.dev/en/vrcprismstudio/)**: installation, camera patching, and frame stabilization guidance.
- **[wgc-python](https://github.com/XuanChenStar/wgc_python)**: Windows Graphics Capture window capture.
- The VRChat, Spout2, SpoutGL, NumPy, Pillow, PyInstaller, and Inno Setup ecosystems.

Special thanks do not imply official affiliation, partnership, sponsorship, or endorsement.

---

<p align="center">
  <a href="README.md">繁體中文</a> |
  <a href="README.zh-CN.md">简体中文</a> |
  <a href="README.ja.md">日本語</a> |
  <strong>English</strong>
</p>

# PSC Integral Capture Bridge

Modular Avatar prefab and editor-only NDMF bridge for PrismStudio 1.17 and
Integral 0.39.x.

The installed prefab is a build-time marker. NDMF applies its MA Bone
Proxy-driven `Display Anchor` and removes the prefab from the build. The built
Avatar contains no continuous PSC component, expression parameter, or menu.

## Requirements

- Unity 2022.3
- VRChat Avatars SDK 3
- NDMF `1.14.1` or newer, below `2.0`
- Modular Avatar `1.17.1` or newer, below `2.0`
- PrismStudio `1.17` with Integral `0.39.x`

## Setup

1. Add the extracted `IntegralCaptureBridge-1.1.0.zip` under ALCOM/VCC User
   Packages, or install from the PSC VPM repository when published. Dependency
   resolution installs NDMF and Modular Avatar when they are missing.
2. Patch the Avatar with PrismStudio 1.17 UniversalPatcher and select Integral.
3. Import `IntegralCaptureBridge-1.1.0.unitypackage`, or add this folder as a
   local UPM package when developing the bridge.
4. Drag `Runtime/Prefabs/PSC Integral Capture Bridge.prefab` onto the Avatar.
5. Keep **Install bridge** enabled. The packaged MA Bone Proxy attaches the
   prefab to the Avatar Head; adjust `Display Anchor` only when a different HUD
   position or size is required.
6. Build the Avatar normally with NDMF, then upload it.

The default anchor is calibrated for a 16:9 VRChat window with a 60 degree
vertical FOV:

- `Display Anchor` position: `(0.2316, 0.1344, 0.3525)`
- `Display Anchor` scale: `(0.2172, 0.1221, 0.1221)`

The NDMF pass copies the resolved anchor position and scale to:

`PrismStudio/CameraSpecific/Integral/DisplayHead/ViewPosition/Display`

It preserves the Display rotation, material, RenderTexture, and existing
PrismStudio constraints, then selects Layer 5 and enables the renderer.

## Disable or migrate

Remove the bridge prefab, or disable **Install bridge**, and rebuild the
Avatar. The bridge is strict prefab-only: without an enabled prefab, PSC makes
no changes.

When upgrading from 1.0.0:

1. Remove the old standalone `IntegralCaptureBridgePlugin.cs` installation if
   it is outside the imported PSC package path.
2. Import `IntegralCaptureBridge-1.1.0.unitypackage`.
3. Add the packaged `PSC Integral Capture Bridge.prefab` to the Avatar.
4. Rebuild with NDMF and reupload the Avatar.

PSC sends `/usercamera/ShowUIInCamera=false` before enabling the result stream,
so the UI-layer viewfinder is excluded from `VRCSender1`.

NDMF and Modular Avatar are external dependencies and are not bundled in the
`.unitypackage`.

## Verification

Unity 2022.3 synthetic NDMF builds and clean `.unitypackage` imports pass with
NDMF 1.14.1 and Modular Avatar 1.17.1. Final HUD placement and `VRCSender1`
isolation still require in-game VRChat verification.

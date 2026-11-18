# PSC Ochikage OSC Bridge

Optional editor/build bridge for Ochikage 1.3.x and VRChat Prism Studio
Controller. It adds six local-only float parameters, six FX blend-tree layers,
and standard Unity constraints at build time. It contains no continuous custom
component and does not bundle Ochikage, its Shadow Pattern Patch, NDMF, or
Modular Avatar.

## When needed

Use this bridge only when PSC must provide numeric azimuth/elevation,
XYZ framing, orthographic scale, or presets containing those bridge values.
Native Ochikage Enable, Blur, RGBA, Local, Solid, and right-hand direction
controls work without it.

The bridge disables Ochikage's native right-hand direction button while
installed. To restore that workflow, disable **Install bridge** or remove the
bridge prefab, then rebuild and reupload the Avatar.

## Requirements

- Unity 2022.3
- VRChat Avatars SDK 3
- NDMF 1.14.1 or newer, below 2.0
- Modular Avatar 1.17.1 or newer, below 2.0
- Ochikage 1.3.x

Install NDMF and Modular Avatar through VPM before importing this package.

## Setup

1. Install Ochikage 1.3.x and add its `OchikageMA` prefab under the Avatar.
2. Import `OchikageOscBridge-1.0.0.unitypackage`.
3. Add `PSC Ochikage OSC Bridge.prefab` under the Avatar root.
4. Leave **Install bridge** enabled, build the Avatar with NDMF, then upload it.
5. Reset VRChat OSC configuration if the new parameters do not appear, then
   select **Redetect** in the Ochikage OSC plugin.

Uncheck **Install bridge** or remove the bridge prefab to opt out. The bridge
does not modify the source Ochikage prefab, material, or Animator Controller.

The native right-hand direction button is disabled while the bridge is
installed. Remove the bridge and reupload to restore it.

## Parameters

- `PSC/Ochikage/Azimuth`
- `PSC/Ochikage/Elevation`
- `PSC/Ochikage/OffsetX`
- `PSC/Ochikage/OffsetY`
- `PSC/Ochikage/OffsetZ`
- `PSC/Ochikage/Scale`

All six values are normalized floats from 0 to 1 and are not network synced.
The controller maps Azimuth to -180°..180°, Elevation to -90°..90°, each XYZ
offset to -100..100 cm, and Scale to an orthographic size of 2..50.

Dollying with Z offset is primarily useful for near/far clipping diagnostics;
orthographic projection itself does not change with view depth.

## Verification status

Unity 2022.3 synthetic NDMF processing and `.unitypackage` import checks pass.
The bridge has not yet been tested inside VRChat. Back up the Unity project
before use.

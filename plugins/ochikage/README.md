# Ochikage OSC

Built-in controller plugin for Ochikage 1.3.x.

## Workspace

The shadow workspace uses the same responsive information architecture as
UMHL: a fixed left-side `DirectionDome` beside the Shadow, Color, and Presets
tabs. The preview is hidden on Presets and stacks above the controls when the
plugin pane is narrower than the shared breakpoint.

## Native controls

These use the vendor parameter names exactly as authored:

- `/avatar/parameters/Ochikage/Enable`
- `/avatar/parameters/Ochikage/SetShadowtDir`
- `/avatar/parameters/Ochikage/BluarScale`
- `/avatar/parameters/Ochikage/ColorR`
- `/avatar/parameters/Ochikage/ColorG`
- `/avatar/parameters/Ochikage/ColorB`
- `/avatar/parameters/Ochikage/ColorA`
- `/avatar/parameters/Ochikage/IsLocal`
- `/avatar/parameters/Ochikage/Solid`

`SetShadowtDir` is a momentary right-hand direction capture. `IsWorld` remains
an internal vendor parameter and is not shown as a normal control.

## Optional bridge

`OchikageOscBridge-1.0.0.unitypackage` adds six normalized, local-only float
parameters:

- `PSC/Ochikage/Azimuth`: -180° to 180°, default 0°
- `PSC/Ochikage/Elevation`: -90° to 90°, default 0°
- `PSC/Ochikage/OffsetX/Y/Z`: -100 cm to 100 cm, default 0
- `PSC/Ochikage/Scale`: orthographic size 2 to 50, default 5

Use the bridge only when you need numeric azimuth/elevation control, XYZ
framing, orthographic scale, or presets containing those bridge values. It is
not needed for native Enable, Blur, RGBA, Local, Solid, or right-hand direction
controls. The bridge disables the native right-hand button while installed.

The bridge must be built with NDMF and Modular Avatar. Add
`PSC Ochikage OSC Bridge.prefab` under the Avatar and keep **Install bridge**
enabled. Uncheck it or remove the prefab to opt out.

The plugin reads the current Avatar's VRChat OSC config to distinguish native
only, partial bridge, and fully installed states. Use **Redetect** after
reuploading an Avatar or resetting OSC configuration.

If PSC starts after VRChat has already loaded the Avatar, no
`/avatar/change` event is emitted to the new listener. In that case the plugin
uses the newest `OSC/*/Avatars/avtr_*.json` file as a startup fallback and
loads its matching per-Avatar state. A later real Avatar change always
overrides this best-effort detection.

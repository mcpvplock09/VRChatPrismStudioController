# ShadowField OSC

Built-in OSC workbench for ShadowField 1.2.2 Avatars. The plugin uses the
Animator parameters already exposed by the vendor's Modular Avatar prefab and
does not require an additional Unity bridge.

## Setup

1. Import `ShadowField122.unitypackage`.
2. Add either `ShadowField.prefab` or `ShadowField_Local.prefab` under the
   Avatar.
3. Upload the Avatar and make sure VRChat writes an OSC config containing the
   `ShF_*` parameters.
4. Open the ShadowField plugin and press **Redetect** if the Avatar was
   uploaded while PSC was closed.

The standard and local prefabs share the same OSC surface. The plugin therefore
cannot infer which prefab variant was selected from parameter names alone.

## OSC parameters

The plugin uses the author's original `/avatar/parameters/ShF_*` addresses.

- Direction: `ShF_OffsetYaw`, `ShF_OffsetPitch`
- Modes: `ShF_EnableSync`, `ShF_EnableLocal`, `ShF_LocalOnly`,
  `ShF_Controller`, `ShF_CamOnly`, `ShF_ForGimmickCamera`, `ShF_WorldFix`
- Shadow: `ShF_Shadow`, `ShF_ShadowBlur`, `ShF_Shade`, `ShF_LightSize`,
  `ShF_AreaRadius`, `ShF_EditAreaRadius`, `ShF_PBSize_Stretch`,
  `ShF_PBSize_Squish`
- Ambient: `ShF_AOIntensity`, `ShF_AORange`, `ShF_Exposure`,
  `ShF_Brightness`, `ShF_Saturation`
- Effects: `ShF_BloomIntensity`, `ShF_BloomRange`, `ShF_BloomRed`,
  `ShF_BloomRand`, `ShF_VolumeShadow`, `ShF_VolumeFogIntensity`,
  `ShF_Vignette`, `ShF_LetterBox`, `ShF_Hatching`, `ShF_HatchingAngle`
- Maintenance pulses: `ShF_ParamReset`, `ShF_ParamClear`

`ShF_DebugBuffer` and VRChat's built-in `IsLocal` parameter are intentionally
not exposed.

## UI

The workbench follows the Ochikage layout: a fixed direction dome on the left
and Shadow, Effects, and Presets tabs on the right. The direction dome remains
visible on all three pages and moves above the tabs at narrow widths.

Built-in look presets change direction and visual-effect values while
preserving the current sync, local-only, camera, and world-fix modes.
Favorites store the complete supported static state for the current Avatar.

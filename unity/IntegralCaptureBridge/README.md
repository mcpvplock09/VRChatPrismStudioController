# PSC Integral Capture Bridge

This is an editor-only NDMF package for PrismStudio 1.17 and Integral 0.39.x.
It performs no VRChat runtime work and adds no custom Avatar component.

> [!WARNING]
> This package has not been tested in the Unity Editor or VRChat. Only its
> structure, metadata, editor-only configuration, and automated tests have
> been verified. Compatibility with specific Unity, NDMF, Modular Avatar, or
> Integral versions is not guaranteed. Back up the Unity project before use.

## Setup

1. Install NDMF and Modular Avatar through VPM.
2. Patch the Avatar with PrismStudio UniversalPatcher and select Integral.
3. Import `IntegralCaptureBridge-1.0.0.unitypackage` through
   `Assets → Import Package → Custom Package`.
   For source development, this folder can alternatively be added as a local
   UPM package through Unity Package Manager.
4. Build the Avatar normally. The NDMF pass moves
   `PrismStudio/CameraSpecific/Integral/DisplayHead/ViewPosition/Display`
   to the top-right, selects the VRChat UI layer, and preserves the existing
   PrismStudio preview material and RenderTexture.
5. Start PSC, choose Integral, and use **Calibrate viewfinder** if VRChat FOV,
   aspect ratio, or Avatar layout differs from the default.

PSC sends `/usercamera/ShowUIInCamera=false` before enabling the result stream,
so the UI-layer preview HUD is excluded from `VRCSender1`.

The `.unitypackage` contains only the editor `.cs` and `.asmdef`. NDMF and
Modular Avatar are dependencies and are not bundled.

#if UNITY_EDITOR
using System;
using nadena.dev.ndmf;
using UnityEngine;

[assembly: ExportsPlugin(typeof(PSC.IntegralCaptureBridge.IntegralCaptureBridgePlugin))]

namespace PSC.IntegralCaptureBridge
{
    public sealed class IntegralCaptureBridgePlugin : Plugin<IntegralCaptureBridgePlugin>
    {
        private const string PrismRootPath = "PrismStudio";
        private const string IntegralRootPath = "CameraSpecific/Integral";
        private const string DisplayPath =
            "CameraSpecific/Integral/DisplayHead/ViewPosition/Display";
        private const int VrcUiLayer = 5;

        public override string QualifiedName =>
            "dev.mcpvplock09.psc.integral-capture-bridge";

        public override string DisplayName => "PSC Integral Capture Bridge";

        protected override void Configure()
        {
            InPhase(BuildPhase.Transforming)
                .AfterPlugin("harunadev.UniversalAutoPatcher")
                .Run("Anchor Integral Preview HUD for PSC", AnchorPreviewDisplay);
        }

        private static void AnchorPreviewDisplay(BuildContext context)
        {
            Transform prismRoot = context.AvatarRootObject.transform.Find(PrismRootPath);
            if (prismRoot == null)
            {
                return;
            }

            Transform integralRoot = prismRoot.Find(IntegralRootPath);
            if (integralRoot == null)
            {
                return;
            }

            Transform display = prismRoot.Find(DisplayPath);
            if (display == null)
            {
                throw new InvalidOperationException(
                    "PSC Integral Capture Bridge could not find " +
                    $"'{PrismRootPath}/{DisplayPath}'. Re-patch the avatar with " +
                    "PrismStudio 1.17 UniversalPatcher."
                );
            }

            Renderer renderer = display.GetComponent<Renderer>();
            if (renderer == null)
            {
                throw new InvalidOperationException(
                    "The PrismStudio Integral Preview Display has no Renderer."
                );
            }

            // Calibrated for a 16:9 VRChat client with a 60 degree vertical FOV.
            // PSC can persist a different normalized crop when the FOV changes.
            display.localPosition = new Vector3(0.772f, 0.448f, 1.175f);
            display.localScale = new Vector3(0.724f, 0.407f, 0.407f);
            display.gameObject.layer = VrcUiLayer;
            renderer.enabled = true;
        }
    }
}
#endif

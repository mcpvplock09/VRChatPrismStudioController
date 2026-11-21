#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.Linq;
using nadena.dev.ndmf;
using nadena.dev.ndmf.localization;
using PSC.IntegralCaptureBridge;
using UnityEngine;

[assembly: ExportsPlugin(typeof(PSC.IntegralCaptureBridge.IntegralCaptureBridgePlugin))]

namespace PSC.IntegralCaptureBridge
{
    public sealed class IntegralCaptureBridgePlugin : Plugin<IntegralCaptureBridgePlugin>
    {
        private const string QualifiedPluginName =
            "dev.mcpvplock09.psc.integral-capture-bridge";
        private const string UniversalPatcherPluginName =
            "harunadev.UniversalAutoPatcher";
        private const string ModularAvatarPluginName =
            "nadena.dev.modular-avatar";
        private const string DisplayPath =
            "PrismStudio/CameraSpecific/Integral/DisplayHead/ViewPosition/Display";
        private const string DisplayAnchorName = "Display Anchor";
        private const int VrcUiLayer = 5;
        private const float MinimumScale = 0.00001f;

        public override string QualifiedName => QualifiedPluginName;
        public override string DisplayName => "PSC Integral Capture Bridge";

        protected override void Configure()
        {
            InPhase(BuildPhase.Transforming)
                .AfterPlugin(UniversalPatcherPluginName)
                .AfterPlugin(ModularAvatarPluginName)
                .Run("Apply PSC Integral capture anchor", ConfigureBridge);

            InPhase(BuildPhase.Optimizing)
                .AfterPlugin(ModularAvatarPluginName)
                .Run("Remove PSC Integral capture markers", CleanupMarkers);
        }

        private static void ConfigureBridge(BuildContext context)
        {
            PscIntegralCaptureBridge[] markers = context.AvatarRootObject
                .GetComponentsInChildren<PscIntegralCaptureBridge>(true);
            PscIntegralCaptureBridge[] enabledMarkers = markers
                .Where(marker => marker != null && marker.installBridge)
                .ToArray();
            if (enabledMarkers.Length == 0)
            {
                return;
            }
            if (enabledMarkers.Length > 1)
            {
                ErrorReport.ReportError(
                    new IntegralBridgeError(
                        enabledMarkers[0].gameObject,
                        ErrorKeys.MultiplePrefabs
                    )
                );
                return;
            }

            PscIntegralCaptureBridge marker = enabledMarkers[0];
            Transform anchor = marker.transform.Find(DisplayAnchorName);
            if (anchor == null)
            {
                ErrorReport.ReportError(
                    new IntegralBridgeError(
                        marker.gameObject,
                        ErrorKeys.MissingAnchor
                    )
                );
                return;
            }

            Transform display = context.AvatarRootObject.transform.Find(
                DisplayPath
            );
            if (display == null)
            {
                ErrorReport.ReportError(
                    new IntegralBridgeError(
                        marker.gameObject,
                        ErrorKeys.MissingDisplay
                    )
                );
                return;
            }

            Renderer renderer = display.GetComponent<Renderer>();
            if (renderer == null)
            {
                ErrorReport.ReportError(
                    new IntegralBridgeError(
                        marker.gameObject,
                        ErrorKeys.MissingRenderer
                    )
                );
                return;
            }
            if (display.parent == null
                || !TryConvertScale(
                    anchor.lossyScale,
                    display.parent.lossyScale,
                    out Vector3 localScale
                ))
            {
                ErrorReport.ReportError(
                    new IntegralBridgeError(
                        marker.gameObject,
                        ErrorKeys.InvalidScale
                    )
                );
                return;
            }

            display.localPosition = display.parent.InverseTransformPoint(
                anchor.position
            );
            display.localScale = localScale;
            display.gameObject.layer = VrcUiLayer;
            renderer.enabled = true;
        }

        private static void CleanupMarkers(BuildContext context)
        {
            foreach (PscIntegralCaptureBridge marker in context.AvatarRootObject
                         .GetComponentsInChildren<PscIntegralCaptureBridge>(true))
            {
                if (marker != null)
                {
                    UnityEngine.Object.DestroyImmediate(marker.gameObject);
                }
            }
        }

        private static bool TryConvertScale(
            Vector3 source,
            Vector3 parent,
            out Vector3 result
        )
        {
            if (Mathf.Abs(parent.x) < MinimumScale
                || Mathf.Abs(parent.y) < MinimumScale
                || Mathf.Abs(parent.z) < MinimumScale)
            {
                result = Vector3.one;
                return false;
            }

            result = new Vector3(
                source.x / parent.x,
                source.y / parent.y,
                source.z / parent.z
            );
            return !float.IsNaN(result.x)
                && !float.IsNaN(result.y)
                && !float.IsNaN(result.z)
                && !float.IsInfinity(result.x)
                && !float.IsInfinity(result.y)
                && !float.IsInfinity(result.z);
        }

        private static class ErrorKeys
        {
            public const string MultiplePrefabs =
                "PSC/IntegralBridge/MultiplePrefabs";
            public const string MissingAnchor =
                "PSC/IntegralBridge/MissingAnchor";
            public const string MissingDisplay =
                "PSC/IntegralBridge/MissingDisplay";
            public const string MissingRenderer =
                "PSC/IntegralBridge/MissingRenderer";
            public const string InvalidScale =
                "PSC/IntegralBridge/InvalidScale";
        }

        private sealed class IntegralBridgeError : SimpleError
        {
            private static readonly Dictionary<string, string> Messages =
                new Dictionary<string, string>
                {
                    [ErrorKeys.MultiplePrefabs] =
                        "Multiple enabled Integral Capture Bridge prefabs",
                    [ErrorKeys.MultiplePrefabs + ":description"] =
                        "Keep only one enabled bridge prefab under the Avatar.",
                    [ErrorKeys.MultiplePrefabs + ":hint"] =
                        "Remove or disable the extra PSC Integral Capture Bridge prefabs.",
                    [ErrorKeys.MissingAnchor] =
                        "Integral Capture Bridge is missing its Display Anchor",
                    [ErrorKeys.MissingAnchor + ":description"] =
                        "The installed bridge prefab is incomplete or was modified.",
                    [ErrorKeys.MissingAnchor + ":hint"] =
                        "Re-import IntegralCaptureBridge-1.1.0 and use the packaged prefab.",
                    [ErrorKeys.MissingDisplay] =
                        "PrismStudio Integral preview display was not found",
                    [ErrorKeys.MissingDisplay + ":description"] =
                        "Expected PrismStudio/CameraSpecific/Integral/DisplayHead/ViewPosition/Display.",
                    [ErrorKeys.MissingDisplay + ":hint"] =
                        "Patch the Avatar with PrismStudio 1.17 UniversalPatcher and select Integral.",
                    [ErrorKeys.MissingRenderer] =
                        "PrismStudio Integral preview display has no Renderer",
                    [ErrorKeys.MissingRenderer + ":description"] =
                        "The selected Integral display cannot be enabled for window capture.",
                    [ErrorKeys.MissingRenderer + ":hint"] =
                        "Re-patch the Avatar with a supported PrismStudio 1.17 Integral setup.",
                    [ErrorKeys.InvalidScale] =
                        "Integral Capture Bridge cannot convert its display scale",
                    [ErrorKeys.InvalidScale + ":description"] =
                        "The Head or PrismStudio display parent has a zero or invalid scale.",
                    [ErrorKeys.InvalidScale + ":hint"] =
                        "Reset the Avatar and PrismStudio hierarchy to non-zero scales, then rebuild.",
                };

            private static readonly Localizer ErrorLocalizer = new Localizer(
                "en-US",
                () => new List<(string, Func<string, string>)>
                {
                    (
                        "en-US",
                        key => Messages.TryGetValue(key, out string value)
                            ? value
                            : null
                    ),
                }
            );

            private readonly string _titleKey;

            public IntegralBridgeError(GameObject relatedObject, string titleKey)
            {
                _titleKey = titleKey;
                if (relatedObject != null)
                {
                    _references.Add(
                        ObjectRegistry.GetReference(relatedObject)
                    );
                }
            }

            public override Localizer Localizer => ErrorLocalizer;
            public override string TitleKey => _titleKey;
            public override ErrorSeverity Severity => ErrorSeverity.Error;
        }
    }
}
#endif

#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.Linq;
using nadena.dev.modular_avatar.core;
using nadena.dev.ndmf;
using PSC.OchikageOscBridge;
using UnityEditor;
using UnityEditor.Animations;
using UnityEngine;
using UnityEngine.Animations;
using VRC.SDK3.Avatars.Components;

[assembly: ExportsPlugin(typeof(PSC.OchikageOscBridge.OchikageOscBridgePlugin))]

namespace PSC.OchikageOscBridge
{
    public sealed class OchikageOscBridgePlugin : Plugin<OchikageOscBridgePlugin>
    {
        private const string QualifiedPluginName =
            "dev.mcpvplock09.psc.ochikage-osc-bridge";
        private const string ModularAvatarPluginName =
            "nadena.dev.modular-avatar";
        private const string GeneratedObjectName =
            "PSC Ochikage OSC Bridge Generated";
        private const int LayerPriority = 100;

        private static readonly string[] NativeSignature =
        {
            "Ochikage/Enable",
            "Ochikage/SetShadowtDir",
            "Ochikage/BluarScale",
            "Ochikage/ColorR",
            "Ochikage/ColorG",
            "Ochikage/ColorB",
            "Ochikage/ColorA",
            "Ochikage/IsLocal",
        };

        private static readonly BridgeParameter[] BridgeParameters =
        {
            new BridgeParameter("PSC/Ochikage/Azimuth", 0.5f),
            new BridgeParameter("PSC/Ochikage/Elevation", 0.5f),
            new BridgeParameter("PSC/Ochikage/OffsetX", 0.5f),
            new BridgeParameter("PSC/Ochikage/OffsetY", 0.5f),
            new BridgeParameter("PSC/Ochikage/OffsetZ", 0.5f),
            new BridgeParameter("PSC/Ochikage/Scale", 3f / 48f),
        };

        public override string QualifiedName => QualifiedPluginName;
        public override string DisplayName => "PSC Ochikage OSC Bridge";

        protected override void Configure()
        {
            InPhase(BuildPhase.Transforming)
                .BeforePlugin(ModularAvatarPluginName)
                .Run("Install optional Ochikage OSC bridge", ConfigureBridge);

            InPhase(BuildPhase.Optimizing)
                .AfterPlugin(ModularAvatarPluginName)
                .Run("Remove Ochikage OSC bridge markers", CleanupMarkers);
        }

        private static void ConfigureBridge(BuildContext context)
        {
            PscOchikageOscBridge[] markers = context.AvatarRootObject
                .GetComponentsInChildren<PscOchikageOscBridge>(true);
            PscOchikageOscBridge[] enabledMarkers = markers
                .Where(marker => marker != null && marker.installBridge)
                .ToArray();
            if (enabledMarkers.Length == 0)
            {
                return;
            }
            if (enabledMarkers.Length > 1)
            {
                throw new InvalidOperationException(
                    "PSC Ochikage OSC Bridge found more than one enabled marker. " +
                    "Keep only one bridge prefab enabled per Avatar."
                );
            }

            GameObject markerObject = enabledMarkers[0].gameObject;
            Transform ochikageRoot = FindOchikageRoot(context.AvatarRootObject);
            ValidateStructure(ochikageRoot);
            RemovePreviousGeneratedSetup(ochikageRoot, markerObject);
            AddDirectionConstraint(ochikageRoot);
            AnimatorController controller = BuildAnimatorController(
                context,
                ochikageRoot
            );
            InstallModularAvatarComponents(
                markerObject,
                ochikageRoot,
                controller
            );
        }

        private static void CleanupMarkers(BuildContext context)
        {
            foreach (PscOchikageOscBridge marker in context.AvatarRootObject
                         .GetComponentsInChildren<PscOchikageOscBridge>(true))
            {
                if (marker != null)
                {
                    UnityEngine.Object.DestroyImmediate(marker.gameObject);
                }
            }
        }

        private static Transform FindOchikageRoot(GameObject avatarRoot)
        {
            List<Transform> candidates = new List<Transform>();
            foreach (ModularAvatarParameters parameters in avatarRoot
                         .GetComponentsInChildren<ModularAvatarParameters>(true))
            {
                HashSet<string> names = new HashSet<string>(
                    parameters.parameters
                        .Select(item => item.nameOrPrefix)
                );
                if (NativeSignature.All(names.Contains))
                {
                    candidates.Add(parameters.transform);
                }
            }

            candidates = candidates.Distinct().ToList();
            if (candidates.Count == 0)
            {
                throw new InvalidOperationException(
                    "PSC Ochikage OSC Bridge could not find Ochikage 1.3.x. " +
                    "Add the official OchikageMA prefab under this Avatar and " +
                    "make sure Modular Avatar is installed."
                );
            }
            if (candidates.Count > 1)
            {
                throw new InvalidOperationException(
                    "PSC Ochikage OSC Bridge found multiple Ochikage 1.3.x " +
                    "parameter roots. Keep only one OchikageMA prefab per Avatar."
                );
            }
            return candidates[0];
        }

        private static void ValidateStructure(Transform ochikageRoot)
        {
            if (ochikageRoot.Find("PositionConstraint/RotatePivot") == null
                || ochikageRoot.Find(
                    "PositionConstraint/RotatePivot/Offset/Camera/LocalCamera"
                ) == null
                || ochikageRoot.Find(
                    "PositionConstraint/RotatePivot/Offset/Camera/WorldCamera"
                ) == null
                || ochikageRoot.Find("Black") == null)
            {
                throw new InvalidOperationException(
                    "PSC Ochikage OSC Bridge: unsupported Ochikage hierarchy. " +
                    "Only the verified 1.3.x structure is supported."
                );
            }
            Renderer black = ochikageRoot.Find("Black")
                .GetComponent<Renderer>();
            if (black == null || black.sharedMaterial == null
                || !black.sharedMaterial.HasProperty("_Size"))
            {
                throw new InvalidOperationException(
                    "PSC Ochikage OSC Bridge: Ochikage Black material does not " +
                    "expose _Size. Install Ochikage 1.3.x before the bridge."
                );
            }
        }

        private static void RemovePreviousGeneratedSetup(
            Transform ochikageRoot,
            GameObject markerObject
        )
        {
            Transform previous = ochikageRoot.Find(
                "PositionConstraint/PSCDirectionNeutral"
            );
            if (previous != null)
            {
                UnityEngine.Object.DestroyImmediate(previous.gameObject);
            }
            foreach (ModularAvatarParameters parameters in markerObject
                         .GetComponents<ModularAvatarParameters>())
            {
                UnityEngine.Object.DestroyImmediate(parameters);
            }
            foreach (ModularAvatarMergeAnimator merge in markerObject
                         .GetComponents<ModularAvatarMergeAnimator>())
            {
                UnityEngine.Object.DestroyImmediate(merge);
            }
        }

        private static void AddDirectionConstraint(Transform ochikageRoot)
        {
            Transform positionConstraint = ochikageRoot.Find(
                "PositionConstraint"
            );
            Transform nativeRotatePivot = ochikageRoot.Find(
                "PositionConstraint/RotatePivot"
            );
            LookAtConstraint lookAt =
                nativeRotatePivot.GetComponent<LookAtConstraint>();
            if (lookAt != null)
            {
                lookAt.enabled = false;
                UnityEngine.Object.DestroyImmediate(lookAt);
            }

            GameObject neutral = new GameObject("PSCDirectionNeutral");
            neutral.transform.SetParent(positionConstraint, false);
            neutral.transform.localRotation = nativeRotatePivot.localRotation;

            GameObject yaw = new GameObject("PSCDirectionYaw");
            yaw.transform.SetParent(neutral.transform, false);
            GameObject pitch = new GameObject("PSCDirectionPitch");
            pitch.transform.SetParent(yaw.transform, false);

            GameObject replacement = InstantiateRotationConstraintTemplate(
                positionConstraint,
                nativeRotatePivot
            );
            RotationConstraint copy =
                replacement.GetComponent<RotationConstraint>();
            if (copy == null)
            {
                throw new InvalidOperationException(
                    "PSC Ochikage OSC Bridge could not install a " +
                    "RotationConstraint template."
                );
            }
            copy.constraintActive = true;
            copy.locked = true;
            copy.weight = 1f;
            copy.rotationAtRest = Vector3.zero;
            copy.rotationOffset = Vector3.zero;
            copy.rotationAxis = Axis.X | Axis.Y | Axis.Z;
            copy.SetSources(
                new List<ConstraintSource>
                {
                    new ConstraintSource
                    {
                        sourceTransform = pitch.transform,
                        weight = 1f,
                    },
                }
            );
            UnityEngine.Object.DestroyImmediate(nativeRotatePivot.gameObject);
        }

        private static GameObject InstantiateRotationConstraintTemplate(
            Transform parent,
            Transform nativeRotatePivot
        )
        {
            string templatePath = new[]
                {
                    "Packages/dev.mcpvplock09.psc.ochikage-osc-bridge/" +
                    "Runtime/Prefabs/PSC Rotation Constraint Template.prefab",
                    "Assets/PSC/OchikageOscBridge/Runtime/Prefabs/" +
                    "PSC Rotation Constraint Template.prefab",
                }
                .FirstOrDefault(
                    path => AssetDatabase.LoadAssetAtPath<GameObject>(path)
                        != null
                );
            if (string.IsNullOrEmpty(templatePath))
            {
                string[] guids = AssetDatabase.FindAssets(
                    "PSC Rotation Constraint Template t:Prefab"
                );
                templatePath = guids
                    .Select(AssetDatabase.GUIDToAssetPath)
                    .FirstOrDefault(
                        path => System.IO.Path.GetFileNameWithoutExtension(path)
                            == "PSC Rotation Constraint Template"
                    );
            }
            if (string.IsNullOrEmpty(templatePath))
            {
                throw new InvalidOperationException(
                    "PSC Ochikage OSC Bridge could not find the packaged " +
                    "RotationConstraint template prefab."
                );
            }
            GameObject prefab = AssetDatabase.LoadAssetAtPath<GameObject>(
                templatePath
            );
            if (prefab == null)
            {
                throw new InvalidOperationException(
                    "PSC Ochikage OSC Bridge could not load the packaged " +
                    "RotationConstraint template prefab."
                );
            }

            GameObject replacement = UnityEngine.Object.Instantiate(
                prefab,
                parent
            );
            replacement.name = "RotatePivot";
            replacement.transform.localPosition =
                nativeRotatePivot.localPosition;
            replacement.transform.localRotation =
                nativeRotatePivot.localRotation;
            replacement.transform.localScale = nativeRotatePivot.localScale;
            replacement.transform.SetSiblingIndex(
                nativeRotatePivot.GetSiblingIndex()
            );
            foreach (Transform child in nativeRotatePivot
                         .Cast<Transform>()
                         .ToArray())
            {
                child.SetParent(replacement.transform, false);
            }
            return replacement;
        }

        private static AnimatorController BuildAnimatorController(
            BuildContext context,
            Transform ochikageRoot
        )
        {
            AnimatorController controller = new AnimatorController
            {
                name = "PSC_OchikageOSCBridge",
            };
            controller.parameters = BridgeParameters
                .Select(parameter => new AnimatorControllerParameter
                {
                    name = parameter.Name,
                    type = AnimatorControllerParameterType.Float,
                    defaultFloat = parameter.DefaultValue,
                })
                .ToArray();

            List<AnimatorControllerLayer> layers =
                new List<AnimatorControllerLayer>
                {
                    CreateYawLayer(context, controller),
                    CreatePitchLayer(context, controller),
                    CreatePositionLayer(
                        context,
                        controller,
                        "PSC Ochikage X",
                        "PSC/Ochikage/OffsetX",
                        "m_TranslationOffset.x"
                    ),
                    CreatePositionLayer(
                        context,
                        controller,
                        "PSC Ochikage Y",
                        "PSC/Ochikage/OffsetY",
                        "m_TranslationOffset.y"
                    ),
                    CreatePositionLayer(
                        context,
                        controller,
                        "PSC Ochikage Z",
                        "PSC/Ochikage/OffsetZ",
                        "m_TranslationOffset.z"
                    ),
                    CreateScaleLayer(context, controller, ochikageRoot),
                };
            controller.layers = layers.ToArray();
            controller.name = "PSC_OchikageOSCBridge";
            context.AssetSaver.SaveAsset(controller);
            return controller;
        }

        private static AnimatorControllerLayer CreateYawLayer(
            BuildContext context,
            AnimatorController controller
        )
        {
            BlendTree tree = new BlendTree
            {
                name = "PSC Ochikage Yaw",
                blendType = BlendTreeType.Simple1D,
                blendParameter = "PSC/Ochikage/Azimuth",
                useAutomaticThresholds = false,
                minThreshold = 0f,
                maxThreshold = 1f,
            };
            const int steps = 16;
            for (int index = 0; index <= steps; index++)
            {
                float threshold = index / (float)steps;
                float yaw = -180f + threshold * 360f;
                AnimationClip clip = CreateRotationClip(
                    "PSC_Yaw_" + index,
                    "PositionConstraint/PSCDirectionNeutral/PSCDirectionYaw",
                    Quaternion.Euler(0f, yaw, 0f)
                );
                context.AssetSaver.SaveAsset(clip);
                tree.AddChild(clip, threshold);
            }
            context.AssetSaver.SaveAsset(tree);
            return CreateLayer(controller, tree, "PSC Ochikage Yaw");
        }

        private static AnimatorControllerLayer CreatePitchLayer(
            BuildContext context,
            AnimatorController controller
        )
        {
            BlendTree tree = new BlendTree
            {
                name = "PSC Ochikage Pitch",
                blendType = BlendTreeType.Simple1D,
                blendParameter = "PSC/Ochikage/Elevation",
                useAutomaticThresholds = false,
                minThreshold = 0f,
                maxThreshold = 1f,
            };
            const int steps = 12;
            for (int index = 0; index <= steps; index++)
            {
                float threshold = index / (float)steps;
                float elevation = -90f + threshold * 180f;
                AnimationClip clip = CreateRotationClip(
                    "PSC_Pitch_" + index,
                    "PositionConstraint/PSCDirectionNeutral/PSCDirectionYaw/" +
                    "PSCDirectionPitch",
                    Quaternion.Euler(-elevation, 0f, 0f)
                );
                context.AssetSaver.SaveAsset(clip);
                tree.AddChild(clip, threshold);
            }
            context.AssetSaver.SaveAsset(tree);
            return CreateLayer(controller, tree, "PSC Ochikage Pitch");
        }

        private static AnimatorControllerLayer CreatePositionLayer(
            BuildContext context,
            AnimatorController controller,
            string layerName,
            string parameterName,
            string property
        )
        {
            BlendTree tree = new BlendTree
            {
                name = layerName,
                blendType = BlendTreeType.Simple1D,
                blendParameter = parameterName,
                useAutomaticThresholds = false,
                minThreshold = 0f,
                maxThreshold = 1f,
            };
            foreach (float threshold in new[] { 0f, 0.5f, 1f })
            {
                float meters = -1f + threshold * 2f;
                AnimationClip clip = CreateFloatClip(
                    layerName.Replace(" ", "_") + "_" + threshold,
                    "PositionConstraint",
                    typeof(PositionConstraint),
                    property,
                    meters
                );
                context.AssetSaver.SaveAsset(clip);
                tree.AddChild(clip, threshold);
            }
            context.AssetSaver.SaveAsset(tree);
            return CreateLayer(controller, tree, layerName);
        }

        private static AnimatorControllerLayer CreateScaleLayer(
            BuildContext context,
            AnimatorController controller,
            Transform ochikageRoot
        )
        {
            const string parameterName = "PSC/Ochikage/Scale";
            BlendTree tree = new BlendTree
            {
                name = "PSC Ochikage Scale",
                blendType = BlendTreeType.Simple1D,
                blendParameter = parameterName,
                useAutomaticThresholds = false,
                minThreshold = 0f,
                maxThreshold = 1f,
            };
            foreach (float[] sample in new[]
                     {
                         new[] { 0f, 2f },
                         new[] { 3f / 48f, 5f },
                         new[] { 1f, 50f },
                     })
            {
                AnimationClip clip = CreateScaleClip(
                    "PSC_Scale_" + sample[0].ToString("F4"),
                    ochikageRoot,
                    sample[1]
                );
                context.AssetSaver.SaveAsset(clip);
                tree.AddChild(clip, sample[0]);
            }
            context.AssetSaver.SaveAsset(tree);
            return CreateLayer(controller, tree, "PSC Ochikage Scale");
        }

        private static AnimatorControllerLayer CreateLayer(
            AnimatorController controller,
            Motion motion,
            string name
        )
        {
            AnimatorStateMachine machine =
                new AnimatorStateMachine
                {
                    name = name,
                    hideFlags = HideFlags.HideInHierarchy,
                };
            AnimatorState state = machine.AddState(name + " State");
            state.motion = motion;
            state.writeDefaultValues = true;
            machine.defaultState = state;
            return new AnimatorControllerLayer
            {
                name = name,
                stateMachine = machine,
                defaultWeight = 1f,
            };
        }

        private static AnimationClip CreateRotationClip(
            string name,
            string path,
            Quaternion rotation
        )
        {
            AnimationClip clip = new AnimationClip { name = name };
            SetFloatCurve(clip, path, "localRotation.x", rotation.x);
            SetFloatCurve(clip, path, "localRotation.y", rotation.y);
            SetFloatCurve(clip, path, "localRotation.z", rotation.z);
            SetFloatCurve(clip, path, "localRotation.w", rotation.w);
            return clip;
        }

        private static AnimationClip CreateFloatClip(
            string name,
            string path,
            Type type,
            string property,
            float value
        )
        {
            AnimationClip clip = new AnimationClip { name = name };
            SetFloatCurve(clip, path, type, property, value);
            return clip;
        }

        private static AnimationClip CreateScaleClip(
            string name,
            Transform ochikageRoot,
            float scale
        )
        {
            AnimationClip clip = new AnimationClip { name = name };
            Renderer black = ochikageRoot.Find("Black")
                .GetComponent<Renderer>();
            SetFloatCurve(
                clip,
                "Black",
                black.GetType(),
                "material._Size",
                scale
            );
            SetFloatCurve(
                clip,
                "PositionConstraint/RotatePivot/Offset/Camera/LocalCamera",
                typeof(Camera),
                "orthographicSize",
                scale
            );
            SetFloatCurve(
                clip,
                "PositionConstraint/RotatePivot/Offset/Camera/WorldCamera",
                typeof(Camera),
                "orthographicSize",
                scale
            );
            return clip;
        }

        private static void SetFloatCurve(
            AnimationClip clip,
            string path,
            string property,
            float value
        )
        {
            SetFloatCurve(clip, path, typeof(Transform), property, value);
        }

        private static void SetFloatCurve(
            AnimationClip clip,
            string path,
            Type type,
            string property,
            float value
        )
        {
            EditorCurveBinding binding = EditorCurveBinding.FloatCurve(
                path,
                type,
                property
            );
            AnimationUtility.SetEditorCurve(
                clip,
                binding,
                AnimationCurve.Constant(0f, 0f, value)
            );
        }

        private static void InstallModularAvatarComponents(
            GameObject markerObject,
            Transform ochikageRoot,
            RuntimeAnimatorController controller
        )
        {
            ModularAvatarParameters parameters =
                markerObject.AddComponent<ModularAvatarParameters>();
            parameters.parameters = BridgeParameters
                .Select(parameter => new ParameterConfig
                {
                    nameOrPrefix = parameter.Name,
                    remapTo = string.Empty,
                    internalParameter = false,
                    isPrefix = false,
                    syncType = ParameterSyncType.Float,
                    localOnly = true,
                    defaultValue = parameter.DefaultValue,
                    saved = true,
                    hasExplicitDefaultValue = true,
                })
                .ToList();

            ModularAvatarMergeAnimator merge =
                markerObject.AddComponent<ModularAvatarMergeAnimator>();
            merge.animator = controller;
            merge.layerType = VRCAvatarDescriptor.AnimLayerType.FX;
            merge.deleteAttachedAnimator = false;
            merge.pathMode = MergeAnimatorPathMode.Relative;
            merge.relativePathRoot.Set(ochikageRoot.gameObject);
            merge.layerPriority = LayerPriority;
            merge.matchAvatarWriteDefaults = true;
            merge.mergeAnimatorMode = MergeAnimatorMode.Append;
        }

        private sealed class BridgeParameter
        {
            public BridgeParameter(string name, float defaultValue)
            {
                Name = name;
                DefaultValue = defaultValue;
            }

            public string Name { get; }
            public float DefaultValue { get; }
        }
    }
}
#endif

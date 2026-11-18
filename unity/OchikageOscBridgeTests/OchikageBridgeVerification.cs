#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using nadena.dev.modular_avatar.core;
using PSC.OchikageOscBridge;
using UnityEditor;
using UnityEditor.Animations;
using UnityEngine;
using UnityEngine.Animations;
using VRC.SDK3.Avatars.Components;
using VRC.SDK3.Avatars.ScriptableObjects;

namespace PSC.OchikageOscBridge.Tests
{
    public static class OchikageBridgeVerification
    {
        private const string RootAssetFolder =
            "Assets/ZZZ_OchikageBridgeVerification";

        public static void Run()
        {
            GameObject avatar = null;
            try
            {
                AssetDatabase.DeleteAsset(RootAssetFolder);
                Directory.CreateDirectory(RootAssetFolder);
                AssetDatabase.ImportAsset(
                    RootAssetFolder + "/OchikageBridgeTest.shader",
                    ImportAssetOptions.ForceSynchronousImport
                );

                avatar = new GameObject("SyntheticOchikageAvatar");
                VRCAvatarDescriptor descriptor =
                    avatar.AddComponent<VRCAvatarDescriptor>();
                AnimatorController sourceFx = CreateSourceFx();
                InitializeAnimationLayers(descriptor, sourceFx);
                avatar.AddComponent<Animator>().runtimeAnimatorController =
                    sourceFx;
                descriptor.expressionParameters =
                    ScriptableObject.CreateInstance<VRCExpressionParameters>();
                descriptor.expressionParameters.parameters =
                    Array.Empty<VRCExpressionParameters.Parameter>();
                AssetDatabase.CreateAsset(
                    descriptor.expressionParameters,
                    RootAssetFolder + "/Expressions.asset"
                );

                Transform ochikage = CreateOchikage(avatar.transform);
                AddNativeParameters(ochikage.gameObject);
                GameObject bridge = new GameObject("BridgeMarker");
                bridge.transform.SetParent(avatar.transform, false);
                bridge.AddComponent<PscOchikageOscBridge>();

                nadena.dev.ndmf.AvatarProcessor.ProcessAvatar(avatar);

                Assert(
                    avatar.GetComponentInChildren<PscOchikageOscBridge>(true)
                    == null,
                    "bridge marker was not removed"
                );
                Transform neutral = avatar
                    .GetComponentsInChildren<Transform>(true)
                    .FirstOrDefault(
                        transform => transform.name == "PSCDirectionNeutral"
                    );
                if (neutral == null)
                {
                    Debug.Log("PROCESSED_HIERARCHY\n" + DumpHierarchy(avatar.transform));
                    foreach (Transform match in Resources
                                 .FindObjectsOfTypeAll<Transform>()
                                 .Where(item =>
                                     item.name == "PSCDirectionNeutral"))
                    {
                        Debug.Log(
                            "GLOBAL_PROXY " +
                            (match.parent != null
                                ? match.parent.name
                                : "<no parent>")
                        );
                    }
                }
                Assert(neutral != null, "direction proxy was not generated");
                Transform rotatePivot = avatar
                    .GetComponentsInChildren<Transform>(true)
                    .FirstOrDefault(
                        transform => transform.name == "RotatePivot"
                    );
                Assert(rotatePivot != null, "RotatePivot is missing");
                LookAtConstraint lookAt =
                    rotatePivot.GetComponent<LookAtConstraint>();
                Assert(
                    lookAt == null,
                    "native LookAtConstraint was not removed"
                );
                RotationConstraint copy =
                    rotatePivot.GetComponent<RotationConstraint>();
                List<ConstraintSource> sources = new List<ConstraintSource>();
                if (copy != null)
                {
                    copy.GetSources(sources);
                }
                Assert(
                    copy != null && sources.Count == 1,
                    "bridge RotationConstraint was not installed"
                );

                VRCAvatarDescriptor processed =
                    avatar.GetComponent<VRCAvatarDescriptor>();
                AnimatorController finalFx = processed.baseAnimationLayers
                    .First(layer => layer.type
                        == VRCAvatarDescriptor.AnimLayerType.FX)
                    .animatorController as AnimatorController;
                Assert(finalFx != null, "processed FX controller is missing");
                string[] expectedLayers =
                {
                    "PSC Ochikage Yaw",
                    "PSC Ochikage Pitch",
                    "PSC Ochikage X",
                    "PSC Ochikage Y",
                    "PSC Ochikage Z",
                    "PSC Ochikage Scale",
                };
                foreach (string expected in expectedLayers)
                {
                    Assert(
                        finalFx.layers.Any(layer => layer.name == expected),
                        "missing merged animator layer: " + expected
                    );
                }

                VRCExpressionParameters expressions =
                    processed.expressionParameters;
                Assert(
                    expressions != null && expressions.parameters != null,
                    "processed expression parameters are missing"
                );
                foreach (string name in new[]
                         {
                             "PSC/Ochikage/Azimuth",
                             "PSC/Ochikage/Elevation",
                             "PSC/Ochikage/OffsetX",
                             "PSC/Ochikage/OffsetY",
                             "PSC/Ochikage/OffsetZ",
                             "PSC/Ochikage/Scale",
                         })
                {
                    VRCExpressionParameters.Parameter parameter =
                        expressions.parameters.FirstOrDefault(
                            item => item.name == name
                        );
                    Assert(parameter != null, "missing bridge parameter: " + name);
                    Assert(
                        !parameter.networkSynced,
                        "bridge parameter unexpectedly synced: " + name
                    );
                }

                Debug.Log("PSC_OCHIKAGE_BRIDGE_VERIFICATION_OK");
            }
            catch (Exception exception)
            {
                Debug.LogException(exception);
                throw;
            }
            finally
            {
                if (avatar != null)
                {
                    UnityEngine.Object.DestroyImmediate(avatar);
                }
                AssetDatabase.DeleteAsset(RootAssetFolder);
            }
        }

        private static void InitializeAnimationLayers(
            VRCAvatarDescriptor descriptor,
            AnimatorController fx
        )
        {
            descriptor.customizeAnimationLayers = true;
            descriptor.specialAnimationLayers =
                Array.Empty<VRCAvatarDescriptor.CustomAnimLayer>();
            descriptor.baseAnimationLayers =
                new[]
                {
                    DefaultLayer(VRCAvatarDescriptor.AnimLayerType.Base),
                    DefaultLayer(VRCAvatarDescriptor.AnimLayerType.Additive),
                    DefaultLayer(VRCAvatarDescriptor.AnimLayerType.Gesture),
                    DefaultLayer(VRCAvatarDescriptor.AnimLayerType.Action),
                    new VRCAvatarDescriptor.CustomAnimLayer
                    {
                        type = VRCAvatarDescriptor.AnimLayerType.FX,
                        isDefault = false,
                        animatorController = fx,
                    },
                };
        }

        private static VRCAvatarDescriptor.CustomAnimLayer DefaultLayer(
            VRCAvatarDescriptor.AnimLayerType type
        )
        {
            return new VRCAvatarDescriptor.CustomAnimLayer
            {
                type = type,
                isDefault = true,
            };
        }

        private static AnimatorController CreateSourceFx()
        {
            AnimatorController controller = new AnimatorController
            {
                name = "SyntheticOchikageFX",
            };
            controller.AddParameter(
                "Ochikage/Enable",
                AnimatorControllerParameterType.Bool
            );
            AnimatorControllerLayer layer = new AnimatorControllerLayer
            {
                name = "Ochikage Base",
                defaultWeight = 1f,
                stateMachine = new AnimatorStateMachine
                {
                    name = "Ochikage Base",
                },
            };
            AnimatorState state = layer.stateMachine.AddState("Enabled");
            layer.stateMachine.defaultState = state;
            controller.layers = new[] { layer };
            AssetDatabase.CreateAsset(
                controller,
                RootAssetFolder + "/SyntheticOchikageFX.controller"
            );
            return controller;
        }

        private static Transform CreateOchikage(Transform avatar)
        {
            GameObject root = new GameObject("Ochikage");
            root.transform.SetParent(avatar, false);
            GameObject position = new GameObject("PositionConstraint");
            position.transform.SetParent(root.transform, false);
            position.AddComponent<PositionConstraint>();
            GameObject rotate = new GameObject("RotatePivot");
            rotate.transform.SetParent(position.transform, false);
            rotate.AddComponent<LookAtConstraint>();
            GameObject offset = new GameObject("Offset");
            offset.transform.SetParent(rotate.transform, false);
            GameObject cameraRoot = new GameObject("Camera");
            cameraRoot.transform.SetParent(offset.transform, false);
            GameObject localCamera = new GameObject("LocalCamera");
            localCamera.transform.SetParent(cameraRoot.transform, false);
            localCamera.AddComponent<Camera>().orthographic = true;
            GameObject worldCamera = new GameObject("WorldCamera");
            worldCamera.transform.SetParent(cameraRoot.transform, false);
            worldCamera.AddComponent<Camera>().orthographic = true;
            GameObject black = new GameObject("Black");
            black.transform.SetParent(root.transform, false);
            Material material = CreateMaterial();
            black.AddComponent<MeshRenderer>().sharedMaterial = material;

            GameObject rhand = new GameObject("RHand");
            rhand.transform.SetParent(root.transform, false);
            rotate.GetComponent<LookAtConstraint>().SetSources(
                new List<ConstraintSource>
                {
                    new ConstraintSource
                    {
                        sourceTransform = rhand.transform,
                        weight = 1f,
                    },
                }
            );
            return root.transform;
        }

        private static Material CreateMaterial()
        {
            Shader shader = Shader.Find("Hidden/PSC/OchikageBridgeTest");
            Assert(shader != null, "verification shader did not compile");
            Material material = new Material(shader);
            AssetDatabase.CreateAsset(
                material,
                RootAssetFolder + "/OchikageTest.mat"
            );
            return material;
        }

        private static void AddNativeParameters(GameObject ochikage)
        {
            ModularAvatarParameters parameters =
                ochikage.AddComponent<ModularAvatarParameters>();
            parameters.parameters = new[]
            {
                "Ochikage/Enable",
                "Ochikage/SetShadowtDir",
                "Ochikage/BluarScale",
                "Ochikage/ColorR",
                "Ochikage/ColorG",
                "Ochikage/ColorB",
                "Ochikage/ColorA",
                "Ochikage/IsLocal",
                "Ochikage/IsWorld",
                "Ochikage/Solid",
            }
                .Select(
                    name => new ParameterConfig
                    {
                        nameOrPrefix = name,
                        syncType = ParameterSyncType.Float,
                        localOnly = false,
                    }
                )
                .ToList();
        }

        private static void Assert(bool condition, string message)
        {
            if (!condition)
            {
                throw new InvalidOperationException(message);
            }
        }

        private static string DumpHierarchy(Transform root, int depth = 0)
        {
            string line = new string(' ', depth * 2) + root.name + "\n";
            foreach (Transform child in root)
            {
                line += DumpHierarchy(child, depth + 1);
            }
            return line;
        }
    }
}
#endif

#if UNITY_EDITOR
using System;
using System.IO;
using System.Linq;
using nadena.dev.modular_avatar.core;
using PSC.IntegralCaptureBridge;
using UnityEditor;
using UnityEngine;
using VRC.SDK3.Avatars.Components;

namespace PSC.IntegralCaptureBridge.Tests
{
    public static class IntegralBridgeVerification
    {
        private const string RootAssetFolder =
            "Assets/ZZZ_IntegralBridgeVerification";
        private const string PrefabSearch =
            "PSC Integral Capture Bridge t:Prefab";
        private const float Tolerance = 0.002f;

        public static void Run()
        {
            Material material = null;
            RenderTexture targetTexture = null;
            try
            {
                AssetDatabase.DeleteAsset(RootAssetFolder);
                Directory.CreateDirectory(RootAssetFolder);
                AssetDatabase.Refresh(
                    ImportAssetOptions.ForceSynchronousImport
                );
                material = CreateMaterial();
                targetTexture = CreateRenderTexture();

                VerifyInstalledBridge(material, targetTexture);
                VerifyDisabledBridge(material, targetTexture);
                VerifyNoPrefab(material, targetTexture);
                Debug.Log("PSC_INTEGRAL_BRIDGE_VERIFICATION_OK");
            }
            catch (Exception exception)
            {
                Debug.LogException(exception);
                throw;
            }
            finally
            {
                AssetDatabase.DeleteAsset(RootAssetFolder);
            }
        }

        private static void VerifyInstalledBridge(
            Material material,
            RenderTexture targetTexture
        )
        {
            GameObject avatar = CreateAvatar(
                "SyntheticIntegralAvatar",
                material,
                targetTexture,
                out Transform head,
                out Transform display,
                out Renderer renderer
            );
            try
            {
                Quaternion originalRotation = display.localRotation;
                Shader originalShader = renderer.sharedMaterial.shader;
                Texture originalTexture =
                    renderer.sharedMaterial.GetTexture("_MainTex");
                GameObject bridge = InstantiateBridge(avatar);
                ModularAvatarBoneProxy proxy =
                    bridge.GetComponent<ModularAvatarBoneProxy>();
                Assert(proxy != null, "bridge prefab has no MA Bone Proxy");
                proxy.target = head;
                proxy.attachmentMode =
                    BoneProxyAttachmentMode.AsChildAtRoot;
                proxy.matchScale = false;

                nadena.dev.ndmf.AvatarProcessor.ProcessAvatar(avatar);

                Assert(
                    avatar.GetComponentInChildren<PscIntegralCaptureBridge>(
                        true
                    ) == null,
                    "bridge marker was not removed"
                );
                Assert(
                    avatar.GetComponentInChildren<ModularAvatarBoneProxy>(
                        true
                    ) == null,
                    "MA Bone Proxy was not removed"
                );
                Assert(
                    display.gameObject.layer == 5,
                    "display was not moved to the VRChat UI layer"
                );
                Assert(renderer.enabled, "display renderer was disabled");
                AssertVectorNear(
                    display.localPosition,
                    new Vector3(0.772f, 0.448f, 1.175f),
                    "display local position"
                );
                AssertVectorNear(
                    display.localScale,
                    new Vector3(0.724f, 0.407f, 0.407f),
                    "display local scale"
                );
                Assert(
                    Quaternion.Angle(display.localRotation, originalRotation)
                    < 0.01f,
                    "display rotation changed"
                );
                Assert(
                    renderer.sharedMaterial != null,
                    "display material was removed"
                );
                Assert(
                    ReferenceEquals(
                        renderer.sharedMaterial.shader,
                        originalShader
                    ),
                    "display material shader changed"
                );
                Assert(
                    ReferenceEquals(
                        renderer.sharedMaterial.GetTexture("_MainTex"),
                        originalTexture
                    ),
                    "display RenderTexture reference changed"
                );
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(avatar);
            }
        }

        private static void VerifyDisabledBridge(
            Material material,
            RenderTexture targetTexture
        )
        {
            GameObject avatar = CreateAvatar(
                "DisabledIntegralAvatar",
                material,
                targetTexture,
                out Transform head,
                out Transform display,
                out Renderer renderer
            );
            try
            {
                Vector3 originalPosition = display.localPosition;
                Vector3 originalScale = display.localScale;
                renderer.enabled = false;

                GameObject bridge = InstantiateBridge(avatar);
                bridge.GetComponent<PscIntegralCaptureBridge>()
                    .installBridge = false;
                ModularAvatarBoneProxy proxy =
                    bridge.GetComponent<ModularAvatarBoneProxy>();
                proxy.target = head;
                proxy.attachmentMode =
                    BoneProxyAttachmentMode.AsChildAtRoot;

                nadena.dev.ndmf.AvatarProcessor.ProcessAvatar(avatar);

                AssertVectorNear(
                    display.localPosition,
                    originalPosition,
                    "disabled bridge changed display position"
                );
                AssertVectorNear(
                    display.localScale,
                    originalScale,
                    "disabled bridge changed display scale"
                );
                Assert(
                    !renderer.enabled,
                    "disabled bridge changed renderer state"
                );
                Assert(
                    avatar.GetComponentInChildren<PscIntegralCaptureBridge>(
                        true
                    ) == null,
                    "disabled bridge marker was not removed"
                );
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(avatar);
            }
        }

        private static void VerifyNoPrefab(
            Material material,
            RenderTexture targetTexture
        )
        {
            GameObject avatar = CreateAvatar(
                "NoIntegralBridgeAvatar",
                material,
                targetTexture,
                out _,
                out Transform display,
                out Renderer renderer
            );
            try
            {
                Vector3 originalPosition = display.localPosition;
                Vector3 originalScale = display.localScale;
                renderer.enabled = false;

                nadena.dev.ndmf.AvatarProcessor.ProcessAvatar(avatar);

                AssertVectorNear(
                    display.localPosition,
                    originalPosition,
                    "missing prefab changed display position"
                );
                AssertVectorNear(
                    display.localScale,
                    originalScale,
                    "missing prefab changed display scale"
                );
                Assert(
                    !renderer.enabled,
                    "missing prefab changed renderer state"
                );
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(avatar);
            }
        }

        private static GameObject CreateAvatar(
            string name,
            Material material,
            RenderTexture targetTexture,
            out Transform head,
            out Transform display,
            out Renderer renderer
        )
        {
            GameObject avatar = new GameObject(name);
            avatar.AddComponent<VRCAvatarDescriptor>();
            avatar.AddComponent<Animator>();

            GameObject headObject = new GameObject("Head");
            head = headObject.transform;
            head.SetParent(avatar.transform, false);

            Transform prismStudio = CreatePath(
                avatar.transform,
                "PrismStudio"
            );
            Transform cameraSpecific = CreatePath(
                prismStudio,
                "CameraSpecific"
            );
            Transform integral = CreatePath(cameraSpecific, "Integral");
            Transform displayHead = CreatePath(integral, "DisplayHead");
            displayHead.localScale = Vector3.one * 0.3f;
            Transform viewPosition = CreatePath(
                displayHead,
                "ViewPosition"
            );

            GameObject displayObject = new GameObject("Display");
            display = displayObject.transform;
            display.SetParent(viewPosition, false);
            display.localPosition = new Vector3(9f, 8f, 7f);
            display.localRotation = Quaternion.Euler(0f, 180f, 0f);
            display.localScale = new Vector3(4f, 3f, 2f);
            displayObject.AddComponent<MeshFilter>().sharedMesh =
                CreateQuadMesh();
            renderer = displayObject.AddComponent<MeshRenderer>();
            renderer.sharedMaterial = material;
            renderer.sharedMaterial.SetTexture("_MainTex", targetTexture);
            renderer.enabled = true;
            return avatar;
        }

        private static Transform CreatePath(Transform parent, string name)
        {
            GameObject child = new GameObject(name);
            child.transform.SetParent(parent, false);
            return child.transform;
        }

        private static GameObject InstantiateBridge(GameObject avatar)
        {
            string guid = AssetDatabase.FindAssets(PrefabSearch)
                .Select(AssetDatabase.GUIDToAssetPath)
                .FirstOrDefault(path =>
                    Path.GetFileNameWithoutExtension(path)
                    == "PSC Integral Capture Bridge"
                );
            Assert(
                !string.IsNullOrEmpty(guid),
                "PSC Integral Capture Bridge prefab was not imported"
            );
            GameObject prefab = AssetDatabase.LoadAssetAtPath<GameObject>(guid);
            Assert(prefab != null, "bridge prefab could not be loaded");
            GameObject instance = UnityEngine.Object.Instantiate(
                prefab,
                avatar.transform,
                false
            );
            instance.name = prefab.name;
            return instance;
        }

        private static Material CreateMaterial()
        {
            Shader shader = Shader.Find("Unlit/Texture");
            Assert(shader != null, "Integral verification shader was not found");
            Material material = new Material(shader);
            AssetDatabase.CreateAsset(
                material,
                RootAssetFolder + "/IntegralBridgeTest.mat"
            );
            return material;
        }

        private static RenderTexture CreateRenderTexture()
        {
            RenderTexture texture = new RenderTexture(256, 256, 0);
            AssetDatabase.CreateAsset(
                texture,
                RootAssetFolder + "/IntegralBridgeTest.renderTexture"
            );
            return texture;
        }

        private static Mesh CreateQuadMesh()
        {
            Mesh mesh = new Mesh
            {
                vertices = new[]
                {
                    new Vector3(-0.5f, -0.5f, 0f),
                    new Vector3(0.5f, -0.5f, 0f),
                    new Vector3(0.5f, 0.5f, 0f),
                    new Vector3(-0.5f, 0.5f, 0f),
                },
                triangles = new[] { 0, 1, 2, 0, 2, 3 },
            };
            mesh.RecalculateNormals();
            return mesh;
        }

        private static void AssertVectorNear(
            Vector3 actual,
            Vector3 expected,
            string label
        )
        {
            if (Vector3.Distance(actual, expected) > Tolerance)
            {
                throw new InvalidOperationException(
                    $"{label}: expected {expected}, got {actual}"
                );
            }
        }

        private static void Assert(bool condition, string message)
        {
            if (!condition)
            {
                throw new InvalidOperationException(message);
            }
        }
    }
}
#endif

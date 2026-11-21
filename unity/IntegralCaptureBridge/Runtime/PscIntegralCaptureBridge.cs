using UnityEngine;

namespace PSC.IntegralCaptureBridge
{
    [AddComponentMenu("PSC/Integral Capture Bridge")]
    [DisallowMultipleComponent]
    public sealed class PscIntegralCaptureBridge : MonoBehaviour
    {
        [Tooltip(
            "When enabled, NDMF applies the Display Anchor to PrismStudio's " +
            "Integral Preview display and removes this prefab from the build."
        )]
        public bool installBridge = true;
    }
}

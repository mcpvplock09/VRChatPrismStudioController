using UnityEngine;

namespace PSC.OchikageOscBridge
{
    [AddComponentMenu("PSC/Ochikage OSC Bridge")]
    [DisallowMultipleComponent]
    public sealed class PscOchikageOscBridge : MonoBehaviour
    {
        [Tooltip(
            "When enabled, NDMF installs six local-only Ochikage OSC parameters. " +
            "Disable or remove this object to leave Ochikage unchanged."
        )]
        public bool installBridge = true;
    }
}

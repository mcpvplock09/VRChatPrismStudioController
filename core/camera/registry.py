from __future__ import annotations

import importlib
import threading
from dataclasses import dataclass
from typing import Dict, Iterable, Iterator, Mapping, Tuple

from core.camera.adapters.base import CameraAdapter
from core.camera.types import ClientCameraType


@dataclass(frozen=True)
class AdapterSpec:
    module_name: str
    class_name: str


ADAPTER_SPECS: Mapping[ClientCameraType, AdapterSpec] = {
    ClientCameraType.VRCLENS: AdapterSpec(
        "core.camera.adapters.vrclens",
        "VRCLensAdapter",
    ),
    ClientCameraType.VIRTUALLENS2: AdapterSpec(
        "core.camera.adapters.virtual_lens2",
        "VirtualLens2Adapter",
    ),
    ClientCameraType.INTEGRAL: AdapterSpec(
        "core.camera.adapters.integral",
        "IntegralAdapter",
    ),
    ClientCameraType.FLEXFISHEYE: AdapterSpec(
        "core.camera.adapters.flex_fisheye",
        "FlexFishEyeAdapter",
    ),
    ClientCameraType.VRCHAT_NATIVE: AdapterSpec(
        "core.camera.adapters.vrchat_native",
        "VRChatNativeAdapter",
    ),
}


class LazyAdapterMapping(Mapping[ClientCameraType, CameraAdapter]):
    def __init__(self, specs: Mapping[ClientCameraType, AdapterSpec]) -> None:
        self._specs = dict(specs)
        self._cache: Dict[ClientCameraType, CameraAdapter] = {}
        self._lock = threading.RLock()

    def __getitem__(self, camera_type: ClientCameraType) -> CameraAdapter:
        with self._lock:
            adapter = self._cache.get(camera_type)
            if adapter is not None:
                return adapter
            spec = self._specs[camera_type]
            module = importlib.import_module(spec.module_name)
            adapter_class = getattr(module, spec.class_name)
            adapter = adapter_class()
            if not isinstance(adapter, CameraAdapter):
                raise TypeError(
                    f"{spec.module_name}.{spec.class_name} is not a CameraAdapter"
                )
            self._cache[camera_type] = adapter
            return adapter

    def __iter__(self) -> Iterator[ClientCameraType]:
        return iter(self._specs)

    def __len__(self) -> int:
        return len(self._specs)

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()

    def loaded_types(self) -> Tuple[ClientCameraType, ...]:
        with self._lock:
            return tuple(self._cache)


CAMERA_ADAPTERS = LazyAdapterMapping(ADAPTER_SPECS)


def get_camera_adapter(camera_type: ClientCameraType) -> CameraAdapter:
    return CAMERA_ADAPTERS[camera_type]


def camera_types() -> Iterable[ClientCameraType]:
    return CAMERA_ADAPTERS.keys()


def clear_adapter_cache() -> None:
    CAMERA_ADAPTERS.clear()

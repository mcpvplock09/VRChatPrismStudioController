from __future__ import annotations

from enum import Enum


class ServiceState(str, Enum):
    PENDING = "pending"
    LOADING = "loading"
    READY = "ready"
    ERROR = "error"
    RETRY = "retry"
    DISABLED = "disabled"

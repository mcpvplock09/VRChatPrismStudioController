from __future__ import annotations

"""Central timing, rate, and size constants shared across the application."""

# Main UI loop cadence.
UI_TICK_MS = 16

# Preview display: minimum interval between PhotoImage swaps.
FRAME_DISPLAY_MIN_INTERVAL_MS = 30

# Preview worker: only re-render when a frame/size/overlay actually changed.
PREVIEW_RENDER_FPS_CAP = 30.0
RESIZE_DEBOUNCE_MS = 70
RESIZE_RENDER_MAX_EDGE = 960

# OSC transport: rate limits for batched transmission.
POSE_SEND_MAX_HZ = 60.0
PROPERTY_SEND_MAX_HZ = 30.0

# UI label refresh and adapter sync cadence.
ADAPTER_UI_SYNC_INTERVAL_SEC = 0.1
RUNTIME_LABEL_REFRESH_MIN_INTERVAL_SEC = 0.05

# Persistence debounce.
SAVE_DEBOUNCE_MS = 300

# DecoVision favorites import guards.
FAVORITES_IMPORT_MAX_ITEMS = 500
FAVORITES_IMPORT_MAX_BYTES = 4 * 1024 * 1024

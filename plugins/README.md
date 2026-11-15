# Built-in plugins

The plugin workspace discovers every immediate package under `plugins/` at
runtime. Add or remove a plugin without changing `ui/main_window.py`.

Each package must export a `PLUGIN` object created from
`core.plugins.api.PluginManifest`:

```python
PLUGIN = PluginManifest(
    plugin_id="example",
    label_key="plugins.example.title",
    version="1.0.0",
    order=10,
    factory=create_plugin,
)
```

The factory receives a `PluginHost`. Its runtime implements the
`PluginRuntime` lifecycle:

- `build_view()` creates the plugin-owned Tk page.
- `on_osc()` consumes matching messages on the shared VRChat listener thread.
- `on_ui_event()` applies queued updates on the Tk main thread.
- `restore_state()` re-sends saved state after OSC starts or an Avatar changes.
- `refresh_texts()`, `apply_theme()`, and `shutdown()` keep the plugin integrated.

Plugin-owned files belong under `AppPaths.plugin_data_dir / plugin_id`.
The feature intentionally discovers built-in Python packages only; it does not
load arbitrary external code.

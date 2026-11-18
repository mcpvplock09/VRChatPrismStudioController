# Built-in plugins

The normative authoring rules live in [PLUGIN_SPEC.md](PLUGIN_SPEC.md).
This README is the quick-start version.

The plugin workspace discovers every immediate package under `plugins/` at
runtime. Add or remove a plugin without changing `ui/main_window.py`.

The main window only knows the generic `PluginWorkspace`; it never imports a
specific plugin package or plugin id.

## Package layout

Each package exports a `PLUGIN` object created from
`core.plugins.api.PluginManifest` and ships its own locale files:

```
plugins/
├── README.md
└── example/
    ├── __init__.py          # exports PLUGIN
    ├── manifest.py          # parameter specs + self_test()
    ├── plugin.py            # PluginRuntime implementation
    ├── store.py             # versioned JSON stores
    ├── view.py              # Tk view
    └── locales/
        ├── en.json          # required
        ├── ja.json
        ├── zh-TW.json
        └── zh-CN.json
```

```python
PLUGIN = PluginManifest(
    plugin_id="example",
    label_key="title",
    version="1.0.0",
    order=10,
    factory=create_plugin,
    self_test=manifest_self_test,
)
```

Registration rules: `plugin_id` must start with a lowercase ASCII letter and
contain only lowercase letters, digits, and underscores. It must be unique;
`order` is an int used for both the tab row and load order. One broken plugin
is recorded as an error and skipped without affecting the others.

The factory receives a `PluginHost`. Its runtime implements the
`PluginRuntime` lifecycle:

- `build_view()` creates the plugin-owned Tk page.
- `on_osc()` consumes matching messages on the shared VRChat listener thread.
- `on_ui_event()` applies queued updates on the Tk main thread.
- `restore_state()` re-sends saved state after OSC starts or an Avatar changes.
- `refresh_texts()`, `apply_theme()`, and `shutdown()` keep the plugin integrated.

The runtime is created at startup (loading only state), while the view is
built lazily on first selection. `build_view()` must return the same widget
when called again, and `shutdown()` must be idempotent and cancel every timer.

## Threading and OSC rules

- `on_osc()` runs on the OSC receiver thread: update guarded state only and
  return whether the message was handled. Never touch Tk widgets there.
- UI updates flow through `on_ui_event()` or `PluginHost.schedule_ui()`, which
  may only be called from the Tk main thread.
- Protect shared state with `threading.RLock()`.
- Outgoing values are limited to `bool`, `int`, `float` and addresses must
  start with `/avatar/parameters/`. Incoming values are validated with
  `core.plugins.validation.validate_osc_value`; invalid or out-of-range values
  are rejected, never clamped.
- Mutually exclusive parameters are updated atomically under one lock.

## Localization

Locale files use UTF-8 nested JSON with keys relative to the plugin namespace.
The shared translation service composes the full key
`plugins.<plugin_id>.<key>`, so `title` in `example/locales/en.json` becomes
`plugins.example.title`.

```json
{
  "title": "Example",
  "controls": "Controls",
  "favorites": {
    "name": "Name",
    "hint": "Hint with {name}"
  }
}
```

- Plugins only use translation keys through `host.translate(key, **values)`;
  never read JSON files or manage languages themselves.
- `en.json` is required. Other supported languages may be omitted and fall
  back to English; built-in plugins ship all four languages for releases.
- Every language file that exists must have the same keys and placeholders as
  `en.json`. Keys must be relative and must not start with `plugins.`.
- A missing or corrupt locale file never prevents startup: the plugin still
  loads and shows the full key, while the error is logged and reported.
- Adding a language: create `locales/<lang>.json` with the same structure,
  then run the unit tests and `python start.py --headless-self-test`.

## Data files

Never write into the package directory. Use
`data_dir = host.plugin_data_dir(manifest.plugin_id)` for `state.json`,
`favorites.json`, `presets.json`, `profiles.json` and similar runtime data.
Use versioned schemas, atomic JSON replacement, backups for corrupt files,
and validate imported payloads (size, duplicate ids, types, key sets).

Plugin-owned files belong under `AppPaths.plugin_data_dir / plugin_id`.
The feature intentionally discovers built-in Python packages only; it does not
load arbitrary external code.

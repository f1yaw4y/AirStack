# Plugin System

AirStack supports drop-in plugins that can register new OLED modes without modifying core files.

## Where Plugins Live

Default search path:

- `/etc/airstack/plugins`

Each plugin can be either:

- a folder containing `plugin.py` (recommended), or
- a single `.py` file in the plugins directory

## Plugin Contract

Every plugin must expose:

- `register(api)` function

Inside `register(api)`, call:

- `api.register_mode(mode_id, factory, label="...", include_in_home=True)`

`factory` may be either:

- a `Mode` subclass, or
- a callable returning a `Mode` instance

## Example

Use `plugins/example_hello/plugin.py` as a template.

Quick install of a plugin directory:

```bash
sudo mkdir -p /etc/airstack/plugins
sudo cp -r plugins/example_hello /etc/airstack/plugins/
sudo systemctl restart airstack.service
```

## Configuration

`/etc/airstack/config.yaml` supports:

```yaml
plugins:
  enabled: true
  search_paths:
    - /etc/airstack/plugins
  disabled: []
  enabled_plugins: []
  config: {}
```

Notes:

- `enabled=false` disables all plugin loading.
- `disabled` blocks specific plugin ids.
- `enabled_plugins` acts as an allow-list when not empty.
- `config.<plugin_id>` is available to plugin code via `api.plugin_config`.

## Failure Behavior

- Plugin import/register errors are isolated.
- AirStack logs plugin status and continues booting.
- Built-in modes remain unaffected by plugin failures.

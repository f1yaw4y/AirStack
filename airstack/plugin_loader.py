from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from airstack.framework.manager import ModeManager
from airstack.framework.mode import Mode


@dataclass
class PluginStatus:
    plugin_id: str
    source: str
    loaded: bool
    message: str = ""


class PluginApi:
    def __init__(self, plugin_id: str, plugin_config: dict[str, Any], ctx: "AppContext", manager: ModeManager) -> None:
        self.plugin_id = plugin_id
        self.plugin_config = plugin_config
        self.ctx = ctx
        self._manager = manager
        self._home_items: list[tuple[str, str]] = []

    @property
    def home_items(self) -> list[tuple[str, str]]:
        return list(self._home_items)

    def register_mode(
        self,
        mode_id: str,
        factory: Callable[..., Mode] | type[Mode],
        *,
        label: str | None = None,
        include_in_home: bool = True,
    ) -> None:
        mode_id = str(mode_id).strip()
        if not mode_id:
            raise ValueError("mode_id cannot be empty")
        if mode_id in self._manager.mode_ids:
            raise ValueError(f"mode already registered: {mode_id}")

        if isinstance(factory, type) and issubclass(factory, Mode):
            self._manager.register(mode_id, lambda: factory(self.ctx))
        else:
            def _factory_wrapper() -> Mode:
                try:
                    instance = factory(self.ctx)  # type: ignore[misc]
                except TypeError:
                    instance = factory()  # type: ignore[misc]
                if not isinstance(instance, Mode):
                    raise TypeError(f"plugin mode {mode_id} did not return a Mode instance")
                return instance

            self._manager.register(mode_id, _factory_wrapper)

        if include_in_home:
            self._home_items.append((mode_id, label or mode_id))


def load_plugins(ctx: "AppContext", manager: ModeManager, root_dir: Path) -> tuple[list[tuple[str, str]], list[PluginStatus]]:
    cfg = ctx.config.get("plugins", {})
    if not bool(cfg.get("enabled", True)):
        return [], []

    search_paths = cfg.get("search_paths", ["/etc/airstack/plugins", str(root_dir / "plugins")])
    disabled = {str(v).strip() for v in cfg.get("disabled", []) if str(v).strip()}
    enabled_list = cfg.get("enabled_plugins")
    enabled_only: set[str] | None = None
    if isinstance(enabled_list, list) and enabled_list:
        enabled_only = {str(v).strip() for v in enabled_list if str(v).strip()}

    plugin_cfg_map = cfg.get("config", {}) if isinstance(cfg.get("config", {}), dict) else {}

    candidates = _discover_candidates(search_paths)
    statuses: list[PluginStatus] = []
    home_items: list[tuple[str, str]] = []

    for plugin_id, source_path in candidates:
        if plugin_id in disabled:
            statuses.append(PluginStatus(plugin_id=plugin_id, source=str(source_path), loaded=False, message="disabled"))
            continue
        if enabled_only is not None and plugin_id not in enabled_only:
            statuses.append(PluginStatus(plugin_id=plugin_id, source=str(source_path), loaded=False, message="not in enabled_plugins"))
            continue
        status = _load_one_plugin(
            plugin_id=plugin_id,
            source_path=source_path,
            ctx=ctx,
            manager=manager,
            plugin_config=plugin_cfg_map.get(plugin_id, {}),
        )
        statuses.append(status)
        if status.loaded:
            plugin_home = ctx.runtime.pop(f"plugin_home_items:{plugin_id}", [])
            if isinstance(plugin_home, list):
                for item in plugin_home:
                    if isinstance(item, tuple) and len(item) == 2:
                        home_items.append((str(item[0]), str(item[1])))
    return home_items, statuses


def _discover_candidates(search_paths: list[Any]) -> list[tuple[str, Path]]:
    discovered: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for raw in search_paths:
        base = Path(str(raw)).expanduser()
        if not base.exists() or not base.is_dir():
            continue
        for entry in sorted(base.iterdir()):
            candidate_file: Path | None = None
            plugin_id = ""
            if entry.is_dir():
                plugin_file = entry / "plugin.py"
                if plugin_file.exists():
                    candidate_file = plugin_file
                    plugin_id = entry.name
            elif entry.is_file() and entry.suffix == ".py":
                candidate_file = entry
                plugin_id = entry.stem
            if candidate_file is None:
                continue
            plugin_id = _normalize_plugin_id(plugin_id)
            if not plugin_id or plugin_id in seen:
                continue
            seen.add(plugin_id)
            discovered.append((plugin_id, candidate_file))
    return discovered


def _normalize_plugin_id(value: str) -> str:
    allowed = "abcdefghijklmnopqrstuvwxyz0123456789_-"
    out = "".join(ch for ch in value.lower() if ch in allowed)
    return out.strip("_-")


def _load_one_plugin(
    plugin_id: str,
    source_path: Path,
    ctx: "AppContext",
    manager: ModeManager,
    plugin_config: dict[str, Any],
) -> PluginStatus:
    module_name = f"airstack_plugin_{plugin_id}"
    try:
        spec = importlib.util.spec_from_file_location(module_name, str(source_path))
        if spec is None or spec.loader is None:
            return PluginStatus(plugin_id=plugin_id, source=str(source_path), loaded=False, message="unable to create spec")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception as exc:
        return PluginStatus(plugin_id=plugin_id, source=str(source_path), loaded=False, message=f"import failed: {exc}")

    register = getattr(module, "register", None)
    if not callable(register):
        return PluginStatus(plugin_id=plugin_id, source=str(source_path), loaded=False, message="missing register(api) function")

    api = PluginApi(plugin_id=plugin_id, plugin_config=plugin_config if isinstance(plugin_config, dict) else {}, ctx=ctx, manager=manager)
    try:
        register(api)
    except Exception as exc:
        return PluginStatus(plugin_id=plugin_id, source=str(source_path), loaded=False, message=f"register failed: {exc}")

    ctx.runtime[f"plugin_home_items:{plugin_id}"] = api.home_items
    return PluginStatus(plugin_id=plugin_id, source=str(source_path), loaded=True, message="")


from airstack.app_context import AppContext  # noqa: E402

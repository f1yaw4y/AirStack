from __future__ import annotations

from abc import ABC, abstractmethod

from airstack.events import ButtonEvent


class Mode(ABC):
    mode_id: str = "base"
    title: str = "Base Mode"
    uses_external_display: bool = False

    def __init__(self, ctx: "AppContext") -> None:
        self.ctx = ctx

    def on_enter(self) -> None:
        pass

    def on_exit(self) -> None:
        pass

    def on_event(self, event: ButtonEvent) -> None:
        pass

    def show_hints(self) -> bool:
        ui_cfg = self.ctx.config.get("ui", {}) if self.ctx and hasattr(self.ctx, "config") else {}
        return bool(ui_cfg.get("show_hints", False))

    @abstractmethod
    def tick(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def render(self) -> list[str]:
        raise NotImplementedError


from airstack.app_context import AppContext  # noqa: E402


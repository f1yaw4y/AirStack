from __future__ import annotations

from typing import Callable

from airstack.events import ButtonAction, ButtonEvent
from airstack.framework.mode import Mode


class ModeManager:
    def __init__(self) -> None:
        self._factories: dict[str, Callable[[], Mode]] = {}
        self.current: Mode | None = None

    def register(self, mode_id: str, factory: Callable[[], Mode]) -> None:
        self._factories[mode_id] = factory

    @property
    def mode_ids(self) -> list[str]:
        return list(self._factories.keys())

    @property
    def current_mode_id(self) -> str | None:
        return None if self.current is None else self.current.mode_id

    def switch(self, mode_id: str) -> None:
        if mode_id not in self._factories:
            raise ValueError(f"Unknown mode: {mode_id}")
        if self.current is not None:
            self.current.on_exit()
        self.current = self._factories[mode_id]()
        self.current.on_enter()

    def dispatch(self, event: ButtonEvent) -> str | None:
        if event.action == ButtonAction.HOME:
            return "home"
        if self.current:
            self.current.on_event(event)
        return None

    def tick(self) -> None:
        if self.current:
            self.current.tick()

    def render(self) -> list[str]:
        if not self.current:
            return ["No active mode"]
        return self.current.render()

    @property
    def uses_external_display(self) -> bool:
        return bool(self.current and getattr(self.current, "uses_external_display", False))


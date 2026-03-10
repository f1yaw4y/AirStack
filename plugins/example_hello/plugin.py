from __future__ import annotations

from airstack.events import ButtonAction, ButtonEvent
from airstack.framework.mode import Mode


class HelloPluginMode(Mode):
    mode_id = "hello-plugin"
    title = "Hello Plugin"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.message = "SELECT to beep"

    def on_event(self, event: ButtonEvent) -> None:
        if event.action in {ButtonAction.BACK, ButtonAction.LEFT}:
            self.ctx.runtime["switch_to"] = "home"
            return
        if event.action in {ButtonAction.SELECT, ButtonAction.RIGHT}:
            self.ctx.buzzer.beep(duration_s=0.04)
            self.message = "Beep!"

    def tick(self) -> None:
        pass

    def render(self) -> list[str]:
        return [
            "PLUGIN: HELLO",
            "Drop-in mode example",
            self.message[:24],
            "SELECT: beep",
            "BACK/HOME: menu",
            "AirStack plugin API",
        ]


def register(api) -> None:
    api.register_mode(
        mode_id="hello-plugin",
        factory=HelloPluginMode,
        label="Hello Plugin",
        include_in_home=True,
    )

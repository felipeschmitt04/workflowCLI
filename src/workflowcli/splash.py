"""Startup and preview widgets for the terminal animations."""
from __future__ import annotations

import os
from time import monotonic

from textual import events
from textual.app import App, ComposeResult
from textual.message import Message
from textual.widgets import Static

from .animations import LOGO_LINES, SplashRenderer, create_renderer
from .ui import configure_theme


class LogoSplash(Static):
    DEFAULT_CSS = "LogoSplash { width: 100%; height: 1fr; }"

    class Finished(Message):
        pass

    def __init__(self, *, animation: str = "snakes", respect_environment: bool = True, **kwargs) -> None:
        super().__init__("", **kwargs)
        self.renderer = create_renderer(animation)
        self.respect_environment = respect_environment
        self.started_at = 0.0
        self.finished = False
        self.timer = None

    def on_mount(self) -> None:
        self.started_at = monotonic()
        if self.respect_environment and os.getenv("WORKFLOWCLI_NO_ANIMATION") == "1":
            self.finish()
        else:
            self.timer = self.set_interval(1 / 30, self.render_frame)
            self.render_frame()

    def render_frame(self) -> None:
        if self.finished:
            return
        progress = (monotonic() - self.started_at) / self.renderer.duration
        self.update(self.renderer.render(self.size.width, self.size.height, progress))
        if progress >= 1:
            self.finish()

    def finish(self) -> None:
        if self.finished:
            return
        self.finished = True
        if self.timer is not None:
            self.timer.stop()
        self.post_message(self.Finished())

    def on_resize(self, event: events.Resize) -> None:
        if self.is_mounted and not self.finished:
            self.render_frame()


class SplashApp(App[None]):
    TITLE = "workflow / CLI"
    ENABLE_COMMAND_PALETTE = False
    CSS = "Screen { background: #111315; } #splash-hint { height: 3; text-align: center; color: #8c9690; }"

    def __init__(self, *, animation: str = "snakes") -> None:
        super().__init__()
        configure_theme(self)
        self.animation = animation

    def compose(self) -> ComposeResult:
        yield LogoSplash(animation=self.animation)
        yield Static("Qualquer tecla para continuar", id="splash-hint")

    def on_key(self, event: events.Key) -> None:
        event.stop()
        event.prevent_default()
        self.query_one(LogoSplash).finish()
        self.exit()

    def on_logo_splash_finished(self) -> None:
        self.exit()

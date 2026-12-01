"""Appearance settings shared by the project tab and the standalone command."""
from __future__ import annotations

from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Label, Select, Static, Switch, TabbedContent, TabPane

from .animations import ANIMATIONS, ANIMATION_OPTIONS
from .preferences import AppearanceSettings, load_appearance, save_appearance
from .splash import LogoSplash
from .ui import BASE_CSS, configure_theme
from .themes import THEME_OPTIONS
from .admin_ui import AdminPanel
from .services.admin_service import AdminService
from .context import ProjectContext


class AnimationPreview(ModalScreen[None]):
    CSS = """
    AnimationPreview { background: $background; }
    #preview-name { height: 3; content-align: center middle; color: $primary; }
    #preview-hint { height: 3; text-align: center; color: $text-muted; }
    """

    def __init__(self, animation: str) -> None:
        super().__init__()
        self.animation = animation
        self.closed = False

    def compose(self) -> ComposeResult:
        yield Static(f"PRÉVIA  /  {ANIMATIONS[self.animation].label}", id="preview-name", markup=False)
        yield LogoSplash(animation=self.animation, respect_environment=False)
        yield Static("Qualquer tecla para voltar às configurações", id="preview-hint")

    def close_preview(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.query_one(LogoSplash).finish()
        self.dismiss()

    def on_key(self, event: events.Key) -> None:
        event.stop()
        event.prevent_default()
        self.close_preview()

    def on_logo_splash_finished(self, event: LogoSplash.Finished) -> None:
        event.stop()
        self.close_preview()


class AppearancePanel(Vertical):
    DEFAULT_CSS = """
    AppearancePanel { height: 1fr; padding: 1 3; align-horizontal: center; }
    #appearance-content { width: 86; max-width: 100%; height: 1fr; }
    #settings-title { height: 2; text-style: bold; }
    #settings-subtitle { height: auto; color: $text-muted; margin-bottom: 1; }
    #appearance-card { height: auto; margin-bottom: 1; border: round $panel; padding: 1 2; background: $surface; }
    #appearance-heading { height: 2; text-style: bold; }
    #theme-preview { height: 2; margin-top: 1; margin-bottom: 1; }
    #animation-toggle-row { height: auto; min-height: 3; margin-bottom: 1; align-vertical: middle; }
    #animation-toggle-copy { width: 1fr; height: auto; }
    #animation-toggle-title { height: 1; }
    #animation-toggle-hint { height: auto; color: $text-muted; }
    #animation-enabled { width: auto; margin-left: 2; }
    #effect-description { height: auto; min-height: 1; margin-top: 1; color: $foreground; }
    #appearance-note { height: auto; color: $text-muted; margin-top: 1; }
    #appearance-message { width: 86; max-width: 100%; height: auto; min-height: 1; margin-top: 1; color: $text-muted; }
    #appearance-message.error { color: $error; }
    #appearance-message.success { color: $primary; }
    #appearance-actions { width: 86; max-width: 100%; height: auto; min-height: 3; align-horizontal: right; margin-top: 1; }
    #appearance-actions Button { margin-left: 2; min-width: 12; }
    #appearance-actions Button:first-child { margin-left: 0; }
    AppearancePanel.compact { padding: 1; }
    AppearancePanel.compact #appearance-card { padding: 1; }
    AppearancePanel.tight #appearance-actions { layout: vertical; }
    AppearancePanel.tight #appearance-actions Button { width: 100%; margin-left: 0; margin-top: 1; }
    """
    BINDINGS = [
        Binding("ctrl+s", "save", "Salvar aparência"),
        Binding("ctrl+p", "preview", "Ver prévia"),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.saved = AppearanceSettings()
        self.ready = False
        self.load_error = ""

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="appearance-content"):
            yield Static("Aparência", id="settings-title")
            yield Static("Deixe o workflowCLI do seu jeito.", id="settings-subtitle")
            with Vertical(id="appearance-card"):
                yield Static("APARÊNCIA", classes="eyebrow")
                yield Static("Cores e animação", id="appearance-heading")
                yield Label("Tema")
                yield Select(THEME_OPTIONS, value="workflow", allow_blank=False, id="appearance-theme")
                yield Static("", id="theme-preview")
                with Horizontal(id="animation-toggle-row"):
                    with Vertical(id="animation-toggle-copy"):
                        yield Static("Animação ao iniciar", id="animation-toggle-title")
                        yield Static("Exibir a animação ao abrir o workflowCLI.", id="animation-toggle-hint")
                    yield Switch(True, id="animation-enabled")
                yield Label("Estilo da animação")
                yield Select(
                    [(f"{index:02d} · {effect.label}", effect.id) for index, effect in enumerate(ANIMATION_OPTIONS, 1)],
                    value="snakes", allow_blank=False, id="animation-effect",
                )
                yield Static("", id="effect-description", markup=False)
                yield Static("O tema muda na hora para experimentar. Salve para manter ou use Desfazer para voltar.", id="appearance-note")
            yield Static("Preferência do seu usuário · vale para todos os projetos e comandos.", classes="muted")
        with Horizontal(id="appearance-actions"):
            yield Button("Ver prévia", id="animation-preview")
            yield Button("Desfazer", id="appearance-reset")
            yield Button("Salvar", id="appearance-save", variant="primary")
        yield Static("", id="appearance-message", markup=False)

    def on_mount(self) -> None:
        self.set_class(self.size.width < 65, "compact")
        self.set_class(self.size.width < 50, "tight")
        self.reload_preferences()

    def on_resize(self, event: events.Resize) -> None:
        self.set_class(event.size.width < 65, "compact")
        self.set_class(event.size.width < 50, "tight")

    def current_settings(self) -> AppearanceSettings:
        return AppearanceSettings(
            animation=str(self.query_one("#animation-effect", Select).value),
            enabled=self.query_one("#animation-enabled", Switch).value,
            theme=str(self.query_one("#appearance-theme", Select).value),
        )

    def update_description(self) -> None:
        value = self.query_one("#animation-effect", Select).value
        if isinstance(value, str) and value in ANIMATIONS:
            self.query_one("#effect-description", Static).update(ANIMATIONS[value].description)

    def reload_preferences(self) -> None:
        error = ""
        try:
            self.saved = load_appearance()
        except RuntimeError as exc:
            self.saved = AppearanceSettings()
            error = str(exc)
        self.query_one("#animation-effect", Select).value = self.saved.animation
        self.query_one("#animation-enabled", Switch).value = self.saved.enabled
        self.query_one("#appearance-theme", Select).value = self.saved.theme
        self.app.theme = self.saved.theme
        self.update_theme_preview()
        self.ready = True
        self.load_error = error
        self.update_description()
        self.query_one("#appearance-save", Button).disabled = True
        self.query_one("#appearance-reset", Button).disabled = True
        self.show_message(error or "Escolha o tema e a animação de sua preferência.", "error" if error else "")

    def update_theme_preview(self) -> None:
        from rich.text import Text

        colors = self.app.current_theme
        preview = Text("Paleta  ")
        for color in (colors.primary, colors.secondary, colors.accent, colors.success, colors.warning, colors.error):
            if color:
                preview.append("██ ", style=color)
        self.query_one("#theme-preview", Static).update(preview)

    def update_dirty_state(self) -> None:
        if not self.ready:
            return
        changed = self.current_settings() != self.saved
        self.query_one("#appearance-save", Button).disabled = not changed
        self.query_one("#appearance-reset", Button).disabled = not changed
        if self.load_error and not changed:
            self.show_message(self.load_error, "error")
        else:
            self.show_message("Alterações não salvas." if changed else "Suas preferências estão em dia.")

    def on_switch_changed(self, event: Switch.Changed) -> None:
        if event.switch.id == "animation-enabled":
            event.stop()
            self.update_dirty_state()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "appearance-theme":
            event.stop()
            if not self.ready:
                return
            self.app.theme = str(event.value)
            self.update_theme_preview()
            self.update_dirty_state()
        if event.select.id == "animation-effect":
            event.stop()
            self.update_description()
            self.update_dirty_state()

    def show_message(self, message: str, kind: str = "") -> None:
        widget = self.query_one("#appearance-message", Static)
        widget.update(message)
        widget.set_class(kind == "error", "error")
        widget.set_class(kind == "success", "success")

    def action_preview(self) -> None:
        self.app.push_screen(AnimationPreview(self.current_settings().animation))

    def action_save(self) -> None:
        settings = self.current_settings()
        try:
            save_appearance(settings)
        except (OSError, RuntimeError) as exc:
            self.show_message(f"Não foi possível salvar: {exc}", "error")
            return
        self.saved = settings
        self.load_error = ""
        self.query_one("#appearance-save", Button).disabled = True
        self.query_one("#appearance-reset", Button).disabled = True
        self.show_message("Tema aplicado e preferências salvas. A animação vale na próxima abertura.", "success")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "animation-preview":
            self.action_preview()
        elif event.button.id == "appearance-save":
            self.action_save()
        elif event.button.id == "appearance-reset":
            self.reload_preferences()


class SettingsPanel(Vertical):
    """Project settings with a separate, explicitly selected database section."""

    DEFAULT_CSS = """
    SettingsPanel { height: 1fr; }
    #settings-sections { height: 1fr; }
    #settings-sections > ContentSwitcher { height: 1fr; }
    #settings-sections > Tabs { margin-bottom: 1; }
    #settings-sections TabPane { padding: 0; }
    """

    def __init__(self, service: AdminService, context: ProjectContext) -> None:
        super().__init__()
        self.service, self.context = service, context

    def compose(self) -> ComposeResult:
        with TabbedContent(initial="appearance-tab", id="settings-sections"):
            with TabPane("Aparência", id="appearance-tab"):
                yield AppearancePanel(id="appearance-panel")
            with TabPane("Banco", id="admin-tab"):
                yield AdminPanel(self.service, self.context)

    def focus_section(self) -> None:
        if self.app.query_one("#main-tabs", TabbedContent).active != "settings-tab":
            return
        if self.query_one("#settings-sections", TabbedContent).active == "admin-tab":
            setup = self.query_one("#admin-setup", Button)
            (self.query_one("#admin-refresh", Button) if setup.disabled else setup).focus()
        else:
            self.query_one("#appearance-theme", Select).focus()

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        if event.tabbed_content.id != "settings-sections":
            return
        event.stop()
        if event.pane.id != event.tabbed_content.active:
            return
        if event.pane.id == "admin-tab":
            self.query_one(AdminPanel).load_state()
        self.call_after_refresh(self.focus_section)


class SettingsApp(App[None]):
    TITLE = "Configurações · workflowCLI"
    ENABLE_COMMAND_PALETTE = False
    CSS = BASE_CSS + """
    #settings-brand { height: 3; padding: 0 3; content-align: left middle; background: $surface; color: $primary; text-style: bold; }
    """
    BINDINGS = [Binding("escape", "quit", "Voltar"), Binding("q", "quit", "Sair")]

    def __init__(self) -> None:
        super().__init__()
        configure_theme(self)

    def compose(self) -> ComposeResult:
        yield Static("◆ workflow / CLI", id="settings-brand", markup=False)
        yield AppearancePanel(id="appearance-panel")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#appearance-theme", Select).focus()

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if self.screen_stack and isinstance(self.screen, ModalScreen) and action == "quit":
            return False
        return super().check_action(action, parameters)

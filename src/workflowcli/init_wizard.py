from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import unicodedata

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Footer, Input, Label, Select, Static, TextArea

from .context import validate_schema
from .splash import LogoSplash
from .ui import ACCENT, BASE_CSS, MUTED, configure_theme


@dataclass(frozen=True)
class InitData:
    project_name: str
    schema_name: str
    participant_name: str
    participant_email: str
    participant_username: str
    role: str
    root: Path
    project_description: str | None = None


class InitWizard(App[InitData | None]):
    TITLE = "Novo projeto · workflow"
    ENABLE_COMMAND_PALETTE = False
    CSS = BASE_CSS + """
    #splash-container { height: 1fr; }
    #splash-hint { height: 3; text-align: center; color: #8c9690; }
    #setup { width: 100%; height: 1fr; align: center middle; padding: 1 2; }
    #wizard { width: 94; max-width: 100%; height: 32; max-height: 100%; border: round #363e3b; }
    #steps { width: 25; height: 100%; padding: 2; background: $surface; }
    #wordmark { height: 2; color: $primary; text-style: bold; }
    #setup-caption { height: 3; color: #8c9690; }
    .step-label { height: 4; color: #8c9690; padding: 1 0; }
    .step-label.current { color: $primary; text-style: bold; }
    #root-label { height: 1fr; content-align: left bottom; color: #8c9690; }
    #wizard-main { width: 1fr; padding: 1 3; }
    #step-number { height: 1; margin-bottom: 1; }
    #heading { height: 2; text-style: bold; }
    #description { height: auto; margin-bottom: 1; color: #8c9690; }
    #form-scroll { height: 1fr; }
    .page { height: auto; }
    #project-description { height: 5; border: tall #363e3b; background: $background; }
    #project-description:focus { border: tall $primary; }
    .field-hint { height: auto; color: #8c9690; margin-bottom: 1; }
    .identity-row { height: 6; }
    .identity-row > Vertical { width: 1fr; height: auto; }
    .identity-row > Vertical:first-child { margin-right: 1; }
    #review { height: auto; padding: 1 0; }
    #error { height: auto; min-height: 1; }
    #wizard-actions { height: 3; }
    #back { min-width: 10; }
    #next { min-width: 18; margin-left: 1; }
    #button-spacer { width: 1fr; }
    .narrow #steps { display: none; }
    .narrow #wizard-main { padding: 1; }
    .narrow #next { min-width: 14; }
    .narrow #cancel { min-width: 10; }
    .narrow #back { min-width: 8; }
    """
    BINDINGS = [
        Binding("escape", "cancel", "Cancelar"),
        Binding("ctrl+n", "next", "Continuar", priority=True),
        Binding("ctrl+b", "back", "Voltar", priority=True),
    ]

    def __init__(self, root: Path, *, show_splash: bool = True, description: str | None = None) -> None:
        super().__init__()
        configure_theme(self)
        self.root = root
        self.show_splash = show_splash
        self.initial_description = description or ""
        self.step = -1
        self.schema_edited = False
        self.suggested_schema = ""

    def compose(self) -> ComposeResult:
        with Vertical(id="splash-container", classes="" if self.show_splash else "hidden"):
            yield LogoSplash(id="splash")
            yield Static("Qualquer tecla para continuar  ·  Esc sair", id="splash-hint")
        with Container(id="setup", classes="hidden"):
            with Horizontal(id="wizard"):
                with Vertical(id="steps"):
                    yield Static("◆ workflow / CLI", id="wordmark", markup=False)
                    yield Static("Um lugar para organizar\no que vem a seguir.", id="setup-caption")
                    yield Static("01   Seu projeto", id="step-0", classes="step-label")
                    yield Static("02   Sua identidade", id="step-1", classes="step-label")
                    yield Static("03   Tudo pronto", id="step-2", classes="step-label")
                    yield Static(Text(str(self.root), overflow="fold"), id="root-label")
                with Vertical(id="wizard-main"):
                    yield Static("", id="step-number", classes="eyebrow")
                    yield Static("", id="heading", markup=False)
                    yield Static("", id="description", markup=False)
                    with VerticalScroll(id="form-scroll"):
                        with Vertical(id="project-page", classes="page"):
                            yield Label("Nome do projeto", id="project-label")
                            yield Input(placeholder="Ex.: Trabalho de banco de dados", id="project-name", max_length=150)
                            yield Label("Identificador do projeto")
                            yield Input(placeholder="trabalho_de_banco_de_dados", id="schema-name", max_length=63)
                            yield Static("Usado no banco. Letras minúsculas, números e underscore.", classes="field-hint")
                            yield Label("Descrição do projeto (opcional)")
                            yield TextArea(self.initial_description, id="project-description")
                        with Vertical(id="identity-page", classes="page hidden"):
                            yield Label("Seu nome")
                            yield Input(placeholder="Como você quer ser chamado?", id="participant-name", max_length=100)
                            yield Label("E-mail")
                            yield Input(placeholder="voce@exemplo.com", id="participant-email", max_length=100)
                            with Horizontal(classes="identity-row"):
                                with Vertical():
                                    yield Label("Nome de usuário")
                                    yield Input(placeholder="seu_usuario", id="participant-username", max_length=50)
                                with Vertical():
                                    yield Label("Papel no projeto")
                                    yield Select(
                                        [("Gestor", "gestor"), ("Desenvolvedor", "desenvolvedor"), ("Colaborador", "colaborador")],
                                        value="gestor", allow_blank=False, id="role",
                                    )
                        with Vertical(id="review-page", classes="page hidden"):
                            yield Static("", id="review", markup=False)
                            yield Static("Ao confirmar, o projeto será criado e associado a esta pasta.", classes="field-hint")
                    yield Static("", id="error", classes="form-error", markup=False)
                    with Horizontal(id="wizard-actions"):
                        yield Button("Voltar", id="back")
                        yield Static("", id="button-spacer")
                        yield Button("Cancelar", id="cancel")
                        yield Button("Continuar →", variant="primary", id="next")
        yield Footer()

    def on_mount(self) -> None:
        self.set_class(self.size.width < 84, "narrow")
        if not self.show_splash:
            self.start_form()

    def on_resize(self, event: events.Resize) -> None:
        self.set_class(event.size.width < 84, "narrow")

    def on_key(self, event: events.Key) -> None:
        if self.step < 0 and event.key not in {"escape", "ctrl+c"}:
            event.stop()
            event.prevent_default()
            self.start_form()

    def on_logo_splash_finished(self) -> None:
        self.start_form()

    def start_form(self) -> None:
        if self.step >= 0:
            return
        self.query_one(LogoSplash).finish()
        self.step = 0
        self.query_one("#splash-container").add_class("hidden")
        self.query_one("#setup").remove_class("hidden")
        self.show_step()

    @staticmethod
    def suggest_schema(name: str) -> str:
        name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
        name = re.sub(r"[^a-z0-9]+", "_", name).strip("_")
        if not name:
            return ""
        if not name[0].isalpha() or name.startswith("pg_") or name in {"public", "information_schema"}:
            name = "projeto_" + name
        return name[:63]

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "schema-name":
            self.schema_edited = event.value != self.suggested_schema
        elif event.input.id == "project-name" and not self.schema_edited:
            self.suggested_schema = self.suggest_schema(event.value)
            self.query_one("#schema-name", Input).value = self.suggested_schema
        if self.step >= 0:
            self.query_one("#error", Static).update("")

    def value(self, field: str) -> str:
        return self.query_one(f"#{field}", Input).value.strip()

    def show_step(self) -> None:
        headings = ("Dê um nome à sua próxima ideia.", "Quem está por trás do projeto?", "Vamos começar?")
        descriptions = (
            "Crie seu espaço de trabalho. Você pode ajustar o identificador sugerido.",
            "Use os mesmos dados da sua identidade nos outros projetos.",
            "Confira os dados antes de criar o projeto.",
        )
        self.query_one("#step-number", Static).update(f"NOVO PROJETO  /  {self.step + 1:02d} DE 03")
        self.query_one("#heading", Static).update(headings[self.step])
        self.query_one("#description", Static).update(descriptions[self.step])
        for index, page in enumerate(("project", "identity", "review")):
            self.query_one(f"#{page}-page").set_class(index != self.step, "hidden")
            self.query_one(f"#step-{index}").set_class(index == self.step, "current")
        self.query_one("#back", Button).disabled = self.step == 0
        self.query_one("#next", Button).label = "Criar projeto" if self.step == 2 else "Continuar →"
        self.query_one("#error", Static).update("")
        self.query_one("#form-scroll", VerticalScroll).scroll_home(animate=False)
        if self.step < 2:
            self.query_one("#project-name" if self.step == 0 else "#participant-name", Input).focus()
        else:
            self.show_review()
            self.query_one("#next", Button).focus()

    def show_review(self) -> None:
        text = Text()
        for label, value in (
            ("Projeto", self.value("project-name")),
            ("Identificador", self.value("schema-name")),
            ("Descrição", self.query_one("#project-description", TextArea).text.strip() or "Sem descrição."),
            ("Participante", self.value("participant-name")),
            ("E-mail", self.value("participant-email")),
            ("Usuário", self.value("participant-username")),
            ("Papel", str(self.query_one("#role", Select).value)),
            ("Pasta", str(self.root)),
        ):
            text.append(f"{label}\n", style=MUTED)
            text.append(f"{value}\n\n", style=ACCENT if label == "Projeto" else "")
        self.query_one("#review", Static).update(text)

    def next_step(self) -> None:
        if self.step < 0:
            self.start_form()
            return
        try:
            if self.step == 0:
                if not self.value("project-name"):
                    raise ValueError("Dê um nome ao projeto para continuar.")
                validate_schema(self.value("schema-name"))
            elif self.step == 1:
                if not self.value("participant-name") or not self.value("participant-username"):
                    raise ValueError("Preencha seu nome e nome de usuário.")
                if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", self.value("participant-email")):
                    raise ValueError("Informe um e-mail válido, como voce@exemplo.com.")
            else:
                self.confirm()
                return
        except ValueError as exc:
            self.query_one("#error", Static).update(str(exc))
            return
        self.step += 1
        self.show_step()

    def previous_step(self) -> None:
        if self.step > 0:
            self.step -= 1
            self.show_step()

    def action_next(self) -> None:
        self.next_step()

    def action_back(self) -> None:
        self.previous_step()

    def action_cancel(self) -> None:
        self.exit(None)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.next_step()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "next":
            self.next_step()
        elif event.button.id == "back":
            self.previous_step()
        elif event.button.id == "cancel":
            self.exit(None)

    def confirm(self) -> None:
        self.exit(InitData(
            project_name=self.value("project-name"),
            schema_name=self.value("schema-name"),
            participant_name=self.value("participant-name"),
            participant_email=self.value("participant-email"),
            participant_username=self.value("participant-username"),
            role=str(self.query_one("#role", Select).value),
            root=self.root,
            project_description=self.query_one("#project-description", TextArea).text.strip() or None,
        ))

import psycopg
from rich.cells import cell_len
from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, HorizontalScroll, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Input, Label, Static, TextArea

from .context import ProjectContext
from .models.project import Project
from .services.project_service import ProjectService

PROJECT_ERRORS = (ValueError, LookupError, RuntimeError, OSError, psycopg.Error)


class ProjectEditor(ModalScreen[Project | None]):
    CSS = """
    ProjectEditor { align: center middle; background: #000000 65%; }
    #project-editor { width: 76; max-width: 96%; height: 26; max-height: 95%; padding: 1 2; border: round $primary; background: $surface; }
    #project-editor-title { height: 1; text-style: bold; color: $primary; }
    #project-editor-fields { height: 1fr; min-height: 3; }
    #project-description { height: 6; }
    #project-editor-context { height: auto; color: $text-muted; }
    #project-editor-error { height: auto; max-height: 3; min-height: 1; color: $error; }
    #project-editor-actions { height: 3; align-horizontal: right; }
    #project-editor-actions Button { margin-left: 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancelar"), Binding("ctrl+s", "save", "Salvar", priority=True)]

    def __init__(self, service: ProjectService, project: Project) -> None:
        super().__init__()
        self.service, self.project = service, project

    def compose(self) -> ComposeResult:
        with Vertical(id="project-editor"):
            yield Static("EDITAR PROJETO", id="project-editor-title")
            with VerticalScroll(id="project-editor-fields"):
                yield Static(f"#{self.project.id} · Schema: {self.project.schema}\nPasta: {self.project.root}\n"
                             "Schema e pasta identificam o projeto e permanecem fixos.", id="project-editor-context", markup=False)
                yield Label("Nome")
                yield Input(self.project.name, id="project-name-input", max_length=150)
                yield Label("Descrição")
                yield TextArea(self.project.description or "", id="project-description")
            yield Static("", id="project-editor-error", markup=False)
            with Horizontal(id="project-editor-actions"):
                yield Button("Cancelar", id="project-editor-cancel")
                yield Button("Salvar", id="project-editor-save", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#project-name-input", Input).focus()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def action_save(self) -> None:
        try:
            project = self.service.update(
                self.project.context, name=self.query_one("#project-name-input", Input).value,
                description=self.query_one("#project-description", TextArea).text,
            )
        except PROJECT_ERRORS as exc:
            self.query_one("#project-editor-error", Static).update(str(exc))
            return
        self.dismiss(project)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "project-editor-save":
            self.action_save()
        else:
            self.action_cancel()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.action_save()


class ConfirmProjectDelete(ModalScreen[bool]):
    CSS = """
    ConfirmProjectDelete { align: center middle; background: #000000 65%; }
    #project-delete-dialog { width: 76; max-width: 96%; height: 24; max-height: 95%; padding: 1 2; border: round $error; background: $surface; }
    #project-delete-title { height: 1; color: $error; text-style: bold; }
    #project-delete-copy { height: 1fr; min-height: 3; }
    #project-delete-error { height: auto; max-height: 3; color: $error; }
    #project-delete-actions { height: 3; align-horizontal: right; }
    #project-delete-actions Button { margin-left: 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancelar")]

    def __init__(self, service: ProjectService, project: Project, *, current: bool = False) -> None:
        super().__init__()
        self.service, self.project, self.current = service, project, current

    def compose(self) -> ComposeResult:
        with Vertical(id="project-delete-dialog"):
            yield Static("EXCLUIR PROJETO", id="project-delete-title")
            with VerticalScroll(id="project-delete-copy"):
                yield Static(f"#{self.project.id} · {self.project.name}\nSchema: {self.project.schema}\n\n"
                             "A exclusão removerá todas as tarefas, comentários, labels, dependências, vetores e demais dados deste projeto, "
                             "seu schema e seus vínculos com participantes. A operação é irreversível.\n"
                             "Os cadastros globais dos participantes e os outros projetos serão preservados. A pasta local permanece.\n"
                             + ("Este é o projeto aberto: a sessão será encerrada após a exclusão.\n" if self.current else "")
                             + f"\nDigite exatamente: {self.project.confirmation}", markup=False)
            yield Input(placeholder="Confirmação da exclusão", id="project-delete-text")
            yield Static("", id="project-delete-error", markup=False)
            with Horizontal(id="project-delete-actions"):
                yield Button("Cancelar", id="project-delete-cancel")
                yield Button("Excluir projeto", id="project-delete-confirm", variant="error", disabled=True)

    def on_mount(self) -> None:
        self.query_one("#project-delete-cancel", Button).focus()

    def action_cancel(self) -> None:
        self.dismiss(False)

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()
        self.query_one("#project-delete-confirm", Button).disabled = event.value != self.project.confirmation

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "project-delete-cancel":
            self.action_cancel()
        elif event.button.id == "project-delete-confirm":
            try:
                self.service.delete(self.project.context, self.query_one("#project-delete-text", Input).value)
            except PROJECT_ERRORS as exc:
                self.query_one("#project-delete-error", Static).update(str(exc))
                return
            self.dismiss(True)


class ProjectsPanel(Vertical):
    DEFAULT_CSS = """
    ProjectsPanel { padding: 1 2; }
    #projects-heading { height: 1; color: $primary; text-style: bold; }
    #projects-actions { height: 3; margin-bottom: 1; }
    #projects-actions Button { margin-right: 1; }
    #projects-table { height: 1fr; min-height: 3; scrollbar-gutter: stable; }
    #projects-preview { height: auto; max-height: 4; min-height: 2; color: $text-muted; }
    #projects-message { height: auto; min-height: 1; max-height: 2; }
    #projects-message.error { color: $error; }
    ProjectsPanel.compact { padding: 0 1; }
    """

    class Selected(Message):
        def __init__(self, context: ProjectContext, name: str) -> None:
            super().__init__()
            self.context, self.name = context, name

    class Changed(Message):
        def __init__(self, project: Project, *, deleted: bool = False) -> None:
            super().__init__()
            self.project, self.deleted = project, deleted

    def __init__(self, service: ProjectService, context: ProjectContext | None = None) -> None:
        super().__init__()
        self.service, self.context = service, context
        self.projects: dict[int, Project] = {}

    def compose(self) -> ComposeResult:
        yield Static("PROJETOS ACESSÍVEIS", id="projects-heading")
        with HorizontalScroll(id="projects-actions"):
            yield Button("Abrir", id="project-open", variant="primary", disabled=True)
            yield Button("Editar", id="project-edit", disabled=True)
            yield Button("Excluir", id="project-delete", variant="error", disabled=True)
            yield Button("Atualizar", id="projects-refresh")
        yield DataTable(id="projects-table", cursor_type="row", zebra_stripes=True, show_row_labels=False)
        yield Static("", id="projects-preview", markup=False)
        yield Static("", id="projects-message", markup=False)

    def on_mount(self) -> None:
        self.set_class(self.size.height < 26, "compact")
        self.load_projects()

    def on_resize(self, event: events.Resize) -> None:
        self.set_class(event.size.height < 26, "compact")

    def selected_project(self) -> Project | None:
        table = self.query_one("#projects-table", DataTable)
        if not table.row_count:
            return None
        return self.projects.get(int(str(table.get_row_at(table.cursor_row)[0])))

    def update_selection(self) -> None:
        project = self.selected_project()
        for name in ("project-open", "project-edit", "project-delete"):
            self.query_one(f"#{name}", Button).disabled = project is None
        self.query_one("#projects-preview", Static).update(
            (f"{'Projeto aberto · ' if project.context == self.context else ''}Pasta: {project.root}\n"
             f"{project.description or 'Sem descrição.'}") if project else
            "Para criar um projeto, execute workflowcli init na pasta desejada.")

    def show_message(self, text: str, *, error: bool = False) -> None:
        message = self.query_one("#projects-message", Static)
        message.update(text)
        message.set_class(error, "error")

    def load_projects(self) -> None:
        selected = self.selected_project()
        table = self.query_one("#projects-table", DataTable)
        table.clear(columns=True)
        self.projects = {}
        try:
            projects = self.service.list_projects()
        except PROJECT_ERRORS as exc:
            self.show_message(f"Não foi possível carregar: {exc}", error=True)
            self.update_selection()
            return
        rows = [(str(project.id), project.name, project.schema) for project in projects]
        for index, title in enumerate(("ID", "Projeto", "Schema")):
            table.add_column(title, width=max([cell_len(title), *(cell_len(row[index]) for row in rows)]))
        for index, project in enumerate(projects):
            self.projects[project.id] = project
            table.add_row(str(project.id), Text(project.name), Text(project.schema), key=str(project.id))
            if selected and selected.id == project.id:
                table.move_cursor(row=index)
        self.update_selection()
        self.show_message(f"{len(projects)} projetos acessíveis. Enter abre o selecionado.")

    def open_selected(self) -> None:
        project = self.selected_project()
        if project:
            self.post_message(self.Selected(project.context, project.name))

    def edited(self, project: Project | None) -> None:
        if project is not None:
            self.load_projects()
            self.show_message("Projeto atualizado.")
            self.post_message(self.Changed(project))

    def deleted(self, project: Project, confirmed: bool | None) -> None:
        if confirmed:
            if project.context != self.context:
                self.load_projects()
                self.show_message("Projeto excluído. Os outros projetos e os participantes globais foram preservados.")
            self.post_message(self.Changed(project, deleted=True))

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        event.stop()
        self.open_selected()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        event.stop()
        self.update_selection()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "projects-refresh":
            self.load_projects()
            return
        if event.button.id == "project-open":
            self.open_selected()
            return
        project = self.selected_project()
        if project is None:
            return
        try:
            project = self.service.get(project.context)
        except PROJECT_ERRORS as exc:
            self.show_message(str(exc), error=True)
            return
        if event.button.id == "project-edit":
            self.app.push_screen(ProjectEditor(self.service, project), self.edited)
        elif event.button.id == "project-delete":
            self.app.push_screen(ConfirmProjectDelete(self.service, project, current=project.context == self.context),
                                 lambda confirmed: self.deleted(project, confirmed))

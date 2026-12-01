import psycopg
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Label, Select, Static, TextArea

from .models.task_details import TaskComment, TaskDependency, TaskDetails, TaskLabel
from .services.task_details_service import TaskDetailsService
from .ui import label_text


RELATION_ERRORS = (ValueError, LookupError, PermissionError, RuntimeError, psycopg.Error)


class RelationEditor(ModalScreen[bool]):
    CSS = """
    RelationEditor { align: center middle; background: #000000 65%; }
    #relation-editor { width: 76; max-width: 96%; height: 29; max-height: 95%; padding: 1 2; border: round $primary; background: $surface; }
    #relation-title { height: 2; text-style: bold; color: $primary; }
    #relation-fields { height: 1fr; min-height: 3; }
    #relation-fields Static { height: auto; color: $text-muted; }
    #comment-text { height: 1fr; min-height: 5; border: tall $panel; }
    #relation-error { height: auto; min-height: 1; color: $error; }
    """
    BINDINGS = [
        Binding("escape", "cancel", "Cancelar"),
        Binding("ctrl+s", "save", "Salvar", priority=True),
    ]

    def __init__(
        self,
        service: TaskDetailsService,
        details: TaskDetails,
        kind: str,
        original: TaskComment | TaskLabel | TaskDependency | None = None,
    ) -> None:
        super().__init__()
        self.service = service
        self.details = details
        self.kind = kind
        self.original = original

    def compose(self) -> ComposeResult:
        titles = {
            "comment": "Comentário",
            "label": "Label da tarefa",
            "dependency": "Dependência da tarefa",
        }
        with Vertical(id="relation-editor"):
            yield Static(f"{'Editar' if self.original else 'Adicionar'} · {titles[self.kind]}", id="relation-title")
            with VerticalScroll(id="relation-fields"):
                if self.kind == "comment":
                    yield Static("A autoria é vinculada à identidade autenticada. Ctrl+S salva; Esc cancela.")
                    yield TextArea(self.original.text if isinstance(self.original, TaskComment) else "", id="comment-text")
                elif self.kind == "label":
                    options = list(self.details.available_labels)
                    if isinstance(self.original, TaskLabel):
                        options.append(self.original)
                    yield Label("Label cadastrada no projeto")
                    yield Select(
                        [(label_text(label.name, label.color), label.id) for label in options],
                        allow_blank=False,
                        value=self.original.id if isinstance(self.original, TaskLabel) else options[0].id,
                        id="relation-label",
                    )
                    yield Static("Esta operação altera somente a associação. Para editar o cadastro da label, use Cadastros.")
                else:
                    task_id = self.details.task.id
                    incoming = not isinstance(self.original, TaskDependency) or self.original.blocked_id == task_id
                    other_id = (
                        self.original.blocker_id if incoming else self.original.blocked_id
                    ) if self.original else None
                    yield Label("Sentido da relação")
                    yield Select(
                        [("Esta tarefa depende de…", "incoming"), ("Esta tarefa bloqueia…", "outgoing")],
                        value="incoming" if incoming else "outgoing",
                        allow_blank=False,
                        id="relation-direction",
                    )
                    options = [
                        (f"#{task.id} · {task.title}", task.id)
                        for task in self.details.project_tasks
                        if task.id != task_id
                    ]
                    yield Label("Outra tarefa do mesmo projeto")
                    yield Select(options, value=other_id or options[0][1], allow_blank=False, id="relation-task")
                    yield Static("Dependências organizam o fluxo. Ciclos e autorreferências são recusados; a conclusão das tarefas permanece manual.")
            yield Static("", id="relation-error", markup=False)
            with Horizontal(classes="actions"):
                yield Button("Cancelar", id="relation-cancel")
                yield Button("Salvar", id="relation-save", variant="primary")

    def on_mount(self) -> None:
        selector = {
            "comment": "#comment-text",
            "label": "#relation-label",
            "dependency": "#relation-direction",
        }
        self.query_one(selector[self.kind]).focus()

    def action_cancel(self) -> None:
        self.dismiss(False)

    def action_save(self) -> None:
        task_id = self.details.task.id
        try:
            if self.kind == "comment":
                self.service.save_comment(
                    task_id,
                    self.query_one("#comment-text", TextArea).text,
                    self.original.id if isinstance(self.original, TaskComment) else None,
                )
            elif self.kind == "label":
                label_id = self.query_one("#relation-label", Select).value
                if not isinstance(label_id, int):
                    raise ValueError("Selecione uma label.")
                self.service.save_label(
                    task_id,
                    label_id,
                    self.original.id if isinstance(self.original, TaskLabel) else None,
                )
            else:
                other_id = self.query_one("#relation-task", Select).value
                if not isinstance(other_id, int):
                    raise ValueError("Selecione outra tarefa.")
                self.service.save_dependency(
                    task_id,
                    other_id,
                    str(self.query_one("#relation-direction", Select).value),
                    self.original if isinstance(self.original, TaskDependency) else None,
                )
        except RELATION_ERRORS as exc:
            self.query_one("#relation-error", Static).update(str(exc))
            return
        self.dismiss(True)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "relation-save":
            self.action_save()
        else:
            self.action_cancel()

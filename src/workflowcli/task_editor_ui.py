from __future__ import annotations

import psycopg
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Select, Static, TextArea

from .date_input import DateInput
from .dates import format_date, parse_date
from .models.task import Task
from .services.task_service import TaskService


class ConfirmDelete(ModalScreen[bool]):
    CSS = """
    ConfirmDelete { align: center middle; background: #000000 65%; }
    #delete-dialog { width: 60; max-width: 95%; height: auto; max-height: 95%; padding: 1 3; border: round $error; background: $surface; }
    #delete-heading { color: $error; text-style: bold; height: 2; }
    #delete-title { height: auto; margin-bottom: 1; text-style: bold; }
    #delete-copy { height: auto; color: $foreground; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancelar")]

    def __init__(self, task: Task) -> None:
        super().__init__()
        self.editing_task = task

    def compose(self) -> ComposeResult:
        with Vertical(id="delete-dialog"):
            yield Static("EXCLUIR TAREFA", id="delete-heading")
            yield Static(f"#{self.editing_task.id}  {self.editing_task.title}", id="delete-title", markup=False)
            yield Static("A tarefa e seus comentários serão removidos. Essa ação não pode ser desfeita.", id="delete-copy")
            with Horizontal(classes="actions"):
                yield Button("Manter tarefa", id="cancel")
                yield Button("Excluir tarefa", id="confirm", variant="error")

    def on_mount(self) -> None:
        self.query_one("#cancel", Button).focus()

    def action_cancel(self) -> None:
        self.dismiss(False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.dismiss(event.button.id == "confirm")


class TaskEditor(ModalScreen[bool]):
    CSS = """
    TaskEditor { align: center middle; background: #000000 65%; }
    #editor-dialog { width: 76; max-width: 96%; height: 36; max-height: 95%; border: round $primary; padding: 1 3; background: $surface; }
    #editor-heading { height: 2; text-style: bold; }
    #editor-caption { height: auto; color: $text-muted; }
    #editor-fields { height: 1fr; min-height: 4; }
    #description { height: 4; border: tall $panel; background: $background; }
    #description:focus { border: tall $primary; }
    .editor-row { height: 6; }
    .editor-row > Vertical { width: 1fr; height: auto; margin-right: 1; }
    .editor-row > Vertical:last-child { margin-right: 0; }
    #editor-error { height: auto; min-height: 1; }
    """
    BINDINGS = [
        Binding("escape", "cancel", "Cancelar"),
        Binding("ctrl+s", "save", "Salvar", priority=True),
    ]

    def __init__(
        self,
        service: TaskService,
        statuses: list[tuple[str, int]],
        priorities: list[tuple[str, int]],
        task: Task | None = None,
        *,
        members: list[tuple[int, str, str, str]] | None = None,
        categories: list[tuple[str, int]] | None = None,
        checkpoints: list[tuple[str, int]] | None = None,
    ) -> None:
        super().__init__()
        self.service = service
        self.statuses = statuses
        self.priorities = priorities
        self.editing_task = task
        self.members = list(members or [])
        if task and task.responsible_id is not None and not any(row[0] == task.responsible_id for row in self.members):
            self.members.append((task.responsible_id, task.responsible_name or "Responsável atual", "", ""))
        self.categories = list(categories or [])
        self.checkpoints = list(checkpoints or [])
        if task and task.category_id is not None and not any(row[1] == task.category_id for row in self.categories):
            self.categories.append((task.category_name or f"Categoria #{task.category_id}", task.category_id))
        if task and task.checkpoint_id is not None and not any(row[1] == task.checkpoint_id for row in self.checkpoints):
            self.checkpoints.append((task.checkpoint_name or f"Checkpoint #{task.checkpoint_id}", task.checkpoint_id))

    def compose(self) -> ComposeResult:
        task = self.editing_task
        with Vertical(id="editor-dialog"):
            yield Static("EDITAR TAREFA" if task else "NOVA TAREFA", classes="eyebrow")
            yield Static(f"Ajuste os próximos passos · #{task.id}" if task else "O que precisa acontecer?", id="editor-heading", markup=False)
            yield Static("Ctrl+S para salvar  ·  Esc para cancelar", id="editor-caption")
            with VerticalScroll(id="editor-fields"):
                yield Label("Título")
                yield Input(task.title if task else "", placeholder="Uma ação clara e objetiva", id="title", max_length=200)
                yield Label("Descrição")
                yield TextArea(task.description or "" if task else "", id="description", placeholder="Contexto, detalhes e critérios de conclusão…")
                with Horizontal(classes="editor-row"):
                    with Vertical():
                        yield Label("Status")
                        yield Select(self.statuses, value=task.status_id if task else self.statuses[0][1], allow_blank=False, id="status")
                    with Vertical():
                        yield Label("Prioridade")
                        yield Select(self.priorities, value=task.priority_id if task else self.priorities[0][1], allow_blank=False, id="priority")
                yield Label("Prazo · opcional")
                yield DateInput(format_date(task.due_date) if task else "", id="due-date")
                yield Label("Responsável · membro deste projeto")
                yield Select(
                    [("Sem responsável", 0), *[(f"{name} · {email}" if email else name, pid) for pid, name, email, _ in self.members]],
                    value=task.responsible_id if task and task.responsible_id is not None else 0,
                    allow_blank=False,
                    id="responsible",
                )
                yield Label("Categoria · opcional")
                yield Select(
                    [("Sem categoria", 0), *self.categories],
                    value=task.category_id if task and task.category_id else 0,
                    allow_blank=False,
                    id="category",
                )
                yield Label("Checkpoint · opcional")
                yield Select(
                    [("Sem checkpoint", 0), *self.checkpoints],
                    value=task.checkpoint_id if task and task.checkpoint_id else 0,
                    allow_blank=False,
                    id="checkpoint",
                )
            yield Static("", id="editor-error", classes="form-error", markup=False)
            with Horizontal(classes="actions"):
                yield Button("Cancelar", id="editor-cancel")
                yield Button("Salvar alterações" if task else "Criar tarefa", id="editor-save", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#title", Input).focus()

    def action_cancel(self) -> None:
        self.dismiss(False)

    def action_save(self) -> None:
        title = self.query_one("#title", Input).value.strip()
        if not title:
            self.query_one("#editor-error", Static).update("Informe um título para a tarefa.")
            self.query_one("#title", Input).focus()
            return
        value = self.query_one("#due-date", Input).value.strip()
        try:
            due_date = parse_date(value)
        except ValueError as exc:
            self.query_one("#editor-error", Static).update(f"Prazo inválido. {exc}")
            self.query_one("#due-date", Input).focus()
            return
        values = dict(
            title=title,
            description=self.query_one("#description", TextArea).text.strip() or None,
            due_date=due_date,
            status_id=int(self.query_one("#status", Select).value),
            priority_id=int(self.query_one("#priority", Select).value),
            responsible_id=int(self.query_one("#responsible", Select).value) or None,
            category_id=int(self.query_one("#category", Select).value) or None,
            checkpoint_id=int(self.query_one("#checkpoint", Select).value) or None,
        )
        try:
            if self.editing_task:
                self.service.update_task(task_id=self.editing_task.id, **values)
            else:
                self.service.create_task(**values)
        except Exception as exc:
            message = (
                "Uma referência não está mais disponível no projeto. Feche e reabra o formulário para atualizar as opções."
                if isinstance(exc, psycopg.errors.ForeignKeyViolation)
                else f"Não foi possível salvar: {exc}"
            )
            self.query_one("#editor-error", Static).update(message)
            return
        self.dismiss(True)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "editor-save":
            self.action_save()
        elif event.button.id == "editor-cancel":
            self.action_cancel()

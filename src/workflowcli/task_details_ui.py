"""Task relationships: author-owned comments, label links and dependency edges."""
import asyncio
from threading import Event

import psycopg
from rich.text import Text
from textual.app import ComposeResult
from textual import events, work
from textual.binding import Binding
from textual.containers import Horizontal, HorizontalScroll, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Static, TabbedContent, TabPane

from .catalog_ui import CatalogConfirm
from .dates import format_date, format_datetime
from .embeddings import LocalEmbeddings
from .services.embedding_service import EmbeddingService, SimilarTask, generate_in_background, search_in_background
from .models.embedding import EmbeddingInfo
from .models.task_details import TaskComment, TaskDetails
from .services.task_details_service import TaskDetailsService
from .task_relations_ui import RelationEditor
from .ui import label_text, set_table_columns

DETAIL_ERRORS = (ValueError, LookupError, PermissionError, RuntimeError, psycopg.Error)


class TaskDetailsScreen(ModalScreen[bool]):
    CSS = """
    TaskDetailsScreen { align: center middle; background: #000000 65%; }
    #task-details-dialog { width: 110; max-width: 98%; height: 96%; padding: 0 1; border: round $primary; background: $surface; }
    #task-details-heading { height: 1; text-style: bold; color: $primary; }
    #task-details-meta { height: 1; color: $text-muted; }
    #task-details-tabs { height: 1fr; }
    #task-details-tabs > ContentSwitcher { height: 1fr; }
    #task-details-tabs TabPane { padding: 0; }
    .relation-toolbar { height: 3; }
    .relation-toolbar Button { margin-right: 1; min-width: 12; }
    .relation-table { height: 1fr; min-height: 3; }
    #comment-preview-scroll { height: 4; }
    #comment-preview { height: auto; padding: 0 1; color: $text-muted; }
    #task-details-message { height: auto; min-height: 1; color: $text-muted; }
    #task-details-message.error { color: $error; }
    #similar-help { height: auto; max-height: 3; color: $text-muted; overflow-y: auto; }
    #similar-message { height: auto; max-height: 3; color: $text-muted; overflow-y: auto; }
    #embedding-scroll { height: 1fr; min-height: 3; }
    #embedding-fields, #embedding-source { height: auto; margin: 0 1 1 1; }
    #embedding-help, #embedding-message { height: auto; max-height: 3; color: $text-muted; }
    #embedding-message.error { color: $error; }
    #task-details-footer { height: 3; align-horizontal: right; }
    #task-details-footer Button { margin-left: 1; }
    #task-overview Static { height: auto; margin: 0 1 1 1; }
    TaskDetailsScreen.compact #task-details-meta { display: none; }
    TaskDetailsScreen.compact #comment-preview-scroll { height: 2; }
    TaskDetailsScreen.compact #embedding-help { display: none; }
    TaskDetailsScreen.compact #embedding-message { max-height: 2; }
    """
    BINDINGS = [Binding("escape", "close", "Voltar"), Binding("ctrl+r", "refresh", "Atualizar")]

    def __init__(self, service: TaskDetailsService, task_id: int) -> None:
        super().__init__()
        self.service = service
        self.task_id = task_id
        self.details: TaskDetails | None = None
        self.changed = False
        self.similar_tasks: list[SimilarTask] = []
        self.embedding_backend = LocalEmbeddings()
        self.embedding_service = EmbeddingService(service.connection, service.context, self.embedding_backend)
        self.embedding_info: EmbeddingInfo | None = None
        self.embedding_busy = False
        self.search_cancelled = Event()

    def compose(self) -> ComposeResult:
        with Vertical(id="task-details-dialog"):
            yield Static("Detalhes da tarefa", id="task-details-heading", markup=False)
            yield Static("", id="task-details-meta", markup=False)
            with TabbedContent(initial="task-comments", id="task-details-tabs"):
                with TabPane("Resumo", id="task-summary"):
                    with VerticalScroll(id="task-overview"):
                        yield Static("", id="task-overview-fields", markup=False)
                        yield Static("", id="task-overview-description", markup=False)
                with TabPane("Comentários", id="task-comments"):
                    with HorizontalScroll(classes="relation-toolbar"):
                        yield Button("+ Comentar", id="comment-add", variant="primary")
                        yield Button("Editar", id="comment-edit")
                        yield Button("Excluir", id="comment-delete", variant="error")
                    yield DataTable(id="comments-table", cursor_type="row", show_row_labels=False, classes="relation-table")
                    with VerticalScroll(id="comment-preview-scroll"):
                        yield Static("Selecione um comentário para ler o texto completo.", id="comment-preview", markup=False)
                with TabPane("Labels", id="task-labels"):
                    with HorizontalScroll(classes="relation-toolbar"):
                        yield Button("+ Associar", id="label-add", variant="primary")
                        yield Button("Trocar", id="label-edit")
                        yield Button("Desvincular", id="label-delete", variant="error")
                    yield DataTable(id="labels-table", cursor_type="row", show_row_labels=False, classes="relation-table")
                with TabPane("Dependências", id="task-dependencies"):
                    with HorizontalScroll(classes="relation-toolbar"):
                        yield Button("+ Relacionar", id="dependency-add", variant="primary")
                        yield Button("Editar", id="dependency-edit")
                        yield Button("Remover", id="dependency-delete", variant="error")
                    yield DataTable(id="dependencies-table", cursor_type="row", show_row_labels=False, classes="relation-table")
                with TabPane("Semelhantes", id="task-similar"):
                    with HorizontalScroll(classes="relation-toolbar"):
                        yield Button("Buscar semelhantes", id="similar-search", variant="primary")
                        yield Button("Abrir tarefa", id="similar-open", disabled=True)
                    yield Static("Até 10 vizinhos por tema; os últimos podem ter baixa semelhança.\n"
                                 "Cosseno não confirma duplicidade. Intenções opostas podem pontuar alto.",
                                 id="similar-help", markup=False)
                    yield DataTable(id="similar-table", cursor_type="row", show_row_labels=False, classes="relation-table")
                    yield Static("Clique em Buscar semelhantes. Na primeira busca, os vetores das tarefas serão gerados. "
                                 "O modelo precisa ter sido preparado com embeddings-prepare.", id="similar-message", markup=False)
                with TabPane("Embedding", id="task-embedding"):
                    with HorizontalScroll(classes="relation-toolbar"):
                        yield Button("Gerar vetor", id="embedding-generate", variant="primary", disabled=True)
                        yield Button("Remover", id="embedding-delete", variant="error", disabled=True)
                        yield Button("Atualizar", id="embedding-refresh")
                    yield Static("As ações afetam somente o vetor desta tarefa. Remover preserva a tarefa; "
                                 "uma próxima busca de semelhantes pode gerar o vetor novamente.", id="embedding-help", markup=False)
                    with VerticalScroll(id="embedding-scroll"):
                        yield Static("", id="embedding-fields", markup=False)
                        yield Static("", id="embedding-source", markup=False)
                    yield Static("Atualize para consultar o embedding.", id="embedding-message", markup=False)
            yield Static("", id="task-details-message", markup=False)
            with Horizontal(id="task-details-footer"):
                yield Button("Atualizar", id="task-details-refresh")
                yield Button("Voltar · Esc", id="task-details-close")

    def on_mount(self) -> None:
        self.set_class(self.size.height < 26, "compact")
        self.load_details()
        self.call_after_refresh(self.focus_tab, "task-comments")

    def on_resize(self, event: events.Resize) -> None:
        self.set_class(event.size.height < 26, "compact")

    def action_close(self) -> None:
        self.search_cancelled.set()
        self.workers.cancel_group(self, "similarity")
        self.dismiss(self.changed)

    def action_refresh(self) -> None:
        self.load_details()

    def on_unmount(self) -> None:
        self.search_cancelled.set()

    def update_embedding_actions(self) -> None:
        info = self.embedding_info
        self.query_one("#embedding-generate", Button).disabled = self.embedding_busy or self.details is None or info is None
        self.query_one("#embedding-delete", Button).disabled = self.embedding_busy or info is None or info.id is None
        self.query_one("#embedding-refresh", Button).disabled = self.embedding_busy
        self.query_one("#similar-search", Button).disabled = self.embedding_busy or self.details is None
        self.query_one("#similar-open", Button).disabled = self.embedding_busy or not self.similar_tasks

    def embedding_message(self, text: str, *, error: bool = False) -> None:
        message = self.query_one("#embedding-message", Static)
        message.update(text)
        message.set_class(error, "error")

    def load_embedding(self) -> bool:
        self.embedding_info = None
        self.query_one("#embedding-fields", Static).update("")
        self.query_one("#embedding-source", Static).update("")
        try:
            info = self.embedding_service.info(self.task_id)
        except DETAIL_ERRORS as exc:
            self.embedding_message(str(exc), error=True)
        else:
            self.embedding_info = info
            exists = info.id is not None
            status = "Atualizado" if info.current else "Desatualizado ou incompatível" if exists else "Ainda não gerado"
            fields = f"Situação: {status}\n"
            if exists:
                fields += (f"Embedding: #{info.id}\nModelo: {info.model}\nDimensões: {info.dimensions}\n"
                           f"Gerado em: {format_datetime(info.generated_at) if info.generated_at else 'Não informado'}")
                self.query_one("#embedding-source", Static).update("Texto de origem:\n" + (info.source or "Não registrado neste vetor legado."))
            else:
                fields += f"Modelo previsto: {self.embedding_backend.model_key}\nDimensões: {self.embedding_backend.dimensions}"
            self.query_one("#embedding-fields", Static).update(fields)
            self.query_one("#embedding-generate", Button).label = "Regenerar" if exists else "Gerar vetor"
            self.embedding_message("Processamento de embeddings em andamento…" if self.embedding_busy else
                                   "Consulta concluída. Gerar/regenerar processa somente esta tarefa, usando o modelo local preparado.")
        self.update_embedding_actions()
        return self.embedding_info is not None

    def background_parameters(self) -> dict[str, str]:
        parameters = self.service.connection.info.get_parameters()
        password = self.service.connection.info.password
        if password:
            parameters["password"] = password
        parameters.setdefault("connect_timeout", "5")
        return parameters

    def clear_similarity(self) -> None:
        self.similar_tasks = []
        self.query_one("#similar-table", DataTable).clear()
        self.query_one("#similar-open", Button).disabled = True
        self.query_one("#similar-message", Static).update("Execute Buscar semelhantes para comparar os textos e vetores atuais.")

    @work(group="similarity", exit_on_error=False)
    async def generate_embedding(self) -> None:
        if self.embedding_busy:
            return
        self.embedding_busy = True
        self.update_embedding_actions()
        self.embedding_message("Gerando o vetor desta tarefa… Você pode continuar navegando ou voltar.")
        try:
            result = await asyncio.to_thread(generate_in_background, self.background_parameters(), self.service.context,
                                             self.task_id, self.search_cancelled, self.embedding_backend)
            if result is not None and not self.search_cancelled.is_set():
                self.changed = True
                self.clear_similarity()
                if self.load_embedding():
                    self.embedding_message("Vetor gerado e salvo. As comparações anteriores foram limpas; execute a busca para atualizá-las.")
        except DETAIL_ERRORS as exc:
            self.embedding_message(str(exc), error=True)
        finally:
            self.embedding_busy = False
            if self.is_mounted and not self.search_cancelled.is_set():
                self.update_embedding_actions()

    def remove_embedding(self) -> None:
        expected = self.embedding_info
        if self.embedding_busy or expected is None or expected.id is None:
            return

        def finish(confirmed: bool | None) -> None:
            if not confirmed:
                return
            try:
                self.embedding_service.delete(expected)
            except DETAIL_ERRORS as exc:
                self.embedding_message(str(exc), error=True)
                return
            self.changed = True
            self.clear_similarity()
            if self.load_embedding():
                self.embedding_message("Embedding removido. A tarefa foi preservada. Uma próxima busca pode gerar o vetor novamente.")

        self.app.push_screen(CatalogConfirm("Remover embedding", f"Remover o embedding #{expected.id} da tarefa #{self.task_id}? "
                                           "O texto e os demais dados da tarefa serão preservados. A busca de semelhantes poderá gerar outro vetor."), finish)

    @work(group="similarity", exit_on_error=False)
    async def search_similar(self) -> None:
        if self.embedding_busy:
            return
        self.embedding_busy = True
        self.update_embedding_actions()
        self.query_one("#similar-open", Button).disabled = True
        self.similar_tasks = []
        table = self.query_one("#similar-table", DataTable)
        headers = ("ID", "Tarefa", "Status", "Cosseno ↓")
        set_table_columns(table, headers, [])
        message = self.query_one("#similar-message", Static)
        message.update("Gerando vetores pendentes e comparando tarefas… Você pode continuar navegando ou voltar.")
        try:
            result = await asyncio.to_thread(search_in_background, self.background_parameters(), self.service.context,
                                             self.task_id, self.search_cancelled, self.embedding_backend)
            self.similar_tasks = result.tasks
            rows = [(str(task.id), Text(task.title), Text(task.status), f"{task.score:.3f}".replace(".", ","))
                    for task in result.tasks]
            set_table_columns(table, headers, rows)
            for row in rows:
                table.add_row(*row, key=str(row[0]))
            text = f"{len(result.tasks)} resultados · {result.indexed} vetores gerados nesta busca."
            if result.pending:
                text += f" {result.pending} tarefas ainda sem vetor atual; busque novamente para incluí-las."
            if not result.tasks:
                text += " Nenhuma outra tarefa com vetor atual neste projeto."
            message.update(text + " Altere o texto de uma tarefa e busque novamente para atualizar a comparação.")
            self.load_embedding()
        except DETAIL_ERRORS as exc:
            message.update(str(exc))
        finally:
            self.embedding_busy = False
            if self.is_mounted and not self.search_cancelled.is_set():
                self.update_embedding_actions()

    def open_similar(self) -> None:
        table = self.query_one("#similar-table", DataTable)
        if not self.similar_tasks or not table.row_count:
            return
        task = self.similar_tasks[table.cursor_row]
        self.app.push_screen(TaskDetailsScreen(self.service, task.id), self.finish_edit)

    def show_message(self, message: str, *, error: bool = False) -> None:
        widget = self.query_one("#task-details-message", Static)
        widget.update(message)
        widget.set_class(error, "error")

    def load_details(self) -> None:
        self.details = None
        self.embedding_info = None
        self.update_embedding_actions()
        self.similar_tasks = []
        self.query_one("#similar-table", DataTable).clear()
        self.query_one("#similar-open", Button).disabled = True
        self.query_one("#similar-message", Static).update("Execute Buscar semelhantes para comparar os textos atuais das tarefas.")
        for table_id in ("comments-table", "labels-table", "dependencies-table"):
            self.query_one(f"#{table_id}", DataTable).clear(columns=True)
        try:
            self.details = self.service.details(self.task_id)
        except DETAIL_ERRORS as exc:
            self.query_one("#comment-preview", Static).update("")
            self.query_one("#task-details-meta", Static).update("")
            self.query_one("#task-overview-fields", Static).update("")
            self.query_one("#task-overview-description", Static).update("")
            self.show_message(str(exc), error=True)
            self.update_actions()
            return
        task = self.details.task
        self.query_one("#task-details-heading", Static).update(f"#{task.id} · {task.title}")
        self.query_one("#task-details-meta", Static).update(f"{task.status_name} · {task.priority_name} · {task.responsible_name or 'Sem responsável'}")
        self.query_one("#task-overview-fields", Static).update(
            f"Prazo: {format_date(task.due_date) or 'Não definido'}\n"
            f"Criada: {format_datetime(task.created_at)}\n"
            f"Concluída: {format_datetime(task.completed_at) if task.completed_at else 'Não'}\n"
            f"Categoria: {task.category_name or 'Não definida'}\nCheckpoint: {task.checkpoint_name or 'Não definido'}"
        )
        self.query_one("#task-overview-description", Static).update(task.description or "Sem descrição.")
        comments = self.query_one("#comments-table", DataTable)
        rows = [(str(comment.id), Text(comment.author_name), format_datetime(comment.created_at),
                 Text(comment.text.replace("\n", " ")[:120])) for comment in self.details.comments]
        set_table_columns(comments, ("ID", "Autor", "Data · horário local", "Comentário"), rows)
        for row in rows:
            comments.add_row(*row, key=str(row[0]))
        labels = self.query_one("#labels-table", DataTable)
        labels.cursor_foreground_priority = "renderable"
        rows = [(str(label.id), label_text(label.name, label.color), label_text(label.color or "Sem cor", label.color))
                for label in self.details.labels]
        set_table_columns(labels, ("ID", "Label", "Cor"), rows)
        for row in rows:
            labels.add_row(*row, key=str(row[0]))
        dependencies = self.query_one("#dependencies-table", DataTable)
        tasks = {task.id: task for task in self.details.project_tasks}
        rows = []
        keys = []
        for edge in self.details.dependencies:
            incoming = edge.blocked_id == self.task_id
            other = tasks.get(edge.blocker_id if incoming else edge.blocked_id)
            rows.append(("Depende de" if incoming else "Bloqueia", Text(f"#{other.id} · {other.title}" if other else "Tarefa indisponível"),
                         Text(other.status_name if other else "—")))
            keys.append(f"{edge.blocker_id}:{edge.blocked_id}")
        set_table_columns(dependencies, ("Relação", "Outra tarefa", "Status"), rows)
        for row, key in zip(rows, keys):
            dependencies.add_row(*row, key=key)
        blockers = sum(edge.blocked_id == self.task_id and tasks.get(edge.blocker_id) is not None
                       and tasks[edge.blocker_id].status_stage != "done" for edge in self.details.dependencies)
        self.show_message(f"{blockers} dependências de entrada ainda não concluídas. A conclusão permanece manual."
                          if blockers else "Detalhes atualizados. Comentários só podem ser editados pelo próprio autor.")
        self.update_actions()
        if self.query_one("#task-details-tabs", TabbedContent).active == "task-embedding":
            self.load_embedding()
        self.update_embedding_actions()

    def selected(self, kind: str):
        if self.details is None:
            return None
        table_id = {"comment": "comments-table", "label": "labels-table", "dependency": "dependencies-table"}[kind]
        table = self.query_one(f"#{table_id}", DataTable)
        rows = {"comment": self.details.comments, "label": self.details.labels, "dependency": self.details.dependencies}[kind]
        if not table.row_count or not rows:
            return None
        return rows[min(max(0, table.cursor_row), len(rows) - 1)]

    def update_actions(self) -> None:
        for kind in ("comment", "label", "dependency"):
            row = self.selected(kind)
            editable = row is not None and (kind != "comment" or row.author_id == self.details.author_id)
            for action in ("edit", "delete"):
                self.query_one(f"#{kind}-{action}", Button).disabled = not editable
            self.query_one(f"#{kind}-add", Button).disabled = self.details is None
        if self.details:
            self.query_one("#label-add", Button).disabled = not self.details.available_labels
            self.query_one("#dependency-add", Button).disabled = not any(task.id != self.task_id for task in self.details.project_tasks)
        comment = self.selected("comment")
        self.query_one("#comment-preview", Static).update(comment.text if comment else "Nenhum comentário. Use + Comentar para registrar o contexto.")

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        event.stop()
        self.update_actions()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        event.stop()
        if event.data_table.id == "similar-table":
            self.open_similar()
            return
        kind = {"comments-table": "comment", "labels-table": "label", "dependencies-table": "dependency"}.get(event.data_table.id)
        if kind:
            self.open_editor(kind, editing=True)

    def focus_tab(self, pane_id: str) -> None:
        if not self.is_mounted or self.app.screen is not self:
            return
        if self.query_one("#task-details-tabs", TabbedContent).active != pane_id:
            return
        target = {"task-comments": "comments-table", "task-labels": "labels-table",
                  "task-dependencies": "dependencies-table", "task-similar": "similar-table",
                  "task-embedding": "embedding-generate"}.get(pane_id)
        if pane_id == "task-embedding" and self.query_one("#embedding-generate", Button).disabled:
            target = "embedding-scroll" if self.embedding_busy else "embedding-refresh"
        if target:
            self.query_one(f"#{target}").focus()

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        if event.tabbed_content.id != "task-details-tabs":
            return
        event.stop()
        if event.pane.id != event.tabbed_content.active or self.app.screen is not self:
            return
        if event.pane.id == "task-embedding":
            self.load_embedding()
            self.call_after_refresh(self.focus_tab, event.pane.id)
            return
        self.call_after_refresh(self.focus_tab, event.pane.id)
        if self.details and event.pane.id == "task-labels" and not self.details.available_labels:
            self.show_message("Todas as labels cadastradas já estão associadas." if self.details.labels else
                              "Cadastre labels na aba Cadastros para associá-las a esta tarefa.")
        elif self.details and event.pane.id == "task-dependencies" and len(self.details.project_tasks) < 2:
            self.show_message("Crie outra tarefa neste projeto para registrar uma dependência.")

    def finish_edit(self, saved: bool | None) -> None:
        if saved:
            self.changed = True
            self.load_details()

    def open_editor(self, kind: str, *, editing: bool = False) -> None:
        if self.details is None:
            return
        original = self.selected(kind) if editing else None
        if editing and original is None:
            return
        if isinstance(original, TaskComment) and original.author_id != self.details.author_id:
            self.show_message("Somente o autor pode editar este comentário.", error=True)
            return
        if kind == "label" and not original and not self.details.available_labels:
            self.show_message("Cadastre uma label ou atualize: todas as labels disponíveis já estão associadas.")
            return
        if kind == "dependency" and not any(task.id != self.task_id for task in self.details.project_tasks):
            self.show_message("Crie outra tarefa neste projeto para registrar uma dependência.")
            return
        self.app.push_screen(RelationEditor(self.service, self.details, kind, original), self.finish_edit)

    def remove_relation(self, kind: str) -> None:
        original = self.selected(kind)
        if original is None:
            return
        if isinstance(original, TaskComment) and original.author_id != self.details.author_id:
            self.show_message("Somente o autor pode excluir este comentário.", error=True)
            return
        descriptions = {
            "comment": "O comentário selecionado será excluído permanentemente.",
            "label": "Somente a associação será removida. A label permanece cadastrada e a tarefa será preservada.",
            "dependency": "Somente esta relação será removida. As duas tarefas serão preservadas.",
        }

        def finish(confirmed: bool | None) -> None:
            if not confirmed:
                return
            try:
                if kind == "comment":
                    self.service.delete_comment(self.task_id, original.id)
                elif kind == "label":
                    self.service.delete_label(self.task_id, original.id)
                else:
                    self.service.delete_dependency(self.task_id, original)
            except DETAIL_ERRORS as exc:
                self.show_message(str(exc), error=True)
                return
            self.finish_edit(True)

        self.app.push_screen(CatalogConfirm("Confirmar remoção", descriptions[kind]), finish)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        action = event.button.id
        if action == "task-details-close":
            self.action_close()
        elif action == "similar-search":
            self.search_similar()
        elif action == "similar-open":
            self.open_similar()
        elif action == "embedding-generate":
            self.generate_embedding()
        elif action == "embedding-delete":
            self.remove_embedding()
        elif action == "embedding-refresh":
            self.load_embedding()
        elif action == "task-details-refresh":
            self.load_details()
        elif action and "-" in action:
            kind, operation = action.split("-", 1)
            if kind in {"comment", "label", "dependency"}:
                if operation == "delete":
                    self.remove_relation(kind)
                else:
                    self.open_editor(kind, editing=operation == "edit")

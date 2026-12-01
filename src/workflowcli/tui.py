from __future__ import annotations

import psycopg
import unicodedata
from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widgets import Button, DataTable, Footer, Input, Select, Static, TabbedContent, TabPane

from .context import ProjectContext
from .dates import format_date
from .models.task import Task
from .services.task_service import TaskService
from .settings_ui import SettingsPanel
from .projects_ui import ProjectsPanel
from .ui import ACCENT, BASE_CSS, MUTED, configure_theme, labels_text
from .services.participant_service import ParticipantService
from .team_ui import TeamPanel
from .catalog_ui import CatalogPanel
from .services.catalog_service import CatalogService
from .services.task_details_service import TaskDetailsService
from .task_details_ui import TaskDetailsScreen
from .task_editor_ui import ConfirmDelete, TaskEditor
from .reports_ui import ReportsPanel
from .services.report_service import ReportService
from .admin_ui import AdminPanel
from .services.admin_service import AdminService
from .services.project_service import ProjectService

class TaskApp(App[None]):
    TITLE = "workflowCLI"
    ENABLE_COMMAND_PALETTE = False
    CSS = BASE_CSS + """
    #topbar { height: 3; margin-bottom: 1; padding: 0 2; background: $surface; align-vertical: middle; }
    #brand { width: 25; color: $primary; text-style: bold; content-align: left middle; height: 3; }
    #project-name { width: 1fr; content-align: right middle; color: $foreground; height: 3; }
    #main-tabs { height: 1fr; }
    #main-tabs > ContentSwitcher { height: 1fr; }
    #main-tabs TabPane { padding: 0; }
    #workspace { height: 1fr; }
    #sidebar { width: 25; padding: 2; background: $surface; border-right: solid $panel; }
    #sidebar-title { height: 2; }
    #overview { height: 5; margin-bottom: 1; }
    #sidebar Button { width: 100%; min-width: 0; height: 3; background: transparent; content-align: left middle; color: $text-muted; }
    #sidebar Button.active { background: $primary 15%; color: $primary; text-style: bold; }
    #sidebar-note { height: 1fr; content-align: left bottom; color: $text-muted; }
    #content { width: 1fr; padding: 1 3 0 3; }
    #page-header { height: 3; margin-bottom: 1; align-vertical: middle; }
    #page-title { width: 1fr; text-style: bold; height: 3; content-align: left middle; }
    #new-task { min-width: 18; }
    #advance-status { min-width: 17; }
    #search { margin-bottom: 1; }
    #list-caption { height: 1; color: $text-muted; margin-bottom: 1; }
    #table-area { height: 1fr; min-height: 4; }
    #tasks { height: 1fr; background: $background; border: none; }
    #tasks > .datatable--header { background: $surface; color: $foreground; text-style: none; }
    #tasks > .datatable--cursor { background: $primary 20%; color: $foreground; }
    #tasks > .datatable--odd-row { background: $surface; }
    #empty { height: 1fr; content-align: center middle; color: $text-muted; text-align: center; }
    #details { height: 8; border-top: solid $panel; padding-top: 1; margin-top: 1; }
    #detail-title { text-style: bold; height: 1; }
    #detail-meta { height: 1; color: $text-muted; }
    #detail-description { height: 2; color: $foreground; }
    #detail-labels { height: 1; }
    #message { height: 2; padding-top: 1; color: $text-muted; }
    #message.error { color: $error; }
    #message.success { color: $primary; }
    .narrow #sidebar { display: none; }
    .narrow #content { padding: 1; }
    .narrow #brand { width: 20; }
    .narrow #advance-status { display: none; }
    .short #details { display: none; }
    """
    BINDINGS = [
        Binding("f2", "settings", "Configurações"),
        Binding("f3", "reports", "Relatórios"),
        Binding("f4", "administration", "Banco"),
        Binding("f1", "tasks", "Tarefas", show=False),
        Binding("n", "new_task", "Nova tarefa"),
        Binding("ctrl+n", "new_task", "Nova tarefa", show=False),
        Binding("e", "edit_task", "Editar"),
        Binding("s", "advance_status", "Avançar status"),
        Binding("v", "task_details", "Detalhes"),
        Binding("d", "delete_task", "Excluir"),
        Binding("slash", "search", "Buscar"),
        Binding("f", "cycle_filter", "Filtrar", show=False),
        Binding("ctrl+r", "refresh_tasks", "Atualizar"),
        Binding("escape", "clear_search", "Limpar busca", show=False),
        Binding("q", "quit", "Sair"),
    ]

    def __init__(
        self,
        connection: psycopg.Connection,
        context: ProjectContext,
        project_name: str | None = None,
    ) -> None:
        super().__init__()
        self.connection = connection
        self.context = context
        configure_theme(self)
        self.service = TaskService(connection, context)
        self.project_name = project_name or f"Projeto {context.project_id}"
        self.tasks: list[Task] = []
        self.visible_tasks: list[Task] = []
        self.active_filter = "all"
        self.load_failed = False
        self.participant_service = ParticipantService(
            connection, context
        )
        self.catalog_service = CatalogService(connection, context)
        self.details_service = TaskDetailsService(connection, context)
        self.report_service = ReportService(connection, context)
        self.admin_service = AdminService(connection)

    def compose(self) -> ComposeResult:
        with Horizontal(id="topbar"):
            yield Static("◆ workflowCLI", id="brand", markup=False)
            yield Static(self.project_name, id="project-name", markup=False)
        with TabbedContent(initial="tasks-tab", id="main-tabs"):
            with TabPane("Tarefas", id="tasks-tab"):
                with Horizontal(id="workspace"):
                    with Vertical(id="sidebar"):
                        yield Static("VISÃO GERAL", id="sidebar-title", classes="eyebrow")
                        yield Static("", id="overview")
                        yield Button("Todas as tarefas", id="filter-all", classes="active")
                        yield Button("Pendentes", id="filter-pending")
                        yield Button("Em andamento", id="filter-progress")
                        yield Button("Concluídas", id="filter-done")
                        yield Button("Minhas tarefas", id="filter-mine")
                    with Vertical(id="content"):
                        with Horizontal(id="page-header"):
                            yield Static("Suas tarefas", id="page-title", markup=False)
                            yield Button("Detalhes", id="view-task")
                            yield Button("Avançar status", id="advance-status")
                            yield Button("+ Nova tarefa", id="new-task", variant="primary")
                        yield Input(
                            placeholder="Buscar por ID, título, descrição, status, responsável, categoria ou label…",
                            id="search",
                        )
                        yield Static("", id="list-caption", markup=False)
                        with Vertical(id="table-area"):
                            yield DataTable(id="tasks", cursor_type="row", zebra_stripes=True, show_row_labels=False,
                                            cursor_foreground_priority="renderable")
                            yield Static("", id="empty", classes="hidden", markup=False)
                        with Vertical(id="details"):
                            yield Static("Selecione uma tarefa", id="detail-title", markup=False)
                            yield Static("Enter ou [e] para editar", id="detail-meta", markup=False)
                            yield Static("O contexto da tarefa aparece aqui.", id="detail-description", markup=False)
                            yield Static("", id="detail-labels")
                        yield Static("", id="message", markup=False)
            with TabPane("Projetos", id="projects-tab"):
                yield ProjectsPanel(ProjectService(self.connection), self.context)
            with TabPane("Equipe", id="team-tab"):
                yield TeamPanel(self.participant_service)
            with TabPane("Cadastros", id="catalog-tab"):
                yield CatalogPanel(self.catalog_service)
            with TabPane("Relatórios", id="reports-tab"):
                yield ReportsPanel(self.report_service)
            with TabPane("Configurações", id="settings-tab"):
                yield SettingsPanel(self.admin_service, self.context)
        yield Footer()

    def on_mount(self) -> None:
        self.theme_changed_signal.subscribe(self, self.on_theme_changed)
        self.apply_size(self.size.width, self.size.height)
        table = self.query_one("#tasks", DataTable)
        self.configure_columns(table, self.size.width)
        self.refresh_tasks()
        table.focus()

    def on_theme_changed(self, theme: Theme) -> None:
        if self.query("#tasks"):
            self.update_overview()
            self.render_tasks()

    def configure_columns(self, table: DataTable, width: int) -> None:
        table.clear(columns=True)
        labels_width = max([12, *(labels_text(task.labels).cell_len for task in self.tasks)])
        table.add_column("#", width=5)
        table.add_column("Tarefa", width=max(18, width - (83 if width >= 95 else 54) - labels_width - 2))
        table.add_column("Status", width=15)
        table.add_column("Prioridade", width=10)
        table.add_column("Prazo", width=10)
        table.add_column("Labels", width=labels_width)

    def apply_size(self, width: int, height: int) -> None:
        self.set_class(width < 95, "narrow")
        self.set_class(height < 30, "short")

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        task_actions = {"new_task", "edit_task", "delete_task", "task_details", "advance_status",
                        "search", "clear_search", "refresh_tasks", "cycle_filter"}
        if self.screen_stack and isinstance(self.screen, ModalScreen):
            if action in task_actions | {"settings", "tasks", "reports", "administration", "quit"}:
                return False
        tabs = self.query("#main-tabs")
        if action in task_actions and tabs and tabs.first(TabbedContent).active != "tasks-tab":
            return False
        return super().check_action(action, parameters)

    def action_settings(self) -> None:
        self.query_one("#main-tabs", TabbedContent).active = "settings-tab"
        self.query_one("#settings-sections", TabbedContent).active = "appearance-tab"

    def action_tasks(self) -> None:
        self.query_one("#main-tabs", TabbedContent).active = "tasks-tab"

    def action_reports(self) -> None:
        self.query_one("#main-tabs", TabbedContent).active = "reports-tab"

    def action_administration(self) -> None:
        self.query_one("#main-tabs", TabbedContent).active = "settings-tab"
        self.query_one("#settings-sections", TabbedContent).active = "admin-tab"

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        if (event.tabbed_content.id != "main-tabs"
                or event.pane.id != event.tabbed_content.active
                or isinstance(self.screen, ModalScreen)):
            return
        if event.pane.id == "settings-tab":
            self.call_after_refresh(self.query_one(SettingsPanel).focus_section)
        elif event.pane.id == "projects-tab":
            self.query_one(ProjectsPanel).load_projects()
            self.query_one("#projects-table", DataTable).focus()
        elif event.pane.id == "team-tab":
            self.query_one("#team-table", DataTable).focus()
        elif event.pane.id == "catalog-tab":
            self.query_one("#catalog-kind", Select).focus()
        elif event.pane.id == "reports-tab":
            self.query_one(ReportsPanel).load_report()
            self.query_one("#report-kind", Select).focus()
        else:
            self.query_one("#tasks", DataTable).focus()

    def on_resize(self, event: events.Resize) -> None:
        self.apply_size(event.size.width, event.size.height)
        tables = self.query("#tasks")
        if tables:
            table = tables.first(DataTable)
            if table.columns:
                selected = self.selected_task()
                self.configure_columns(table, event.size.width)
                self.render_tasks()
                if selected:
                    for index, task in enumerate(self.visible_tasks):
                        if task.id == selected.id:
                            table.move_cursor(row=index)
                            break

    def refresh_tasks(self) -> None:
        try:
            tasks = self.service.list_tasks()
        except Exception as exc:
            self.load_failed = True
            self.show_message(f"Não foi possível atualizar: {exc}", "error")
            if not self.tasks:
                self.query_one("#tasks").add_class("hidden")
                self.query_one("#empty").remove_class("hidden")
                self.query_one("#empty", Static).update("Não foi possível carregar as tarefas.\n\nCtrl+R para tentar novamente.")
            return
        self.load_failed = False
        self.tasks = tasks
        self.update_overview()
        self.render_tasks()
        self.show_message("Lista atualizada. Enter edita · v abre os detalhes da tarefa.")

    def update_overview(self) -> None:
        accent = self.current_theme.primary or ACCENT
        muted = self.current_theme.foreground or MUTED
        done = sum(task.status_stage == "done" for task in self.tasks)
        total = len(self.tasks)
        progress = round(done / total * 12) if total else 0
        text = Text(f"{total:02d} tarefas\n", style="bold")
        text.append(f"{done:02d} concluídas\n\n", style=muted)
        text.append("━" * progress, style=accent)
        text.append("━" * (12 - progress), style="dim")
        self.query_one("#overview", Static).update(text)
        names = {"all": "Todas", "pending": "Pendentes", "progress": "Em andamento",
                 "done": "Concluídas", "mine": "Minhas tarefas"}
        for key, label in names.items():
            if key == "all":
                count = total
            elif key == "mine":
                count = sum(t.assigned_to_current_user for t in self.tasks)
            else:
                count = sum(t.status_stage == key for t in self.tasks)
            self.query_one(f"#filter-{key}", Button).label = f"{label}  {count:02d}"

    def selected_task(self) -> Task | None:
        table = self.query_one("#tasks", DataTable)
        if not table.row_count:
            return None
        row = table.get_row_at(table.cursor_row)
        return next((task for task in self.visible_tasks if task.id == int(str(row[0]))), None)

    def render_tasks(self) -> None:
        selected = self.selected_task()
        query = self.normalize_search(self.query_one("#search", Input).value)
        terms = query.split()
        self.visible_tasks = [
            task for task in self.tasks
            if (self.active_filter == "all"
                or (self.active_filter == "mine" and task.assigned_to_current_user)
                or task.status_stage == self.active_filter)
            and all(term in self.task_search_text(task) for term in terms)
        ]
        table = self.query_one("#tasks", DataTable)
        self.configure_columns(table, self.size.width)
        theme = self.current_theme
        status_colors = {"pending": theme.warning or "yellow", "progress": theme.accent or theme.primary,
                         "done": theme.success or theme.primary}
        for task in self.visible_tasks:
            table.add_row(
                str(task.id), Text(task.title),
                Text(f"● {task.status_name}", style=status_colors.get(task.status_stage) or "dim"),
                Text(task.priority_name, style=(theme.error or "red") if task.priority_name == "alta"
                     else theme.variables.get("task-priority-color", "dim")),
                format_date(task.due_date) or "—", labels_text(task.labels), key=str(task.id),
            )
        empty = not self.visible_tasks
        table.set_class(empty, "hidden")
        self.query_one("#empty").set_class(not empty, "hidden")
        self.query_one("#empty", Static).update(
            "Seu projeto começa com uma tarefa.\n\nPressione [n] ou clique em + Nova tarefa."
            if not self.tasks else "Nenhuma tarefa por aqui.\n\nExperimente outra busca ou outro filtro."
        )
        labels = {"all": "Todas as tarefas", "pending": "Pendentes", "progress": "Em andamento",
                  "done": "Concluídas", "mine": "Minhas tarefas"}
        self.query_one("#page-title", Static).update(labels[self.active_filter])
        self.query_one("#list-caption", Static).update(f"{len(self.visible_tasks)} de {len(self.tasks)} tarefas  ·  [f] filtrar  ·  [v] detalhes")
        for key in labels:
            self.query_one(f"#filter-{key}").set_class(key == self.active_filter, "active")
        if selected:
            for index, task in enumerate(self.visible_tasks):
                if task.id == selected.id:
                    table.move_cursor(row=index)
                    break
        self.show_details(self.selected_task())

    @staticmethod
    def normalize_search(value: str) -> str:
        normalized = unicodedata.normalize("NFKD", value.casefold())
        return "".join(character for character in normalized if not unicodedata.combining(character)).strip()

    @classmethod
    def task_search_text(cls, task: Task) -> str:
        return cls.normalize_search(" ".join((
            str(task.id), f"#{task.id}", task.title, task.description or "",
            task.status_name, task.status_stage, task.priority_name,
            task.responsible_name or "", task.category_name or "", task.checkpoint_name or "",
            *(label.name for label in task.labels),
        )))

    def show_details(self, task: Task | None) -> None:
        label_summary = Text("Labels: ")
        label_summary.append_text(labels_text(task.labels if task else ()))
        self.query_one("#detail-labels", Static).update(label_summary)
        self.query_one("#detail-title", Static).update(f"#{task.id}  {task.title}" if task else "Selecione uma tarefa")
        self.query_one("#detail-meta", Static).update(
            f"{task.status_name}  ·  prioridade {task.priority_name}  ·  {task.responsible_name or 'Sem responsável'}"
            if task else "Enter/e para editar · v para detalhes"
        )
        self.query_one("#detail-description", Static).update(
            (f"{task.category_name or 'Sem categoria'} · {task.checkpoint_name or 'Sem checkpoint'}\n"
             f"{task.description or 'Sem descrição. Adicione contexto ao editar a tarefa.'}")
            if task else "O contexto da tarefa aparece aqui."
        )

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if event.data_table.id != "tasks":
            return
        self.show_details(self.selected_task())

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        if event.data_table.id != "tasks":
            return
        self.action_edit_task()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "search":
            self.render_tasks()

    def action_search(self) -> None:
        self.query_one("#search", Input).focus()

    def action_clear_search(self) -> None:
        self.query_one("#search", Input).value = ""
        self.query_one("#tasks", DataTable).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "search":
            self.query_one("#tasks", DataTable).focus()

    def action_refresh_tasks(self) -> None:
        self.refresh_tasks()

    def action_cycle_filter(self) -> None:
        filters = ("all", "pending", "progress", "done", "mine")
        self.active_filter = filters[(filters.index(self.active_filter) + 1) % len(filters)]
        self.render_tasks()

    def action_advance_status(self) -> None:
        task = self.selected_task()
        if task is None:
            self.show_message("Selecione uma tarefa para alterar o status.")
            return
        try:
            statuses, _ = self.service.task_choices()
            identifiers = [identifier for _, identifier in statuses]
            if len(identifiers) < 2:
                raise ValueError("Cadastre pelo menos dois status para poder alternar.")
            current = identifiers.index(task.status_id)
            next_status = identifiers[(current + 1) % len(identifiers)]
            self.service.change_status(task.id, next_status)
        except ValueError as exc:
            self.show_message(str(exc), "error")
            return
        except Exception as exc:
            self.show_message(f"Não foi possível alterar o status: {exc}", "error")
            return
        self.refresh_tasks()
        if not self.load_failed:
            self.show_message("Status da tarefa atualizado.", "success")

    def open_editor(self, task: Task | None = None) -> None:
        try:
            statuses, priorities = self.service.task_choices()
            members = self.participant_service.list_project_members()
            categories = [(row["nome"], row["id_categoria"]) for row in self.catalog_service.list_records("categoria")]
            checkpoints = [(row["nome"], row["id_checkpoint"]) for row in self.catalog_service.list_records("checkpoint")]
            if not statuses or not priorities:
                raise ValueError("Cadastre status e prioridades no projeto antes de criar tarefas.")
        except Exception as exc:
            self.show_message(f"Não foi possível abrir o formulário: {exc}", "error")
            return
        self.push_screen(TaskEditor(self.service, statuses, priorities, task, members=members,
                                    categories=categories, checkpoints=checkpoints), self.finish_edit)

    def action_new_task(self) -> None:
        self.open_editor()

    def action_task_details(self) -> None:
        task = self.selected_task()
        if task is None:
            self.show_message("Selecione uma tarefa para consultar os detalhes.")
            return
        self.push_screen(TaskDetailsScreen(self.details_service, task.id), self.finish_details)

    def finish_details(self, changed: bool | None) -> None:
        if changed:
            self.refresh_tasks()
            if not self.load_failed:
                self.show_message("Detalhes da tarefa atualizados.", "success")

    def action_edit_task(self) -> None:
        task = self.selected_task()
        if task is None:
            self.show_message("Selecione uma tarefa para editar.")
            return
        self.open_editor(task)

    def finish_edit(self, saved: bool | None) -> None:
        if saved:
            self.refresh_tasks()
            if not self.load_failed:
                self.show_message("Tarefa salva.", "success")

    def action_delete_task(self) -> None:
        task = self.selected_task()
        if task is None:
            self.show_message("Selecione uma tarefa para excluir.")
            return
        self.push_screen(ConfirmDelete(task), lambda confirmed: self.finish_delete(confirmed, task.id))

    def finish_delete(self, confirmed: bool | None, task_id: int) -> None:
        if not confirmed:
            return
        try:
            self.service.delete_task(task_id)
        except Exception as exc:
            self.show_message(f"Não foi possível excluir: {exc}", "error")
            return
        self.refresh_tasks()
        if not self.load_failed:
            self.show_message("Tarefa excluída.", "success")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "new-task":
            self.action_new_task()
        elif event.button.id == "view-task":
            self.action_task_details()
        elif event.button.id == "advance-status":
            self.action_advance_status()
        elif event.button.id and event.button.id.startswith("filter-"):
            self.active_filter = event.button.id.removeprefix("filter-")
            self.render_tasks()
            self.query_one("#tasks", DataTable).focus()

    def show_message(self, message: str, kind: str = "") -> None:
        widget = self.query_one("#message", Static)
        widget.update(message)
        widget.set_class(kind == "error", "error")
        widget.set_class(kind == "success", "success")

    def on_team_panel_changed(self, event: TeamPanel.Changed) -> None:
        event.stop()
        self.refresh_tasks()

    def on_catalog_panel_changed(self, event: CatalogPanel.Changed) -> None:
        event.stop()
        self.refresh_tasks()

    def on_projects_panel_selected(
            self, event: ProjectsPanel.Selected
    ) -> None:
        event.stop()

        candidate_service = TaskService(
            self.connection, event.context
        )

        try:
            tasks = candidate_service.list_tasks()
        except (psycopg.Error, PermissionError) as e:
            self.notify(
                f"Não foi possível abrir o projeto:  {e}",
                severity="error",
            )
            return

        self.query_one("#tasks", DataTable).clear()
        self.visible_tasks = []

        self.service = candidate_service
        self.context = event.context
        projects_panel = self.query_one(ProjectsPanel)
        projects_panel.context = event.context
        projects_panel.update_selection()
        self.query_one(AdminPanel).context = event.context
        self.participant_service = ParticipantService(
            self.connection, event.context
        )
        team_panel = self.query_one(TeamPanel)
        team_panel.service = self.participant_service
        team_panel.load_members()
        self.catalog_service = CatalogService(self.connection, event.context)
        self.details_service = TaskDetailsService(self.connection, event.context)
        self.report_service = ReportService(self.connection, event.context)
        reports_panel = self.query_one(ReportsPanel)
        reports_panel.service = self.report_service
        reports_panel.load_report()
        catalog_panel = self.query_one(CatalogPanel)
        catalog_panel.service = self.catalog_service
        catalog_panel.load_records()
        self.project_name = event.name
        self.tasks = tasks
        self.load_failed = False
        self.active_filter = "all"

        self.query_one("#project-name", Static).update(
            self.project_name
        )
        self.query_one("#search", Input).value = ""

        self.update_overview()
        self.render_tasks()
        self.action_tasks()
        self.show_message("Projeto selecionado.")

    def on_projects_panel_changed(self, event: ProjectsPanel.Changed) -> None:
        event.stop()
        if event.deleted:
            if event.project.context == self.context:
                self.exit()
                return
            self.query_one(AdminPanel).load_state()
        elif event.project.context == self.context:
            self.project_name = event.project.name
            self.query_one("#project-name", Static).update(self.project_name)

    def on_admin_panel_changed(self, event: AdminPanel.Changed) -> None:
        event.stop()
        if event.dropped:
            self.exit()
            return
        self.refresh_tasks()
        self.query_one(TeamPanel).load_members()
        self.query_one(CatalogPanel).load_records()
        self.query_one(ReportsPanel).load_report()
        self.query_one(ProjectsPanel).load_projects()

    def on_admin_panel_open(self, event: AdminPanel.Open) -> None:
        event.stop()
        name = self.connection.execute("SELECT nome FROM public.projeto WHERE id_projeto = %s", (event.context.project_id,)).fetchone()[0]
        self.on_projects_panel_selected(ProjectsPanel.Selected(event.context, name))

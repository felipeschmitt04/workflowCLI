import psycopg
from rich.cells import cell_len
from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, HorizontalScroll, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Footer, Input, Static

from .context import ProjectContext
from .services.admin_service import AdminService, DatabaseState
from .ui import BASE_CSS, configure_theme

ADMIN_ERRORS = (ValueError, RuntimeError, PermissionError, LookupError, OSError, psycopg.Error)


class ConfirmDatabaseDrop(ModalScreen[bool]):
    CSS = """
    ConfirmDatabaseDrop { align: center middle; background: #000000 65%; }
    #database-confirm { width: 76; max-width: 96%; height: 23; max-height: 95%; border: round $error; padding: 1 2; background: $surface; }
    #database-warning { height: auto; max-height: 2; color: $error; margin-bottom: 1; }
    #database-confirm-copy { height: 1fr; min-height: 3; }
    #database-confirm-actions { height: 3; align-horizontal: right; }
    #database-confirm-actions Button { margin-left: 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancelar")]

    def __init__(self, state: DatabaseState) -> None:
        super().__init__()
        self.state = state

    def compose(self) -> ComposeResult:
        with Vertical(id="database-confirm"):
            yield Static(f"Eliminar todas as tabelas de {self.state.database}", id="database-warning", markup=False)
            with VerticalScroll(id="database-confirm-copy"):
                yield Static(f"Serão removidos os dados de TODOS os {self.state.projects} projetos, os participantes e os vínculos. "
                             f"O inventário atual contém {len(self.state.tables)} tabelas do workflowCLI.\n"
                             "O banco PostgreSQL e a extensão pgvector permanecem. Marcadores locais deixam de ser válidos.\n\n"
                             f"Digite exatamente: {self.state.confirmation}", markup=False)
            yield Input(placeholder="Confirmação da remoção", id="database-confirm-text")
            with Horizontal(id="database-confirm-actions"):
                yield Button("Cancelar", id="database-confirm-cancel")
                yield Button("Eliminar tabelas", id="database-confirm-delete", variant="error", disabled=True)

    def on_mount(self) -> None:
        self.query_one("#database-confirm-cancel", Button).focus()

    def action_cancel(self) -> None:
        self.dismiss(False)

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()
        self.query_one("#database-confirm-delete", Button).disabled = event.value != self.state.confirmation

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.dismiss(event.button.id == "database-confirm-delete" and
                     self.query_one("#database-confirm-text", Input).value == self.state.confirmation)


class AdminPanel(VerticalScroll):
    DEFAULT_CSS = """
    AdminPanel { padding: 1 2; scrollbar-gutter: stable; }
    #admin-heading { height: 1; margin-bottom: 1; text-style: bold; color: $primary; }
    #admin-summary { height: auto; max-height: 2; margin-bottom: 1; color: $text-muted; }
    #admin-description { height: auto; color: $text-muted; margin-bottom: 1; }
    #admin-actions, #admin-footer { height: 3; }
    #admin-actions { margin-bottom: 1; }
    #admin-actions Button, #admin-footer Button { margin-right: 2; }
    #admin-actions Button:last-child, #admin-footer Button:last-child { margin-right: 0; }
    #admin-inventory { height: 1; margin-bottom: 1; color: $text-muted; }
    #admin-table { height: 1fr; min-height: 4; margin-bottom: 1; scrollbar-gutter: stable; }
    #admin-message { height: auto; min-height: 2; max-height: 3; margin-bottom: 1; color: $primary; }
    #admin-message.error { color: $error; }
    AdminPanel.compact { padding: 0 1; }
    AdminPanel.compact #admin-heading, AdminPanel.compact #admin-description { display: none; }
    AdminPanel.compact #admin-message { max-height: 2; }
    AdminPanel.tight #admin-summary { max-height: 1; }
    AdminPanel.tight #admin-message { min-height: 1; max-height: 1; }
    AdminPanel.tight #admin-inventory { display: none; }
    """

    class Changed(Message):
        def __init__(self, dropped: bool = False) -> None:
            super().__init__()
            self.dropped = dropped

    class Open(Message):
        def __init__(self, context: ProjectContext) -> None:
            super().__init__()
            self.context = context

    def __init__(self, service: AdminService, context: ProjectContext | None = None) -> None:
        super().__init__()
        self.service = service
        self.context = context
        self.state: DatabaseState | None = None

    def compose(self) -> ComposeResult:
        yield Static("ADMINISTRAÇÃO DO BANCO", id="admin-heading")
        yield Static("", id="admin-summary", markup=False)
        yield Static("Preparar cria/atualiza a estrutura. A demonstração insere o histórico fictício do desenvolvimento; "
                     "veja os resultados em Tarefas e Relatórios (F3).", id="admin-description", markup=False)
        with HorizontalScroll(id="admin-actions"):
            yield Button("Preparar estrutura", id="admin-setup", variant="primary")
            yield Button("Carregar demo", id="admin-seed")
            yield Button("Ver tarefas", id="admin-open", disabled=True)
        yield Static("Escolha uma ação. O inventário abaixo mostra a estrutura, não os registros.",
                     id="admin-message", markup=False)
        yield Static("INVENTÁRIO DE TABELAS", id="admin-inventory")
        yield DataTable(id="admin-table", cursor_type="none", zebra_stripes=True, show_row_labels=False)
        with HorizontalScroll(id="admin-footer"):
            yield Button("Atualizar inventário", id="admin-refresh")
            yield Button("Eliminar todas as tabelas", id="admin-drop", variant="error")

    def on_mount(self) -> None:
        self.set_class(self.size.height < 26, "compact")
        self.set_class(self.size.height < 15, "tight")
        tooltips = {
            "admin-setup": "Cria ou atualiza o catálogo e as tabelas dos projetos. Preserva os dados existentes.",
            "admin-seed": "Adiciona o histórico fictício de desenvolvimento e seus relacionamentos ao projeto indicado acima. Repetir não duplica tarefas.",
            "admin-open": "Abre as tarefas do projeto. Para os relatórios, pressione F3 na aplicação principal.",
            "admin-refresh": "Consulta novamente os nomes das tabelas. Não altera os dados do banco.",
            "admin-drop": "Remove os dados de TODOS os projetos e o catálogo central. Exige confirmação digitada e permissão de administração.",
        }
        for name, tooltip in tooltips.items():
            self.query_one(f"#{name}", Button).tooltip = tooltip
        self.load_state()

    def on_resize(self, event: events.Resize) -> None:
        self.set_class(event.size.height < 26, "compact")
        self.set_class(event.size.height < 15, "tight")

    def show_message(self, text: str, error: bool = False) -> None:
        message = self.query_one("#admin-message", Static)
        message.update(text)
        message.set_class(error, "error")
        self.notify(text, title="Banco", severity="error" if error else "information", timeout=8)

    def load_state(self) -> bool:
        self.state = None
        table = self.query_one("#admin-table", DataTable)
        table.clear(columns=True)
        try:
            self.state = self.service.state()
            for index, (key, title) in enumerate((("schema", "Schema"), ("table", "Tabela"))):
                width = max([cell_len(title), *(cell_len(row[index]) for row in self.state.tables)])
                table.add_column(title, key=key, width=width)
            for schema, name in self.state.tables:
                table.add_row(Text(schema), Text(name))
            target = f"Demo: {self.context.schema}" if self.context else "Demo: projeto separado"
            self.query_one("#admin-summary", Static).update(
                f"Banco: {self.state.database} · {self.state.projects} projetos · {len(self.state.tables)} tabelas · {target}"
                + ("" if self.state.can_manage else " · Sem permissão de administração"))
        except ADMIN_ERRORS as exc:
            self.query_one("#admin-summary", Static).update("Não foi possível consultar o inventário do banco.")
            self.show_message(str(exc), True)
        allowed = self.state is not None and self.state.can_manage
        for name in ("admin-setup", "admin-seed", "admin-drop"):
            self.query_one(f"#{name}", Button).disabled = not allowed
        self.query_one("#admin-drop", Button).disabled = not allowed or not self.state.tables
        self.query_one("#admin-open", Button).disabled = self.context is None
        return self.state is not None

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        event.stop()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        event.stop()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        action = event.button.id
        try:
            if action == "admin-refresh":
                if self.load_state() and self.state is not None:
                    self.show_message(f"Inventário atualizado: {len(self.state.tables)} tabelas. Esta consulta não altera os dados.")
            elif action == "admin-open" and self.context:
                self.post_message(self.Open(self.context))
            elif action == "admin-setup":
                before = set(self.state.tables) if self.state else set()
                prepared = self.service.setup()
                added = len(set(prepared.tables) - before)
                if self.load_state():
                    self.show_message(f"Estrutura preparada: {added} novas tabelas. Tabelas existentes atualizadas; registros preservados.")
                self.post_message(self.Changed())
            elif action == "admin-seed":
                self.context, added = self.service.seed(self.context)
                if self.load_state():
                    result = f"{added} tarefas adicionadas" if added else "nenhuma tarefa nova; o histórico já estava carregado"
                    self.show_message(f"Demo em {self.context.schema}: {result}. Use Ver tarefas ou F3 para os relatórios.")
                self.post_message(self.Changed())
            elif action == "admin-drop":
                self.load_state()
                if self.state and self.state.tables:
                    self.app.push_screen(ConfirmDatabaseDrop(self.state), self.finish_drop)
        except ADMIN_ERRORS as exc:
            self.show_message(str(exc), True)

    def finish_drop(self, confirmed: bool | None) -> None:
        if not confirmed or not self.state:
            return
        try:
            count = self.service.drop_all(self.state.confirmation)
        except ADMIN_ERRORS as exc:
            self.show_message(str(exc), True)
            return
        self.context = None
        if self.load_state():
            self.show_message(f"{count} tabelas removidas. Prepare a estrutura para começar novamente; marcadores antigos precisam ser recriados.")
        self.post_message(self.Changed(dropped=True))


class AdminApp(App[ProjectContext | None]):
    TITLE = "Administração · workflowCLI"
    ENABLE_COMMAND_PALETTE = False
    CSS = BASE_CSS
    BINDINGS = [Binding("escape", "quit", "Voltar"), Binding("q", "quit", "Sair")]

    def __init__(self, service: AdminService, context: ProjectContext | None = None) -> None:
        super().__init__()
        configure_theme(self)
        self.service, self.context = service, context

    def compose(self) -> ComposeResult:
        yield AdminPanel(self.service, self.context)
        yield Footer()

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if isinstance(self.screen, ModalScreen) and action == "quit":
            return False
        return super().check_action(action, parameters)

    def on_admin_panel_open(self, event: AdminPanel.Open) -> None:
        event.stop()
        self.exit(event.context)

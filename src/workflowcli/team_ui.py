"""Participant catalog and project memberships are separate operations."""
import psycopg
from rich.text import Text
from textual.app import ComposeResult
from textual import events
from textual.binding import Binding
from textual.containers import Horizontal, HorizontalScroll, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Input, Label, Select, Static

from .services.participant_service import ParticipantService, ROLES
from .ui import set_table_columns


class TeamDialog(ModalScreen[bool]):
    CSS = """
    TeamDialog { align: center middle; background: #000000 65%; }
    .team-dialog { width: 70; max-width: 96%; height: auto; max-height: 95%; padding: 1 2; border: round $primary; background: $surface; }
    .team-dialog-title { height: auto; text-style: bold; color: $primary; margin-bottom: 1; }
    .team-dialog-copy { height: auto; color: $text-muted; }
    ParticipantEditor .team-dialog { height: 34; }
    MembershipEditor .team-dialog { height: 26; }
    .team-dialog-fields { height: 1fr; min-height: 4; }
    .team-dialog .actions { height: 3; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancelar"), Binding("ctrl+s", "save", "Salvar", priority=True)]

    def action_cancel(self) -> None:
        self.dismiss(False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "team-dialog-save":
            self.action_save()
        else:
            self.action_cancel()

    def action_save(self) -> None:
        raise NotImplementedError

    def show_error(self, exc: Exception) -> None:
        self.query_one("#team-dialog-error", Static).update(str(exc))

    def actions(self) -> ComposeResult:
        yield Static("", id="team-dialog-error", classes="form-error", markup=False)
        with Horizontal(classes="actions"):
            yield Button("Cancelar", id="team-dialog-cancel")
            yield Button("Salvar", id="team-dialog-save", variant="primary")


class ParticipantEditor(TeamDialog):
    def __init__(self, service: ParticipantService, participant: tuple[int, str, str, str] | None = None) -> None:
        super().__init__()
        self.service = service
        self.participant = participant

    def compose(self) -> ComposeResult:
        editing = self.participant is not None
        _, name, email, username = self.participant or (0, "", "", "")
        with Vertical(classes="team-dialog"):
            yield Static("Editar participante" if editing else "Cadastrar e adicionar à equipe", classes="team-dialog-title")
            yield Static(
                "Cadastro global: alterações de nome e contato aparecem em todos os projetos."
                if editing else "O cadastro e o vínculo com este projeto serão salvos juntos. Para uma pessoa já cadastrada, use Vincular.",
                classes="team-dialog-copy",
            )
            with VerticalScroll(classes="team-dialog-fields"):
                yield Label("Nome")
                yield Input(name, id="participant-name", max_length=100)
                yield Label("E-mail")
                yield Input(email, id="participant-email", max_length=100)
                yield Label("Nome de usuário")
                yield Input(username, id="participant-username", max_length=50)
                if not editing:
                    yield Label("Papel neste projeto")
                    yield Select(ROLES, value="desenvolvedor", allow_blank=False, id="member-role")
            yield from self.actions()

    def on_mount(self) -> None:
        self.query_one("#participant-name", Input).focus()

    def action_save(self) -> None:
        values = {
            "name": self.query_one("#participant-name", Input).value,
            "email": self.query_one("#participant-email", Input).value,
            "username": self.query_one("#participant-username", Input).value,
        }
        try:
            if self.participant:
                self.service.update_participant(self.participant[0], **values)
            else:
                self.service.create_member(**values, role=str(self.query_one("#member-role", Select).value))
        except (ValueError, LookupError, PermissionError, psycopg.Error) as exc:
            self.show_error(exc)
            return
        self.dismiss(True)


class MembershipEditor(TeamDialog):
    def __init__(self, service: ParticipantService, *, available: list[tuple[int, str, str, str]] | None = None,
                 member: tuple[int, str, str, str] | None = None) -> None:
        super().__init__()
        self.service = service
        self.available = available or []
        self.member = member

    def compose(self) -> ComposeResult:
        with Vertical(classes="team-dialog"):
            yield Static("Alterar papel" if self.member else "Vincular participante existente", classes="team-dialog-title")
            with VerticalScroll(classes="team-dialog-fields"):
                if self.member:
                    yield Static(f"#{self.member[0]} · {self.member[1]}", markup=False)
                else:
                    yield Label("Participante do catálogo global")
                    yield Select(
                        [(f"{name} · {username} · {email}", pid) for pid, name, email, username in self.available],
                        allow_blank=False, id="member-participant",
                    )
                yield Label("Papel neste projeto")
                role = self.member[3] if self.member and self.member[3] in {v for _, v in ROLES} else "desenvolvedor"
                yield Select(ROLES, value=role, allow_blank=False, id="member-role")
                yield Static("O papel descreve a atuação no projeto; esta versão local não diferencia permissões por papel.", classes="team-dialog-copy")
            yield from self.actions()

    def action_save(self) -> None:
        role = str(self.query_one("#member-role", Select).value)
        try:
            if self.member:
                self.service.update_role(self.member[0], role)
            else:
                participant_id = self.query_one("#member-participant", Select).value
                if not isinstance(participant_id, int):
                    raise ValueError("Selecione um participante.")
                self.service.add_member(participant_id, role)
        except (ValueError, LookupError, PermissionError, psycopg.Error) as exc:
            self.show_error(exc)
            return
        self.dismiss(True)


class ConfirmParticipantRemoval(TeamDialog):
    BINDINGS = [Binding("escape", "cancel", "Cancelar"), Binding("ctrl+s", "noop", show=False)]

    def action_noop(self) -> None:
        pass

    def __init__(self, name: str, *, global_delete: bool) -> None:
        super().__init__()
        self.participant_name = name
        self.global_delete = global_delete

    def compose(self) -> ComposeResult:
        with Vertical(classes="team-dialog"):
            yield Static("Excluir cadastro global?" if self.global_delete else "Remover da equipe?", classes="team-dialog-title")
            yield Static(self.participant_name, markup=False)
            yield Static(
                "O cadastro será excluído permanentemente. A operação só é permitida sem vínculos com projetos."
                if self.global_delete else
                "Somente o vínculo com este projeto será removido. O cadastro global permanece. Tarefas e comentários associados podem impedir esta operação.",
                classes="team-dialog-copy",
            )
            with Horizontal(classes="actions"):
                yield Button("Cancelar", id="team-dialog-cancel")
                yield Button("Excluir cadastro" if self.global_delete else "Remover vínculo", id="team-dialog-save", variant="error")

    def on_mount(self) -> None:
        self.query_one("#team-dialog-cancel", Button).focus()

    def action_save(self) -> None:
        self.dismiss(True)


class TeamPanel(Vertical):
    DEFAULT_CSS = """
    TeamPanel { padding: 1 2; }
    #team-heading { height: 2; text-style: bold; color: $primary; }
    #team-scope { height: 3; }
    .team-toolbar { height: 4; }
    .team-toolbar Button { margin-right: 1; min-width: 12; }
    #team-table { height: 1fr; min-height: 4; }
    #team-message { height: auto; min-height: 2; margin-top: 1; }
    #team-message.error { color: $error; }
    #team-hint { height: auto; color: $text-muted; margin-bottom: 1; }
    TeamPanel.compact { padding: 0 1; }
    TeamPanel.compact #team-heading { height: 1; }
    TeamPanel.compact #team-hint { display: none; }
    TeamPanel.compact .team-toolbar { height: 3; }
    """

    class Changed(Message):
        pass

    def __init__(self, service: ParticipantService) -> None:
        super().__init__()
        self.service = service
        self.rows: dict[int, tuple[int, str, str, str]] = {}

    def compose(self) -> ComposeResult:
        yield Static("Equipe e participantes", id="team-heading")
        yield Select([("Equipe deste projeto", "members"), ("Catálogo global de participantes", "catalog")],
                     value="members", allow_blank=False, id="team-scope")
        yield Static("Cadastrar cria uma pessoa e a vincula ao projeto. Vincular reutiliza um cadastro existente.", id="team-hint")
        with HorizontalScroll(classes="team-toolbar"):
            yield Button("+ Cadastrar", id="team-create", variant="primary")
            yield Button("Vincular", id="team-link")
            yield Button("Editar cadastro", id="team-edit")
            yield Button("Alterar papel", id="team-role")
        with HorizontalScroll(classes="team-toolbar"):
            yield Button("Remover vínculo", id="team-unlink")
            yield Button("Excluir cadastro", id="team-delete", variant="error")
            yield Button("Atualizar", id="team-refresh")
        yield DataTable(id="team-table", cursor_type="row", zebra_stripes=True, show_row_labels=False)
        yield Static("", id="team-message", markup=False)

    @property
    def catalog(self) -> bool:
        return self.query_one("#team-scope", Select).value == "catalog"

    def on_mount(self) -> None:
        self.set_class(self.size.height < 25, "compact")
        self.load_members()

    def on_resize(self, event: events.Resize) -> None:
        self.set_class(event.size.height < 25, "compact")

    def show_message(self, text: str, *, error: bool = False) -> None:
        message = self.query_one("#team-message", Static)
        message.update(text)
        message.set_class(error, "error")

    def load_members(self) -> None:
        table = self.query_one("#team-table", DataTable)
        selected = self.selected_row()
        self.rows = {}
        headers = ("ID", "Nome", "E-mail", "Usuário" if self.catalog else "Papel")
        set_table_columns(table, headers, [])
        try:
            members = self.service.list_catalog() if self.catalog else self.service.list_project_members()
        except (psycopg.Error, PermissionError, ValueError) as exc:
            self.show_message(f"Não foi possível carregar: {exc}", error=True)
            self.update_actions()
            return
        values = [(str(pid), Text(name), Text(email), Text(last)) for pid, name, email, last in members]
        set_table_columns(table, headers, values)
        for index, (participant_id, name, email, last) in enumerate(members):
            self.rows[participant_id] = (participant_id, name, email, last)
            table.add_row(*values[index], key=str(participant_id))
            if selected and selected[0] == participant_id:
                table.move_cursor(row=index)
        self.show_message(
            f"{len(members)} participantes no catálogo global." if self.catalog else
            f"{len(members)} membros neste projeto." if members else "Nenhum membro associado. Cadastre ou vincule um participante."
        )
        self.update_actions()

    def selected_row(self) -> tuple[int, str, str, str] | None:
        table = self.query_one("#team-table", DataTable)
        if not table.row_count:
            return None
        row = min(max(0, table.cursor_row), table.row_count - 1)
        return self.rows.get(int(str(table.get_row_at(row)[0])))

    def update_actions(self) -> None:
        selected = self.selected_row() is not None
        for button in ("edit", "delete"):
            self.query_one(f"#team-{button}", Button).disabled = not selected
        for button in ("role", "unlink"):
            self.query_one(f"#team-{button}", Button).disabled = self.catalog or not selected

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "team-scope":
            event.stop()
            if self.is_mounted:
                self.load_members()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        event.stop()
        self.update_actions()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        event.stop()
        self.edit_selected()

    def finish_edit(self, saved: bool | None) -> None:
        if saved:
            self.load_members()
            self.post_message(self.Changed())

    def edit_selected(self) -> None:
        row = self.selected_row()
        if row is None:
            return
        try:
            participant = self.service.get_participant(row[0])
        except (ValueError, LookupError, PermissionError, psycopg.Error) as exc:
            self.show_message(str(exc), error=True)
            return
        self.app.push_screen(ParticipantEditor(self.service, participant), self.finish_edit)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        action = event.button.id
        if action == "team-refresh":
            self.load_members()
        elif action == "team-create":
            self.app.push_screen(ParticipantEditor(self.service), self.finish_edit)
        elif action == "team-edit":
            self.edit_selected()
        elif action == "team-link":
            try:
                available = self.service.list_available()
            except (ValueError, PermissionError, psycopg.Error) as exc:
                self.show_message(str(exc), error=True)
                return
            if not available:
                self.show_message("Todos os participantes cadastrados já estão na equipe. Use Cadastrar para uma nova pessoa.")
                return
            self.app.push_screen(MembershipEditor(self.service, available=available), self.finish_edit)
        elif action == "team-role":
            row = self.selected_row()
            if row and not self.catalog:
                self.app.push_screen(MembershipEditor(self.service, member=row), self.finish_edit)
        elif action in {"team-unlink", "team-delete"}:
            row = self.selected_row()
            if row is None or (action == "team-unlink" and self.catalog):
                return
            global_delete = action == "team-delete"
            service = self.service

            def finish(confirmed: bool | None) -> None:
                if not confirmed:
                    return
                try:
                    if global_delete:
                        service.delete_participant(row[0])
                    else:
                        service.remove_member(row[0])
                except (ValueError, LookupError, PermissionError, psycopg.Error) as exc:
                    self.show_message(str(exc), error=True)
                    return
                self.finish_edit(True)

            self.app.push_screen(ConfirmParticipantRemoval(row[1], global_delete=global_delete), finish)

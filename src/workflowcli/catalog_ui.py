"""Forms for the five explicit project catalogs; no arbitrary table editor."""
import psycopg
from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, HorizontalScroll, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Input, Label, Select, Static, TextArea

from .models.catalog import CATALOGS, STAGES, CatalogSpec, catalog_spec
from .services.catalog_service import CatalogService
from .dates import format_date, parse_date
from .date_input import DateInput
from .ui import label_text, set_table_columns

CATALOG_ERRORS = (ValueError, LookupError, PermissionError, RuntimeError, psycopg.Error)


class CatalogConfirm(ModalScreen[bool]):
    CSS = """
    CatalogConfirm { align: center middle; background: #000000 65%; }
    #catalog-confirm { width: 66; max-width: 96%; height: auto; max-height: 95%; padding: 1 2; border: round $warning; background: $surface; }
    #catalog-confirm Static { height: auto; margin-bottom: 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancelar")]

    def __init__(self, title: str, description: str, *, deleting: bool = True) -> None:
        super().__init__()
        self.heading = title
        self.description = description
        self.deleting = deleting

    def compose(self) -> ComposeResult:
        with Vertical(id="catalog-confirm"):
            yield Static(self.heading, classes="eyebrow", markup=False)
            yield Static(self.description, markup=False)
            with Horizontal(classes="actions"):
                yield Button("Cancelar", id="catalog-cancel")
                yield Button("Excluir" if self.deleting else "Alterar etapa", id="catalog-confirm-action",
                             variant="error" if self.deleting else "primary")

    def on_mount(self) -> None:
        self.query_one("#catalog-cancel", Button).focus()

    def action_cancel(self) -> None:
        self.dismiss(False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.dismiss(event.button.id == "catalog-confirm-action")


class CatalogEditor(ModalScreen[bool]):
    CSS = """
    CatalogEditor { align: center middle; background: #000000 65%; }
    #catalog-editor { width: 72; max-width: 96%; height: 34; max-height: 95%; padding: 1 2; border: round $primary; background: $surface; }
    #catalog-editor-heading { height: 2; text-style: bold; color: $primary; }
    #catalog-editor-hint { height: auto; color: $text-muted; }
    #catalog-fields { height: 1fr; min-height: 3; }
    #catalog-fields TextArea { height: 4; border: tall $panel; }
    #catalog-error { height: auto; min-height: 1; color: $error; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancelar"), Binding("ctrl+s", "save", "Salvar", priority=True)]

    def __init__(self, service: CatalogService, spec: CatalogSpec, record: dict | None = None) -> None:
        super().__init__()
        self.service = service
        self.spec = spec
        self.record = record

    def compose(self) -> ComposeResult:
        values = self.record or {}
        with Vertical(id="catalog-editor"):
            yield Static(f"{'Editar' if self.record else 'Novo registro'} · {self.spec.label}", id="catalog-editor-heading")
            yield Static(
                "A etapa controla filtros e conclusão; o nome pode ser personalizado."
                if self.spec.key == "status" else "Ctrl+S salva · Esc cancela · campos opcionais podem ficar vazios.",
                id="catalog-editor-hint",
            )
            with VerticalScroll(id="catalog-fields"):
                for field in self.spec.fields:
                    yield Label(field.label)
                    value = values.get(field.name)
                    widget_id = f"catalog-field-{field.name}"
                    if field.kind == "stage":
                        yield Select(STAGES, value=value or "pending", allow_blank=False, id=widget_id)
                    elif field.kind == "description":
                        yield TextArea(value or "", id=widget_id)
                    elif field.kind == "date":
                        yield DateInput(format_date(value), id=widget_id)
                    else:
                        placeholder = "#A7C080" if field.kind == "color" else ""
                        display = str(value) if value is not None else ""
                        yield Input(display, id=widget_id,
                                    max_length=field.max_length, placeholder=placeholder)
                        if field.kind == "color":
                            yield Static(label_text("Prévia da cor", value), id="catalog-color-preview")
            yield Static("", id="catalog-error", markup=False)
            with Horizontal(classes="actions"):
                yield Button("Cancelar", id="catalog-editor-cancel")
                yield Button("Salvar", id="catalog-save", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#catalog-field-nome", Input).focus()

    def action_cancel(self) -> None:
        self.dismiss(False)

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "catalog-field-cor":
            self.query_one("#catalog-color-preview", Static).update(label_text("Prévia da cor", event.value))

    def action_save(self) -> None:
        values = {}
        try:
            for field in self.spec.fields:
                widget = self.query_one(f"#catalog-field-{field.name}")
                value = widget.text if isinstance(widget, TextArea) else widget.value
                values[field.name] = parse_date(value) if field.kind == "date" else value
            self.service.normalize(self.spec, values)
        except ValueError as exc:
            self.query_one("#catalog-error", Static).update(str(exc))
            return
        if self.spec.key == "status" and self.record and values["etapa"] != self.record["etapa"]:
            self.app.push_screen(CatalogConfirm(
                "Alterar a etapa deste status?",
                "A nova etapa será aplicada a todas as tarefas que usam este status. Concluir preenche a data de conclusão; "
                "reabrir limpa essa data. Renomear sem trocar a etapa não altera a conclusão.", deleting=False,
            ), lambda confirmed: self.save_values(values) if confirmed else None)
        else:
            self.save_values(values)

    def save_values(self, values: dict) -> None:
        try:
            self.service.save(self.spec.key, values, self.record[self.spec.primary_key] if self.record else None)
        except CATALOG_ERRORS as exc:
            self.query_one("#catalog-error", Static).update(str(exc))
            return
        self.dismiss(True)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "catalog-save":
            self.action_save()
        else:
            self.action_cancel()


class CatalogPanel(VerticalScroll):
    DEFAULT_CSS = """
    CatalogPanel { padding: 1 2; }
    #catalog-heading { height: 1; margin-bottom: 1; text-style: bold; color: $primary; }
    #catalog-kind { height: 3; margin-bottom: 1; }
    #catalog-toolbar { height: 3; margin-bottom: 1; }
    #catalog-toolbar Button { margin-right: 1; }
    #catalog-toolbar Button:last-child { margin-right: 0; }
    #catalog-table { height: 1fr; min-height: 4; }
    #catalog-message { height: auto; min-height: 2; margin-top: 1; }
    #catalog-message.error { color: $error; }
    CatalogPanel.compact { padding: 0 1; }
    """

    class Changed(Message):
        pass

    def __init__(self, service: CatalogService) -> None:
        super().__init__()
        self.service = service
        self.records: dict[int, dict] = {}

    def compose(self) -> ComposeResult:
        yield Static("Cadastros deste projeto", id="catalog-heading")
        yield Select([(spec.label, key) for key, spec in CATALOGS.items()],
                     value="categoria", allow_blank=False, id="catalog-kind")
        with HorizontalScroll(id="catalog-toolbar"):
            yield Button("+ Novo", id="catalog-new", variant="primary")
            yield Button("Editar", id="catalog-edit")
            yield Button("Excluir", id="catalog-delete", variant="error")
            yield Button("Atualizar", id="catalog-refresh")
        yield DataTable(id="catalog-table", cursor_type="row", zebra_stripes=True, show_row_labels=False,
                        cursor_foreground_priority="renderable")
        yield Static("", id="catalog-message", markup=False)

    @property
    def spec(self) -> CatalogSpec:
        return catalog_spec(str(self.query_one("#catalog-kind", Select).value))

    def on_mount(self) -> None:
        self.set_class(self.size.height < 24, "compact")
        self.load_records()

    def on_resize(self, event: events.Resize) -> None:
        self.set_class(event.size.height < 24, "compact")

    def selected_record(self) -> dict | None:
        table = self.query_one("#catalog-table", DataTable)
        if not table.row_count:
            return None
        row = min(max(0, table.cursor_row), table.row_count - 1)
        return self.records.get(int(str(table.get_row_at(row)[0])))

    def show_message(self, message: str, *, error: bool = False) -> None:
        widget = self.query_one("#catalog-message", Static)
        widget.update(message)
        widget.set_class(error, "error")

    def update_actions(self) -> None:
        empty = self.selected_record() is None
        self.query_one("#catalog-edit", Button).disabled = empty
        self.query_one("#catalog-delete", Button).disabled = empty

    def load_records(self) -> None:
        table = self.query_one("#catalog-table", DataTable)
        self.records = {}
        headers = ("ID", *(field.label.split(" · ")[0] for field in self.spec.fields))
        set_table_columns(table, headers, [])
        try:
            records = self.service.list_records(self.spec.key)
        except CATALOG_ERRORS as exc:
            self.show_message(str(exc), error=True)
            self.update_actions()
            return
        stages = dict((value, label) for label, value in STAGES)
        rows = []
        for record in records:
            record_id = record[self.spec.primary_key]
            self.records[record_id] = record
            values = [str(record_id)]
            for field in self.spec.fields:
                value = record[field.name]
                value = stages.get(value, value) if field.kind == "stage" else value
                if field.kind == "date":
                    value = format_date(value) or None
                if field.kind == "color":
                    values.append(label_text(str(value) if value else "Sem cor", value))
                elif self.spec.key == "label" and field.name == "nome":
                    values.append(label_text(str(value), record.get("cor")))
                else:
                    values.append(Text(str(value).replace("\n", " ") if value is not None else "—"))
            rows.append(values)
        set_table_columns(table, headers, rows)
        for row in rows:
            table.add_row(*row, key=str(row[0]))
        self.show_message(f"{len(records)} registros · {self.spec.deletion}" if records else "Nenhum registro. Use + Novo para começar.")
        self.update_actions()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "catalog-kind":
            event.stop()
            if self.is_mounted:
                self.load_records()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        event.stop()
        self.update_actions()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        event.stop()
        self.edit_record()

    def edit_record(self) -> None:
        record = self.selected_record()
        if record is not None:
            self.app.push_screen(CatalogEditor(self.service, self.spec, record), self.finish_edit)

    def finish_edit(self, saved: bool | None) -> None:
        if saved:
            self.load_records()
            self.post_message(self.Changed())

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        action = event.button.id
        if action == "catalog-new":
            self.app.push_screen(CatalogEditor(self.service, self.spec), self.finish_edit)
        elif action == "catalog-edit":
            self.edit_record()
        elif action == "catalog-refresh":
            self.load_records()
        elif action == "catalog-delete":
            record = self.selected_record()
            if record is None:
                return
            spec, service = self.spec, self.service

            def finish(confirmed: bool | None) -> None:
                if confirmed:
                    try:
                        service.delete(spec.key, record[spec.primary_key])
                    except CATALOG_ERRORS as exc:
                        self.show_message(str(exc), error=True)
                        return
                    self.finish_edit(True)

            self.app.push_screen(CatalogConfirm(f"Excluir {record['nome']}?", spec.deletion), finish)

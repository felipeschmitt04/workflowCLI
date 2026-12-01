"""Three aggregate reports; each chart renders the exact rows shown in its table."""
import psycopg
from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, HorizontalScroll, Vertical, VerticalScroll
from textual.widgets import Button, DataTable, Input, Label, Select, Static

from .dates import format_date, format_datetime, parse_date
from .date_input import DateInput
from .models.report import REPORTS, ReportRow, report_spec
from .services.report_service import ReportService, previous_month
from .ui import set_table_columns


class ReportChart(Static):
    DEFAULT_CSS = "ReportChart { height: auto; min-height: 1; }"

    def __init__(self) -> None:
        super().__init__(id="report-chart", markup=False)
        self.rows: list[ReportRow] = []

    def set_rows(self, rows: list[ReportRow]) -> None:
        self.rows = rows
        self.draw()

    def on_mount(self) -> None:
        self.app.theme_changed_signal.subscribe(self, lambda theme: self.draw())

    def on_resize(self, event: events.Resize) -> None:
        self.draw()

    def draw(self) -> None:
        if not self.rows:
            self.update("Nenhum dado para representar.")
            return
        width = max(12, self.size.width)
        number_width = len(str(max(row.count for row in self.rows)))
        label_width = min(36, max(8, width // 2))
        bar_width = max(1, width - label_width - number_width - 4)
        maximum = max(1, max(row.count for row in self.rows))
        theme = self.app.current_theme
        palette = (theme.primary, theme.accent, theme.warning, theme.secondary, theme.error)
        colors = {group: palette[index % len(palette)]
                  for index, group in enumerate(dict.fromkeys(row.dimensions[0] for row in self.rows))}
        graph = Text()
        for index, row in enumerate(self.rows):
            if index:
                graph.append("\n")
            label = Text(" · ".join(row.dimensions).replace("\n", " "))
            label.truncate(label_width, overflow="ellipsis", pad=True)
            graph.append_text(label)
            color = colors[row.dimensions[0]]
            length = max(1, round(row.count / maximum * bar_width)) if row.count else 0
            graph.append("  " + "█" * length, style=color)
            graph.append(" " * (bar_width - length) + f" {row.count:>{number_width}}")
        self.update(graph)


class ReportsPanel(VerticalScroll):
    DEFAULT_CSS = """
    ReportsPanel { padding: 1 2; }
    #reports-heading { height: 1; margin-bottom: 1; color: $primary; text-style: bold; }
    #report-kind { height: 3; margin-bottom: 1; }
    #report-controls { height: 3; margin-bottom: 1; }
    #report-controls Label { height: 3; margin: 0; content-align: left middle; width: 4; }
    #report-controls Input { width: 16; margin-right: 1; }
    #report-controls Button { min-width: 12; }
    #report-description { height: auto; max-height: 3; margin-bottom: 1; color: $text-muted; }
    #report-summary { height: auto; min-height: 1; color: $primary; }
    #report-results { height: 1fr; min-height: 9; margin-top: 1; }
    .report-card { width: 1fr; height: 1fr; border: round $panel; padding: 0 1; }
    #report-table-card { margin-right: 2; }
    .report-card-title { height: 1; margin-bottom: 1; color: $text-muted; }
    #report-table { height: 1fr; min-height: 3; }
    #report-chart-scroll { height: 1fr; }
    #report-message { height: auto; min-height: 1; margin-top: 1; color: $text-muted; }
    #report-message.error { color: $error; }
    ReportsPanel.narrow #report-results { layout: vertical; min-height: 17; }
    ReportsPanel.narrow .report-card { width: 100%; min-height: 8; }
    ReportsPanel.narrow #report-table-card { margin-right: 0; margin-bottom: 1; }
    ReportsPanel.compact { padding: 0 1; }
    """
    BINDINGS = [Binding("ctrl+r", "refresh_report", "Atualizar relatório")]

    def __init__(self, service: ReportService) -> None:
        super().__init__()
        self.service = service

    def compose(self) -> ComposeResult:
        start, end = previous_month()
        yield Static("RELATÓRIOS DO PROJETO", id="reports-heading")
        yield Select([(spec.title, key) for key, spec in REPORTS.items()],
                     value="completed", allow_blank=False, id="report-kind")
        with HorizontalScroll(id="report-controls"):
            yield Label("De", id="report-start-label")
            yield DateInput(format_date(start), required=True, id="report-start")
            yield Label("Até", id="report-end-label")
            yield DateInput(format_date(end), required=True, id="report-end")
            yield Button("Atualizar", id="report-refresh", variant="primary")
        yield Static("", id="report-description", markup=False)
        yield Static("", id="report-summary", markup=False)
        with Horizontal(id="report-results"):
            with Vertical(id="report-table-card", classes="report-card"):
                yield Static("RESULTADOS", classes="report-card-title")
                yield DataTable(id="report-table", cursor_type="row", zebra_stripes=True, show_row_labels=False)
            with Vertical(id="report-chart-card", classes="report-card"):
                yield Static("QUANTIDADE POR GRUPO · barras na mesma escala", classes="report-card-title")
                with VerticalScroll(id="report-chart-scroll"):
                    yield ReportChart()
        yield Static("", id="report-message", markup=False)

    def on_mount(self) -> None:
        self.apply_size()
        self.load_report()

    def on_resize(self, event: events.Resize) -> None:
        self.apply_size()

    def apply_size(self) -> None:
        self.set_class(self.size.width < 100, "narrow")
        self.set_class(self.size.height < 26, "compact")

    def action_refresh_report(self) -> None:
        self.load_report()

    def load_report(self) -> None:
        key = str(self.query_one("#report-kind", Select).value)
        spec = report_spec(key)
        for widget_id in ("report-start", "report-end", "report-start-label", "report-end-label"):
            self.query_one(f"#{widget_id}").display = spec.uses_period
        self.query_one("#report-description", Static).update(spec.description)
        table = self.query_one("#report-table", DataTable)
        set_table_columns(table, spec.columns, [])
        self.query_one(ReportChart).set_rows([])
        self.query_one("#report-summary", Static).update("")
        message = self.query_one("#report-message", Static)
        message.remove_class("error")
        try:
            start = parse_date(self.query_one("#report-start", Input).value) if spec.uses_period else None
            end = parse_date(self.query_one("#report-end", Input).value) if spec.uses_period else None
            result = self.service.run(key, start, end)
        except (ValueError, LookupError, PermissionError, RuntimeError, psycopg.Error) as exc:
            message.update(str(exc))
            message.add_class("error")
            return
        rows = [(*(Text(value.replace("\n", " ")) for value in row.dimensions), str(row.count)) for row in result.rows]
        set_table_columns(table, spec.columns, rows)
        for index, row in enumerate(rows):
            table.add_row(*row, key=str(index))
        self.query_one(ReportChart).set_rows(result.rows)
        period = f" · {format_date(result.start)} a {format_date(result.end)}" if result.spec.uses_period else " · Situação atual"
        self.query_one("#report-summary", Static).update(f"{result.total} tarefas · {len(result.rows)} grupos{period}")
        message.update(f"Consultado em {format_datetime(result.generated_at)} · Ctrl+R atualiza. Tabela e gráfico usam os mesmos resultados."
                       if result.rows else "Nenhuma tarefa corresponde ao recorte. Confira o período ou cadastre tarefas neste projeto.")

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "report-kind":
            event.stop()
            if self.is_mounted:
                self.load_report()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.load_report()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "report-refresh":
            self.load_report()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        event.stop()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        event.stop()

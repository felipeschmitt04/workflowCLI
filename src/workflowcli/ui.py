"""Shared terminal palette and controls for the workflow screens."""
from collections.abc import Sequence
import re

from rich.cells import cell_len
from rich.text import Text
from textual.app import App
from textual.widgets import DataTable

from .models.task import TaskLabel
from .themes import THEMES

ACCENT = "#a7c080"
MUTED = "#8c9690"
BACKGROUND = "#111315"

THEME = THEMES[0]

BASE_CSS = """
Screen { background: $background; color: $foreground; }
Footer { background: $surface; }
Tab { color: $text-muted; }
Tab.-active { color: $primary; text-style: bold; }
Tab:hover { color: $foreground; }
Button, Button:hover, Button:focus, Button.-active {
    min-width: 12; height: 3; border: none; background: $panel;
    color: $foreground; tint: transparent; background-tint: transparent; text-style: none;
}
Button:hover, Button:focus, Button.-active { text-style: bold; }
Button.-primary { color: $background; background: $primary; }
Button.-error { color: $background; background: $error; }
DataTable, DataTable:focus { background: $background; background-tint: transparent; scrollbar-gutter: stable; }
DataTable > .datatable--header, DataTable:focus > .datatable--header {
    background: $surface; background-tint: transparent; color: $foreground; text-style: bold;
}
DataTable > .datatable--even-row { background: $background; }
DataTable > .datatable--odd-row { background: $surface; }
DataTable > .datatable--cursor, DataTable:focus > .datatable--cursor,
DataTable > .datatable--fixed-cursor, DataTable:focus > .datatable--fixed-cursor {
    background: $primary 20%; color: $foreground; text-style: bold;
}
DataTable > .datatable--hover { background: $primary 10%; color: $foreground; }
Input, Input:focus { background: $background; background-tint: transparent; }
Input { border: tall $border-blurred; }
Input:focus { border: tall $primary; }
Select { background: $background; border: none; height: 3; }
Select > SelectCurrent { background: $background; background-tint: transparent; border: tall $border-blurred; }
Select:focus > SelectCurrent { background-tint: transparent; }
Select:focus > SelectCurrent { border: tall $primary; }
Select > SelectOverlay, Select > SelectOverlay:focus { background: $surface; background-tint: transparent; }
Label { color: $foreground; height: 1; margin-top: 1; }
AppearancePanel Label { margin: 1 0; }
.muted { color: $text-muted; }
.eyebrow { color: $primary; text-style: bold; height: 1; }
.form-error { color: $error; height: auto; min-height: 1; margin-top: 1; }
.actions { height: 3; align-horizontal: right; margin-top: 1; }
.actions Button { margin-left: 1; }
.hidden { display: none; }
"""


def set_table_columns(table: DataTable, headers: Sequence[str], rows: Sequence[Sequence[str | Text]]) -> None:
    """Measure all cells before rendering; lazy sizing can cache clipped lines.

    Explicit widths preserve full content through focus, hover and hidden tabs.
    Wider tables keep horizontal scrolling instead of depending on a repaint.
    """
    table.clear(columns=True)
    for index, header in enumerate(headers):
        widths = [cell_len(header)]
        for row in rows:
            value = row[index]
            widths.append(value.cell_len if isinstance(value, Text) else cell_len(value))
        table.add_column(Text(header), width=max(widths))


def configure_theme(app: App) -> None:
    from .preferences import load_appearance

    for theme in THEMES:
        app.register_theme(theme)
    try:
        app.theme = load_appearance().theme
    except RuntimeError:
        app.theme = THEME.name


def label_text(name: str, color: str | None) -> Text:
    """Keep names readable; show the stored color as a solid swatch."""
    text = Text()
    valid = isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color)
    text.append("■ ", style=color if valid else "dim")
    text.append(name)
    return text


def labels_text(labels: Sequence[TaskLabel]) -> Text:
    text = Text()
    for label in labels:
        if text:
            text.append("  ")
        text.append_text(label_text(label.name, label.color))
    return text if text else Text("—", style="dim")

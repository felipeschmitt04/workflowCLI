"""Brazilian date mask, including selection edits and optional empty dates."""
import re

from textual.validation import Function, ValidationResult
from textual.widgets import Input, MaskedInput

from .dates import parse_date


class DateInput(MaskedInput):
    def __init__(self, value: str = "", *, required: bool = False, id: str | None = None):
        self.required = required
        super().__init__(
            "99/99/9999", value=value, placeholder="DD/MM/AAAA", id=id,
            validators=Function(self._valid_date, "Informe uma data válida no formato DD/MM/AAAA."),
            valid_empty=not required,
            tooltip="Digite oito números: as barras são inseridas automaticamente."
                    + ("" if required else " Deixe vazio se não houver data."),
        )

    def _valid_date(self, value: str) -> bool:
        try:
            return parse_date(value) is not None or not self.required
        except ValueError:
            return False

    def validate(self, value: str) -> ValidationResult | None:
        return Input.validate(self, value)

    def validate_value(self, value: str) -> str:
        for index, character in enumerate(value):
            allowed = "/" if index in (2, 5) else "0123456789 "
            if index >= 10 or character not in allowed:
                raise ValueError("Use o formato DD/MM/AAAA.")
        return value if any(character in "0123456789" for character in value) else ""

    def insert_text_at_cursor(self, text: str) -> None:
        available = sum(index not in (2, 5) for index in range(self.cursor_position, 10))
        if not re.fullmatch(r"[0-9/]+", text) or sum(char.isdigit() for char in text) > available:
            self.restricted()
            return
        super().insert_text_at_cursor(text)

    def replace(self, text: str, start: int, end: int) -> None:
        start, end = sorted((max(0, start), min(10, end)))
        available = sum(index not in (2, 5) for index in range(start, 10))
        if text and (not re.fullmatch(r"[0-9/]+", text) or sum(char.isdigit() for char in text) > available):
            self.restricted()
            return
        characters = list(self.value.ljust(10))
        for index in range(10):
            if index in (2, 5):
                characters[index] = "/"
            elif start <= index < end:
                characters[index] = " "
        self.value = "".join(characters)
        self.cursor_position = start + 1 if start in (2, 5) else start
        if text:
            self.insert_text_at_cursor(text)

    def delete_selection(self) -> None:
        self.replace("", *self.selection)

    def action_delete_left(self) -> None:
        if self.selection.is_empty:
            super().action_delete_left()
        else:
            self.delete_selection()

    def action_delete_right(self) -> None:
        if self.selection.is_empty:
            super().action_delete_right()
        else:
            self.delete_selection()

    def action_cursor_left(self, select: bool = False) -> None:
        if select:
            Input.action_cursor_left(self, True)
        else:
            super().action_cursor_left()

    def action_cursor_right(self, select: bool = False) -> None:
        if select:
            Input.action_cursor_right(self, True)
        else:
            super().action_cursor_right()

    def action_home(self, select: bool = False) -> None:
        if select:
            Input.action_home(self, True)
        else:
            super().action_home()

    def action_cursor_left_word(self, select: bool = False) -> None:
        if select:
            Input.action_cursor_left_word(self, True)
        else:
            super().action_cursor_left_word()

    def action_cursor_right_word(self, select: bool = False) -> None:
        if select:
            Input.action_cursor_right_word(self, True)
        else:
            super().action_cursor_right_word()

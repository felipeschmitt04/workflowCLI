"""Brazilian dates at the UI boundary; repositories continue receiving date objects."""
from datetime import date, datetime
import re


def format_date(value: date | None) -> str:
    if value is None:
        return ""
    return f"{value.day:02d}/{value.month:02d}/{value.year:04d}"


def parse_date(value: str) -> date | None:
    value = value.strip()
    if not value:
        return None
    try:
        if not re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", value):
            raise ValueError
        day, month, year = map(int, value.split("/"))
        return date(year, month, day)
    except ValueError as exc:
        raise ValueError("Use uma data válida no formato DD/MM/AAAA, por exemplo 31/12/2026.") from exc


def format_datetime(value: datetime) -> str:
    local = value.astimezone() if value.tzinfo is not None else value
    return f"{format_date(local.date())} {local.hour:02d}:{local.minute:02d}"

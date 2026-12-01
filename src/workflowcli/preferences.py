"""User-wide appearance preferences, stored independently of projects and PostgreSQL."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile

from .animations import ANIMATIONS
from .themes import THEME_IDS


@dataclass(frozen=True)
class AppearanceSettings:
    animation: str = "snakes"
    enabled: bool = True
    theme: str = "workflow"

    def __post_init__(self) -> None:
        if not isinstance(self.animation, str) or self.animation not in ANIMATIONS:
            raise ValueError("Escolha uma animação disponível.")
        if type(self.enabled) is not bool:
            raise ValueError("O estado da animação deve ser ligado ou desligado.")
        if not isinstance(self.theme, str) or self.theme not in THEME_IDS:
            raise ValueError("Escolha um tema disponível.")


def settings_path() -> Path:
    default = Path.home() / ".config"
    base = Path(os.getenv("XDG_CONFIG_HOME") or default)
    if not base.is_absolute():
        base = default
    return base / "workflowcli" / "settings.json"


def _read_document(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("appearance", {}), dict):
            raise ValueError("Formato de configurações inválido.")
        return data
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"Não foi possível ler as configurações em {path}: {exc}") from exc


def load_appearance() -> AppearanceSettings:
    path = settings_path()
    data = _read_document(path).get("appearance", {})
    try:
        return AppearanceSettings(
            animation=data.get("animation", "snakes"),
            enabled=data.get("enabled", True),
            theme=data.get("theme", "workflow"),
        )
    except ValueError as exc:
        raise RuntimeError(f"Configurações de aparência inválidas em {path}: {exc}") from exc


def save_appearance(settings: AppearanceSettings) -> None:
    path = settings_path()
    data = _read_document(path)
    appearance = data.setdefault("appearance", {})
    appearance.update(animation=settings.animation, enabled=settings.enabled, theme=settings.theme)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

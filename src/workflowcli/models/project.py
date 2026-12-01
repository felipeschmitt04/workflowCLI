from dataclasses import dataclass

from ..context import ProjectContext


@dataclass(frozen=True)
class Project:
    id: int
    name: str
    schema: str
    root: str
    description: str | None

    @property
    def context(self) -> ProjectContext:
        return ProjectContext(self.id, self.schema)

    @property
    def confirmation(self) -> str:
        return f"EXCLUIR {self.name}"

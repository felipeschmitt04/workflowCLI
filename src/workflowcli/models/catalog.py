"""Explicit, closed catalog definitions shared by forms and SQL repositories."""
from dataclasses import dataclass


STAGES = (("Pendente", "pending"), ("Em andamento", "progress"), ("Concluída", "done"))


@dataclass(frozen=True)
class CatalogField:
    name: str
    label: str
    kind: str = "text"
    required: bool = False
    max_length: int = 0


@dataclass(frozen=True)
class CatalogSpec:
    key: str
    label: str
    primary_key: str
    fields: tuple[CatalogField, ...]
    deletion: str


CATALOGS = {
    "categoria": CatalogSpec("categoria", "Categorias", "id_categoria", (
        CatalogField("nome", "Nome", required=True, max_length=100),
        CatalogField("descricao", "Descrição", "description"),
    ), "As tarefas serão preservadas e ficarão sem esta categoria."),
    "checkpoint": CatalogSpec("checkpoint", "Checkpoints", "id_checkpoint", (
        CatalogField("nome", "Nome", required=True, max_length=150),
        CatalogField("descricao", "Descrição", "description"),
        CatalogField("data_inicio", "Data de início · opcional", "date"),
        CatalogField("data_fim", "Data de fim · opcional", "date"),
    ), "As tarefas serão preservadas e ficarão sem este checkpoint."),
    "status": CatalogSpec("status", "Status", "id_status", (
        CatalogField("nome", "Nome", required=True, max_length=50),
        CatalogField("descricao", "Descrição", "description"),
        CatalogField("etapa", "Etapa do fluxo", "stage", required=True),
    ), "Status usados por tarefas não podem ser excluídos. Reatribua as tarefas antes."),
    "prioridade": CatalogSpec("prioridade", "Prioridades", "id_prioridade", (
        CatalogField("nome", "Nome", required=True, max_length=50),
        CatalogField("nivel", "Nível · inteiro positivo, maior significa mais urgente", "integer", required=True),
    ), "Prioridades usadas por tarefas não podem ser excluídas. Reatribua as tarefas antes."),
    "label": CatalogSpec("label", "Labels", "id_label", (
        CatalogField("nome", "Nome", required=True, max_length=100),
        CatalogField("cor", "Cor · opcional, formato #RRGGBB", "color", max_length=7),
    ), "As associações desta label serão removidas. As tarefas serão preservadas."),
}


def catalog_spec(key: str) -> CatalogSpec:
    try:
        return CATALOGS[key]
    except KeyError as exc:
        raise ValueError("Cadastro desconhecido.") from exc

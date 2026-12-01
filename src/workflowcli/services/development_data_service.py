"""Opt-in fictional project history with natural text and no visible seed tags."""
from datetime import date, datetime, time, timedelta
from importlib.resources import files
import json

import psycopg
from psycopg import sql

from ..access import validate_access
from ..context import ProjectContext
from ..repositories.admin_repository import AdminRepository
from ..repositories.task_details_repository import TaskDetailsRepository
from .catalog_service import CatalogService
from .participant_service import ParticipantService
from .report_service import previous_month
from .task_service import TaskService


class DevelopmentDataService:
    def __init__(self, connection: psycopg.Connection, context: ProjectContext):
        self.connection = connection
        self.context = context
        self.catalogs = CatalogService(connection, context)
        self.people = ParticipantService(connection, context)
        self.tasks = TaskService(connection, context)

    def table(self, name):
        return sql.Identifier(self.context.schema, name)

    def _remove_legacy(self):
        """Only the old, explicitly marked fixture is eligible for replacement."""
        fixture = json.loads(files("workflowcli").joinpath("data", "demo.json").read_text())
        legacy = [task.id for task in self.tasks.list_tasks()
                  if task.title.startswith("[Demo] ") and fixture["marker"] in (task.description or "")]
        if not legacy:
            return 0
        custom_comments = self.connection.execute(sql.SQL("""
            SELECT count(*) FROM {} WHERE id_tarefa = ANY(%s)
              AND NOT (texto LIKE '[Demo] %%' AND position(%s in texto) > 0)
        """).format(self.table("comentario")), (legacy, fixture["marker"])).fetchone()[0]
        external_edges = self.connection.execute(sql.SQL("""
            SELECT count(*) FROM {} WHERE
              (id_tarefa_bloqueadora = ANY(%s)) <> (id_tarefa_bloqueada = ANY(%s))
        """).format(self.table("dependencia_tarefa")), (legacy, legacy)).fetchone()[0]
        if custom_comments or external_edges:
            raise ValueError("A carga antiga tem comentários próprios ou ligações com tarefas manuais; nada foi substituído.")
        for identifier in legacy:
            self.tasks.delete_task(identifier)
        definitions = (
            ("categoria", "id_categoria", "id_categoria", ("Banco de dados", "Aplicação", "Documentação")),
            ("checkpoint", "id_checkpoint", "id_checkpoint", ("Entrega acadêmica",)),
            ("label", "id_label", None, ("Backend", "Interface", "Documentação")),
        )
        for key, primary, foreign, names in definitions:
            for record in self.catalogs.list_records(key):
                if record["nome"] not in {f"[Demo] {name}" for name in names}:
                    continue
                source, field = ("tarefa", foreign) if foreign else ("tarefa_label", primary)
                used = self.connection.execute(sql.SQL("SELECT EXISTS(SELECT 1 FROM {} WHERE {} = %s)").format(
                    self.table(source), sql.Identifier(field)), (record[primary],)).fetchone()[0]
                if not used:
                    self.catalogs.delete(key, record[primary])
        for key in fixture["keys"]:
            row = self.connection.execute("""SELECT id_participante FROM public.participante
                WHERE email = %s AND nome_usuario = %s AND usuario_banco IS NULL AND nome LIKE '[Demo] %%'""",
                (f"workflowcli-demo-{self.context.project_id}-{key}@example.invalid",
                 f"demo_{self.context.project_id}_{key}")).fetchone()
            if row is None:
                continue
            identifier = row[0]
            used = self.connection.execute(sql.SQL("""SELECT
                EXISTS(SELECT 1 FROM {} WHERE id_responsavel = %s) OR
                EXISTS(SELECT 1 FROM {} WHERE id_autor = %s)""").format(
                self.table("tarefa"), self.table("comentario")), (identifier, identifier)).fetchone()[0]
            if used:
                continue
            if any(member[0] == identifier for member in self.people.list_project_members()):
                self.people.remove_member(identifier)
            linked = self.connection.execute("SELECT EXISTS(SELECT 1 FROM public.participante_projeto WHERE id_participante = %s)",
                                             (identifier,)).fetchone()[0]
            if not linked:
                self.people.delete_participant(identifier)
        return len(legacy)

    def populate(self, *, replace_legacy=False, today=None):
        today = today or date.today()
        start, _ = previous_month(today)
        fixture = json.loads(files("workflowcli").joinpath("data", "development.json").read_text(encoding="utf-8"))
        with self.connection.transaction():
            AdminRepository(self.connection).lock()
            validate_access(self.connection, self.context)
            self.connection.execute("SELECT id_projeto FROM public.projeto WHERE id_projeto = %s FOR UPDATE",
                                    (self.context.project_id,))
            removed = self._remove_legacy() if replace_legacy else 0
            members = []
            linked = {row[0] for row in self.people.list_project_members()}
            for name, username, role in fixture["people"]:
                email = f"{username}@workflowcli.example"
                row = self.connection.execute("SELECT id_participante, nome_usuario FROM public.participante WHERE email = %s",
                                              (email,)).fetchone()
                if row:
                    if row[1] != username:
                        raise ValueError("O e-mail da carga conflita com um cadastro existente; operação desfeita.")
                    identifier = row[0]
                    if identifier not in linked:
                        self.people.add_member(identifier, role)
                else:
                    identifier = self.people.create_member(name=name, email=email, username=username, role=role)
                members.append(identifier)
            author = TaskDetailsRepository(self.connection, self.context.schema).current_author(self.context.project_id)
            stages = {}
            for row in self.catalogs.list_records("status"):
                stages.setdefault(row["etapa"], row["id_status"])
            priorities = sorted(self.catalogs.list_records("prioridade"), key=lambda row: row["nivel"])
            if set(stages) != {"done", "progress", "pending"} or len(priorities) < 3:
                raise ValueError("A carga exige as três etapas e ao menos três prioridades.")

            def record(key, values):
                matches = [row for row in self.catalogs.list_records(key) if row["nome"] == values["nome"]]
                if len(matches) > 1:
                    raise ValueError("Há cadastros homônimos; nenhum registro foi escolhido automaticamente.")
                return matches[0] if matches else self.catalogs.save(key, values)

            kind_labels = {name: record("label", {"nome": name, "cor": color})["id_label"]
                           for name, color in (("Backend", "#89B4FA"), ("Interface", "#A6E3A1"),
                                               ("Documentação", "#F9E2AF"))}
            existing = {}
            for task in self.tasks.list_tasks():
                existing.setdefault(task.title, []).append(task)
            task_groups, dates, new_ids = [], {}, set()
            for group, module in enumerate(fixture["modules"]):
                category = record("categoria", {"nome": module["category"],
                    "descricao": f"Implementação e revisão de {module['category'].lower()} no workflowCLI."})["id_categoria"]
                checkpoint = record("checkpoint", {"nome": module["checkpoint"], "descricao": module["review"],
                    "data_inicio": start - timedelta(days=4), "data_fim": today + timedelta(days=7 + group % 5)})["id_checkpoint"]
                label = record("label", {"nome": module["label"], "cor": module["color"]})["id_label"]
                group_ids = []
                for position, (title, goal) in enumerate(module["tasks"]):
                    description = f"{goal}\n\nCritérios de revisão: {module['review']}"
                    matches = existing.get(title, [])
                    if matches:
                        if len(matches) != 1 or matches[0].description != description:
                            raise ValueError(f"Título já cadastrado com conteúdo diferente: {title}. Nada foi sobrescrito.")
                        task = matches[0]
                        group_ids.append(task.id)
                        dates[task.id] = task.created_at
                        continue
                    stage = "done" if position < 6 else "progress" if position < 8 else "pending"
                    completed = None
                    if position < 3:
                        completed = datetime.combine(start + timedelta(days=1 + group * 2 + position), time(15)).astimezone()
                    elif position < 6:
                        day = min(2 + group + (position - 3) * 2, today.day)
                        completed = datetime.combine(today.replace(day=day), time(15)).astimezone()
                        if completed > datetime.now().astimezone():
                            completed = datetime.combine(today, time.min).astimezone()
                    created = (completed - timedelta(days=4)) if completed else datetime.combine(
                        today - timedelta(days=8 + group % 5), time(9)).astimezone()
                    due = (completed.date() + timedelta(days=(-1, 0, 2)[position % 3])) if completed else (
                        today + timedelta(days=(-3, 2, 5, 10)[position - 6] + group % 4))
                    owner = members[(group + position) % len(members)]
                    task = self.tasks.create_task(title=title, description=description, status_id=stages[stage],
                        priority_id=priorities[(group + position) % 3]["id_prioridade"], due_date=due,
                        responsible_id=None if position == 9 and group % 2 == 0 else owner,
                        category_id=category, checkpoint_id=checkpoint)
                    self.connection.execute(sql.SQL("UPDATE {} SET criada_em = %s, concluida_em = %s WHERE id_tarefa = %s").format(
                        self.table("tarefa")), (created, completed, task.id))
                    group_ids.append(task.id)
                    dates[task.id] = created
                    new_ids.add(task.id)
                    for label_id in {label, kind_labels[module["kind"]]}:
                        self.connection.execute(sql.SQL("INSERT INTO {} (id_tarefa, id_label, associada_em) VALUES (%s, %s, %s)").format(
                            self.table("tarefa_label")), (task.id, label_id, created + timedelta(hours=1)))
                    review_at = completed - timedelta(hours=2) if completed else min(
                        created + timedelta(days=2), datetime.combine(today, time.min).astimezone())
                    comments = [
                        (owner, f"Escopo combinado: {goal}", created + timedelta(hours=2)),
                        (members[(group + position + 1) % len(members)],
                         ("Pontos conferidos na revisão: " if completed else "Na próxima revisão, conferir: ") + module["review"], review_at),
                    ]
                    if completed:
                        comments.append((author, f"Revisão encerrada para «{title}». Os critérios combinados foram conferidos; podemos seguir para a próxima atividade.", completed))
                    for commentator, text, when in comments:
                        self.connection.execute(sql.SQL("""INSERT INTO {}
                            (id_tarefa, id_projeto, id_autor, texto, criado_em) VALUES (%s, %s, %s, %s, %s)""").format(
                            self.table("comentario")), (task.id, self.context.project_id, commentator, text, when))
                task_groups.append(group_ids)
            links = ((0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (5, 7), (6, 8), (7, 9))
            edges = [(group[left], group[right]) for group in task_groups for left, right in links]
            edges += [(previous[0], following[0]) for previous, following in zip(task_groups, task_groups[1:])]
            for blocker, blocked in edges:
                if blocker in new_ids or blocked in new_ids:
                    self.connection.execute(sql.SQL("""INSERT INTO {}
                        (id_tarefa_bloqueadora, id_tarefa_bloqueada, criada_em) VALUES (%s, %s, %s)
                        ON CONFLICT DO NOTHING""").format(self.table("dependencia_tarefa")),
                        (blocker, blocked, max(dates[blocker], dates[blocked])))
            return {"legacy_tasks_replaced": removed, "tasks_added": len(new_ids),
                    "tasks_reused": sum(map(len, task_groups)) - len(new_ids),
                    "fixture_tasks": sum(map(len, task_groups))}

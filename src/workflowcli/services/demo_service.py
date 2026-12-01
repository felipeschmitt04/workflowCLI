"""Idempotent, identifiable fixtures; callers provide an outer transaction."""
from datetime import date, datetime, time, timedelta
from hashlib import sha256
from importlib.resources import files
import json

import psycopg
from psycopg import sql

from ..access import validate_access
from ..context import ProjectContext
from .catalog_service import CatalogService
from .participant_service import ParticipantService
from .task_service import TaskService
from .task_details_service import TaskDetailsService
from .report_service import previous_month


class DemoService:
    def __init__(self, connection: psycopg.Connection) -> None:
        self.connection = connection

    def demo_project(self) -> ProjectContext:
        conn = self.connection
        user = conn.execute("SELECT session_user").fetchone()[0]
        row = conn.execute("SELECT id_participante FROM public.participante WHERE usuario_banco = session_user").fetchone()
        if row is None:
            token = sha256(user.encode()).hexdigest()[:12]
            row = conn.execute("""INSERT INTO public.participante (nome, email, nome_usuario, usuario_banco)
                VALUES ('Operador da demonstração', %s, %s, session_user) RETURNING id_participante""",
                (f"operador-{token}@example.invalid", f"demo_operador_{token}")).fetchone()
        author = row[0]
        row = conn.execute("SELECT id_projeto FROM public.projeto WHERE nome_schema = 'workflowcli_demo' AND ativo").fetchone()
        if row is None:
            row = conn.execute("""INSERT INTO public.projeto (nome, nome_schema, caminho_raiz, descricao)
                VALUES ('Demonstração workflowCLI', 'workflowcli_demo', 'workflowcli://demo',
                        'Projeto fictício acessível pela administração, sem marcador local.') RETURNING id_projeto""").fetchone()
        project = row[0]
        conn.execute("""INSERT INTO public.participante_projeto (id_participante, id_projeto, papel)
            VALUES (%s, %s, 'gestor') ON CONFLICT DO NOTHING""", (author, project))
        conn.execute("SELECT public.criar_schema_projeto('workflowcli_demo', %s)", (project,))
        return ProjectContext(project, "workflowcli_demo")

    def populate(self, context: ProjectContext | None = None) -> tuple[ProjectContext, int]:
        context = context or self.demo_project()
        validate_access(self.connection, context)
        fixture = json.loads(files("workflowcli").joinpath("data", "demo.json").read_text(encoding="utf-8"))
        marker = fixture["marker"]
        today = date.today()
        start, _ = previous_month(today)
        tasks = TaskService(self.connection, context)
        people = ParticipantService(self.connection, context)
        catalogs = CatalogService(self.connection, context)
        details = TaskDetailsService(self.connection, context)
        members = []
        for index, (name, key) in enumerate(zip(fixture["people"], fixture["keys"], strict=True)):
            email, username = f"workflowcli-demo-{context.project_id}-{key}@example.invalid", f"demo_{context.project_id}_{key}"
            row = self.connection.execute("SELECT id_participante, nome_usuario FROM public.participante WHERE email = %s", (email,)).fetchone()
            if row:
                if row[1] != username:
                    raise ValueError("O cadastro de demonstração conflita com um participante existente.")
                identifier = row[0]
                if not any(member[0] == identifier for member in people.list_project_members()):
                    people.add_member(identifier, "gestor" if index == 3 else "desenvolvedor")
            else:
                identifier = people.create_member(name=f"[Demo] {name}", email=email, username=username,
                                                  role="gestor" if index == 3 else "desenvolvedor")
            members.append(identifier)
        categories = {row["nome"]: row["id_categoria"] for row in catalogs.list_records("categoria")}
        category_ids = []
        for label in ("Banco de dados", "Aplicação", "Documentação"):
            name = f"[Demo] {label}"
            category_ids.append(categories[name] if name in categories else catalogs.save("categoria", {
                "nome": name, "descricao": "Categoria fictícia para demonstração."})["id_categoria"])
        checkpoints = {row["nome"]: row["id_checkpoint"] for row in catalogs.list_records("checkpoint")}
        checkpoint = checkpoints.get("[Demo] Entrega acadêmica")
        if checkpoint is None:
            checkpoint = catalogs.save("checkpoint", {"nome": "[Demo] Entrega acadêmica", "descricao": "Marco fictício.",
                "data_inicio": start, "data_fim": today + timedelta(days=1)})["id_checkpoint"]
        stages = {}
        for row in catalogs.list_records("status"):
            stages.setdefault(row["etapa"], row["id_status"])
        priorities = sorted(catalogs.list_records("prioridade"), key=lambda row: row["nivel"])
        if set(stages) != {"pending", "progress", "done"} or len(priorities) < 3:
            raise ValueError("A demonstração exige as três etapas de status e ao menos três prioridades.")
        existing = {task.title: task for task in tasks.list_tasks()}
        task_ids, added = [], 0
        for index, text in enumerate(fixture["titles"]):
            title = f"[Demo] {text}"
            if title in existing:
                if marker not in (existing[title].description or ""):
                    raise ValueError("Um título já existe sem a identificação desta demonstração.")
                task_ids.append(existing[title].id)
                continue
            stage = "done" if index < 12 else "progress" if index < 20 else "pending"
            completed = None
            if index < 9:
                day = start + timedelta(days=(1, 3, 5, 8, 11, 14, 17, 20, 24)[index])
                completed = datetime.combine(day, time(14)).astimezone()
            elif index < 12:
                day = today.replace(day=min(3 + (index - 9) * 5, today.day))
                completed = datetime.combine(day, time(0)).astimezone()
            created = completed - timedelta(days=3) if completed else datetime.combine(today - timedelta(days=20 - index % 10), time(9)).astimezone()
            due = completed.date() + timedelta(days=1) if completed else today + timedelta(days=(-4, -2, 0, 2, 5, 7, 10, 12)[index % 8])
            owner = fixture["owners"][index]
            task = tasks.create_task(title=title, description=f"Dados fictícios para demonstração dos relatórios.\n{marker}\nEste registro não representa uma entrega real do projeto.",
                status_id=stages[stage], priority_id=priorities[fixture["priorities"][index]]["id_prioridade"], due_date=due,
                responsible_id=members[owner] if owner is not None else None,
                category_id=category_ids[index % 3], checkpoint_id=checkpoint)
            self.connection.execute(sql.SQL("UPDATE {} SET criada_em = %s, concluida_em = %s WHERE id_tarefa = %s AND id_projeto = %s").format(
                sql.Identifier(context.schema, "tarefa")), (created, completed, task.id, context.project_id))
            task_ids.append(task.id)
            added += 1
        labels = {row["nome"]: row["id_label"] for row in catalogs.list_records("label")}
        label_ids = []
        for name, color in (("Backend", "#7FBBB3"), ("Interface", "#A7C080"), ("Documentação", "#DBBC7F")):
            name = f"[Demo] {name}"
            label_ids.append(labels[name] if name in labels else catalogs.save("label", {"nome": name, "cor": color})["id_label"])
        for index in (0, 4, 12, 14, 20):
            snapshot = details.details(task_ids[index])
            label_id = label_ids[index % 3]
            if label_id not in {label.id for label in snapshot.labels}:
                details.save_label(task_ids[index], label_id)
        for index in (12, 20):
            text = f"[Demo] Registro fictício para discutir andamento e próximos passos. {marker}"
            if text not in {comment.text for comment in details.details(task_ids[index]).comments}:
                details.save_comment(task_ids[index], text)
        for blocker, blocked in ((0, 12), (1, 13), (12, 20), (13, 21)):
            snapshot = details.details(task_ids[blocked])
            if not any(edge.blocker_id == task_ids[blocker] and edge.blocked_id == task_ids[blocked] for edge in snapshot.dependencies):
                details.save_dependency(task_ids[blocked], task_ids[blocker], "incoming")
        return context, added

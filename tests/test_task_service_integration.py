"""Run against a disposable PostgreSQL database: TEST_DATABASE_URL=... python -m unittest discover -s tests -v."""
import os
from datetime import date, datetime, time, timedelta
from pathlib import Path
import unittest
from threading import Event
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.pq import TransactionStatus

from workflowcli.context import ProjectContext
from workflowcli.services.task_service import TaskService
from workflowcli.services.catalog_service import CatalogService
from workflowcli.services.task_details_service import TaskDetailsService
from workflowcli.services.embedding_service import EmbeddingService
from workflowcli.embeddings import LocalEmbeddings, DIMENSIONS, MODEL_KEY
from workflowcli.services.participant_service import ParticipantService
from workflowcli.models.task_details import TaskDependency
from workflowcli.services.report_service import ReportService, previous_month


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Defina TEST_DATABASE_URL para um banco de testes.")
class TaskServiceIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dsn = os.environ["TEST_DATABASE_URL"]
        cls.connection = psycopg.connect(cls.dsn, autocommit=True)
        cls.addClassCleanup(cls.connection.close)
        ddl = Path(__file__).resolve().parents[1] / "scripts" / "ddl.sql"
        with cls.connection.transaction():
            cls.connection.execute(ddl.read_text(encoding="utf-8"))
        cls.contexts = []
        cls.created_participant = None
        cls.addClassCleanup(cls.clean_fixtures)
        token = uuid4().hex
        with cls.connection.transaction():
            row = cls.connection.execute(
                "SELECT id_participante FROM public.participante WHERE usuario_banco = session_user"
            ).fetchone()
            if row is None:
                row = cls.connection.execute(
                    """INSERT INTO public.participante (nome, email, nome_usuario, usuario_banco)
                       VALUES ('Teste', %s, %s, session_user) RETURNING id_participante""",
                    (f"{token}@test.invalid", token),
                ).fetchone()
                cls.created_participant = row[0]
            participant_id = row[0]
            for suffix in ("own", "other"):
                schema = f"test_{token}_{suffix}"
                project_id = cls.connection.execute(
                    """INSERT INTO public.projeto (nome, nome_schema, caminho_raiz)
                       VALUES ('Teste', %s, %s) RETURNING id_projeto""",
                    (schema, f"/test/{schema}"),
                ).fetchone()[0]
                cls.contexts.append(ProjectContext(project_id, schema))
                cls.connection.execute(
                    "SELECT public.criar_schema_projeto(%s, %s)", (schema, project_id),
                )
                if suffix == "own":
                    cls.connection.execute(
                        "INSERT INTO public.participante_projeto (id_participante, id_projeto) VALUES (%s, %s)",
                        (participant_id, project_id),
                    )
        cls.context = cls.contexts[0]
        cls.service = TaskService(cls.connection, cls.context)

    @classmethod
    def clean_fixtures(cls) -> None:
        with cls.connection.transaction():
            for context in cls.contexts:
                cls.connection.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(context.schema))
                )
                cls.connection.execute(
                    "DELETE FROM public.participante_projeto WHERE id_projeto = %s", (context.project_id,),
                )
                cls.connection.execute(
                    "DELETE FROM public.projeto WHERE id_projeto = %s", (context.project_id,),
                )
            if cls.created_participant is not None:
                cls.connection.execute(
                    "DELETE FROM public.participante WHERE id_participante = %s", (cls.created_participant,),
                )

    def test_crud_is_visible_from_another_connection(self) -> None:
        task = self.service.create_task(title="Persistente", status_id=1, priority_id=1)
        with psycopg.connect(self.dsn, autocommit=True) as observer:
            other_service = TaskService(observer, self.context)
            self.assertTrue(any(t.id == task.id for t in other_service.list_tasks()))
            self.service.update_task(task_id=task.id, title="Atualizada", status_id=2, priority_id=2)
            self.assertEqual(next(t for t in other_service.list_tasks() if t.id == task.id).title, "Atualizada")
            self.service.delete_task(task.id)
            self.assertFalse(any(t.id == task.id for t in other_service.list_tasks()))
        self.assertEqual(self.connection.info.transaction_status, TransactionStatus.IDLE)

    def test_sql_failure_rolls_back_and_next_operation_succeeds(self) -> None:
        with self.assertRaises(psycopg.errors.ForeignKeyViolation):
            self.service.create_task(title="Inválida", status_id=-1, priority_id=1)
        self.assertEqual(self.connection.info.transaction_status, TransactionStatus.IDLE)
        task = self.service.create_task(title="Após erro", status_id=1, priority_id=1)
        self.service.delete_task(task.id)

    def test_completion_and_reopening(self) -> None:
        task = self.service.create_task(title="Concluída", status_id=3, priority_id=1)
        self.assertIsNotNone(task.completed_at)
        updated = self.service.update_task(task_id=task.id, title="Editada", status_id=3, priority_id=1)
        self.assertEqual(updated.completed_at, task.completed_at)
        reopened = self.service.update_task(task_id=task.id, title="Reaberta", status_id=1, priority_id=1)
        self.assertIsNone(reopened.completed_at)
        self.service.delete_task(task.id)

    def test_unassociated_project_is_denied(self) -> None:
        other = TaskService(self.connection, self.contexts[1])
        with self.assertRaises(PermissionError):
            other.list_tasks()
        with self.assertRaises(PermissionError):
            other.create_task(title="Negada", status_id=1, priority_id=1)

    def test_mismatched_marker_is_denied(self) -> None:
        service = TaskService(
            self.connection,
            ProjectContext(self.context.project_id, self.contexts[1].schema),
        )
        with self.assertRaises(PermissionError):
            service.list_tasks()

    def test_catalog_relations_preserve_tasks(self) -> None:
        catalogs = CatalogService(self.connection, self.context)
        category = catalogs.save("categoria", {"nome": "Categoria de teste", "descricao": "Contexto"})
        checkpoint = catalogs.save("checkpoint", {
            "nome": "Entrega de teste", "descricao": "", "data_inicio": "2026-11-19", "data_fim": "2026-11-22",
        })
        category = catalogs.save("categoria", {
            "nome": "Categoria revisada", "descricao": "Descrição com 'aspas'",
        }, category["id_categoria"])
        checkpoint = catalogs.save("checkpoint", {
            "nome": "Entrega revisada", "descricao": "Prazo ajustado",
            "data_inicio": "2026-11-20", "data_fim": "2026-11-23",
        }, checkpoint["id_checkpoint"])
        self.assertIn(category, catalogs.list_records("categoria"))
        self.assertIn(checkpoint, catalogs.list_records("checkpoint"))
        task = self.service.create_task(title="Preservar", status_id=1, priority_id=1,
                                        category_id=category["id_categoria"], checkpoint_id=checkpoint["id_checkpoint"])
        catalogs.delete("categoria", category["id_categoria"])
        catalogs.delete("checkpoint", checkpoint["id_checkpoint"])
        updated = next(t for t in self.service.list_tasks() if t.id == task.id)
        self.assertIsNone(updated.category_id)
        self.assertIsNone(updated.checkpoint_id)
        self.service.delete_task(task.id)

    def test_participant_and_membership_crud_and_protected_deletion(self) -> None:
        members = ParticipantService(self.connection, self.context)
        token = uuid4().hex
        participant_id = members.create_member(
            name="Pessoa de teste", email=f"{token}@test.invalid", username=token,
            role="colaborador",
        )
        with psycopg.connect(self.dsn, autocommit=True) as observer:
            observed = ParticipantService(observer, self.context)
            self.assertIn(participant_id, [row[0] for row in observed.list_catalog()])
            self.assertNotIn(participant_id, [row[0] for row in observed.list_available()])
            members.update_participant(
                participant_id, name="Pessoa d'Ávila", email=f"novo_{token}@test.invalid",
                username=f"novo_{token}",
            )
            self.assertEqual(observed.get_participant(participant_id)[1], "Pessoa d'Ávila")
            members.update_role(participant_id, "desenvolvedor")
            self.assertEqual(
                next(row[3] for row in observed.list_project_members() if row[0] == participant_id),
                "desenvolvedor",
            )
            with self.assertRaises(ValueError):
                members.add_member(participant_id, "gestor")
            with self.assertRaises(ValueError):
                members.delete_participant(participant_id)
            task = self.service.create_task(
                title="Responsável vinculado", status_id=1, priority_id=1,
                responsible_id=participant_id,
            )
            with self.assertRaises(ValueError):
                members.remove_member(participant_id)
            self.assertIn(participant_id, [row[0] for row in observed.list_project_members()])
            self.service.delete_task(task.id)
            members.remove_member(participant_id)
            self.assertIn(participant_id, [row[0] for row in observed.list_available()])
            members.add_member(participant_id, "gestor")
            self.assertEqual(
                next(row[3] for row in observed.list_project_members() if row[0] == participant_id),
                "gestor",
            )
            members.remove_member(participant_id)
            members.delete_participant(participant_id)
            self.assertNotIn(participant_id, [row[0] for row in observed.list_catalog()])
            with self.assertRaises(LookupError):
                observed.get_participant(participant_id)
        own_id = self.connection.execute(
            "SELECT id_participante FROM public.participante WHERE usuario_banco = session_user"
        ).fetchone()[0]
        with self.assertRaises(ValueError):
            members.remove_member(own_id)
        with self.assertRaises(ValueError):
            members.delete_participant(own_id)
        self.assertEqual(self.connection.info.transaction_status, TransactionStatus.IDLE)

    def test_status_stage_survives_rename_and_reclassifies_tasks(self) -> None:
        catalogs = CatalogService(self.connection, self.context)
        status = catalogs.save("status", {"nome": "Finalizado", "descricao": "", "etapa": "done"})
        sid = status["id_status"]
        task = self.service.create_task(title="Concluir", status_id=sid, priority_id=1)
        self.assertIsNotNone(task.completed_at)
        catalogs.save("status", {"nome": "Entregue", "descricao": "", "etapa": "done"}, sid)
        updated = next(t for t in self.service.list_tasks() if t.id == task.id)
        self.assertEqual(updated.status_name, "Entregue")
        self.assertEqual(updated.status_stage, "done")
        self.assertEqual(updated.completed_at, task.completed_at)
        with self.assertRaises(ValueError):
            catalogs.delete("status", sid)
        catalogs.save("status", {"nome": "Em revisão", "descricao": "", "etapa": "progress"}, sid)
        reopened = next(t for t in self.service.list_tasks() if t.id == task.id)
        self.assertEqual(reopened.status_stage, "progress")
        self.assertIsNone(reopened.completed_at)
        self.service.delete_task(task.id)
        catalogs.delete("status", sid)

    def test_legacy_status_upgrade_is_repeatable(self) -> None:
        context = self.contexts[1]
        with self.connection.transaction():
            self.connection.execute(sql.SQL("ALTER TABLE {} DROP COLUMN etapa").format(sql.Identifier(context.schema, "status")))
            self.connection.execute("SELECT public.criar_schema_projeto(%s, %s)", (context.schema, context.project_id))
            stages = self.connection.execute(sql.SQL("SELECT etapa FROM {} ORDER BY id_status").format(
                sql.Identifier(context.schema, "status"))).fetchall()
            self.assertEqual(stages, [("pending",), ("progress",), ("done",)])
            self.connection.execute(sql.SQL("UPDATE {} SET nome = 'Finalizada' WHERE etapa = 'done'").format(
                sql.Identifier(context.schema, "status")))
            self.connection.execute("SELECT public.criar_schema_projeto(%s, %s)", (context.schema, context.project_id))
            rows = self.connection.execute(sql.SQL("SELECT nome, etapa FROM {} WHERE etapa = 'done'").format(
                sql.Identifier(context.schema, "status"))).fetchall()
            self.assertEqual(rows, [("Finalizada", "done")])

    def test_priorities_and_labels_constraints_and_cascade(self) -> None:
        catalogs = CatalogService(self.connection, self.context)
        priority = catalogs.save("prioridade", {"nome": "Urgente de teste", "nivel": "10"})
        with self.assertRaises(ValueError):
            catalogs.save("prioridade", {"nome": "Nível duplicado", "nivel": "10"})
        label = catalogs.save("label", {"nome": "Backend de teste", "cor": "#a7c080"})
        self.assertEqual(label["cor"], "#A7C080")
        catalogs.save("prioridade", {"nome": "Prioridade renomeada", "nivel": "11"}, priority["id_prioridade"])
        label = catalogs.save("label", {"nome": "Label renomeada", "cor": "#112233"}, label["id_label"])
        task = self.service.create_task(title="Com label", status_id=1, priority_id=priority["id_prioridade"])
        with self.assertRaises(ValueError):
            catalogs.delete("prioridade", priority["id_prioridade"])
        self.connection.execute(sql.SQL("INSERT INTO {} (id_tarefa, id_label) VALUES (%s, %s)").format(
            sql.Identifier(self.context.schema, "tarefa_label")), (task.id, label["id_label"]))
        labelled = next(t for t in self.service.list_tasks() if t.id == task.id)
        self.assertEqual([(item.id, item.name, item.color) for item in labelled.labels],
                         [(label["id_label"], "Label renomeada", "#112233")])
        catalogs.delete("label", label["id_label"])
        count = self.connection.execute(sql.SQL("SELECT count(*) FROM {} WHERE id_tarefa = %s").format(
            sql.Identifier(self.context.schema, "tarefa_label")), (task.id,)).fetchone()[0]
        self.assertEqual(count, 0)
        self.assertTrue(any(t.id == task.id for t in self.service.list_tasks()))
        self.assertEqual(next(t for t in self.service.list_tasks() if t.id == task.id).labels, ())
        self.service.delete_task(task.id)
        catalogs.delete("prioridade", priority["id_prioridade"])

    def test_catalog_access_is_scoped_to_project(self) -> None:
        denied = CatalogService(self.connection, self.contexts[1])
        for operation in (
            lambda: denied.list_records("categoria"),
            lambda: denied.save("categoria", {"nome": "Sem acesso", "descricao": ""}),
            lambda: denied.delete("categoria", 1),
        ):
            with self.assertRaises(PermissionError):
                operation()

    def test_comments_preserve_author_and_scope(self) -> None:
        task = self.service.create_task(title="Comentar", status_id=1, priority_id=1)
        details = TaskDetailsService(self.connection, self.context)
        details.save_comment(task.id, "Primeiro comentário com 'aspas' e [texto]")
        snapshot = details.details(task.id)
        comment = snapshot.comments[0]
        self.assertEqual(comment.author_id, snapshot.author_id)
        details.save_comment(task.id, "Comentário revisado", comment.id)
        self.assertEqual(details.details(task.id).comments[0].text, "Comentário revisado")
        members = ParticipantService(self.connection, self.context)
        other_id = members.create_member(name="Outra pessoa", email="outra@test.invalid", username="outra_pessoa", role="colaborador")
        other_comment = self.connection.execute(sql.SQL("""
            INSERT INTO {} (id_tarefa, id_projeto, id_autor, texto)
            VALUES (%s, %s, %s, 'De outra pessoa') RETURNING id_comentario
        """).format(sql.Identifier(self.context.schema, "comentario")), (task.id, self.context.project_id, other_id)).fetchone()[0]
        with self.assertRaises(PermissionError):
            details.save_comment(task.id, "Não autorizado", other_comment)
        with self.assertRaises(PermissionError):
            details.delete_comment(task.id, other_comment)
        denied = TaskDetailsService(self.connection, self.contexts[1])
        with self.assertRaises(PermissionError):
            denied.details(task.id)
        with self.assertRaises(ValueError):
            details.save_comment(task.id, "   ")
        details.delete_comment(task.id, comment.id)
        self.service.delete_task(task.id)  # Cascades comments, never their authors.
        members.remove_member(other_id)
        members.delete_participant(other_id)

    def test_label_links_and_dependency_cycles(self) -> None:
        tasks = [self.service.create_task(title=name, status_id=1, priority_id=1) for name in ("A", "B", "C")]
        a, b, c = (task.id for task in tasks)
        details = TaskDetailsService(self.connection, self.context)
        catalogs = CatalogService(self.connection, self.context)
        labels = [catalogs.save("label", {"nome": name, "cor": ""})["id_label"] for name in ("Label A", "Label B")]
        details.save_label(a, labels[0])
        details.save_label(a, labels[1], labels[0])
        self.assertEqual([label.id for label in details.details(a).labels], [labels[1]])
        with self.assertRaises(ValueError):
            details.save_label(a, labels[1])
        details.delete_label(a, labels[1])
        self.assertEqual(details.details(a).labels, [])
        details.save_dependency(a, b, "incoming")  # B -> A
        with self.assertRaises(ValueError):
            self.service.update_task(task_id=a, title="A", status_id=3, priority_id=1)
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.connection.execute(
                sql.SQL("UPDATE {} SET id_status = 3 WHERE id_tarefa = %s").format(
                    sql.Identifier(self.context.schema, "tarefa")
                ),
                (a,),
            )
        self.service.update_task(task_id=b, title="B", status_id=3, priority_id=1)
        self.service.update_task(task_id=a, title="A", status_id=3, priority_id=1)
        details.save_dependency(a, c, "outgoing")  # A -> C
        with self.assertRaises(ValueError):
            details.save_dependency(c, b, "outgoing")  # C -> B closes the cycle.
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.connection.execute(sql.SQL("INSERT INTO {} VALUES (%s, %s)").format(
                sql.Identifier(self.context.schema, "dependencia_tarefa")), (c, b))
        with self.assertRaises(ValueError):
            details.save_dependency(a, a, "incoming")
        details.save_dependency(a, b, "outgoing", TaskDependency(b, a))
        self.assertIn(TaskDependency(a, b), details.details(a).dependencies)
        details.delete_dependency(a, TaskDependency(a, b))
        details.delete_dependency(a, TaskDependency(a, c))
        self.assertEqual(details.details(a).dependencies, [])
        for task in tasks:
            self.service.delete_task(task.id)
        for label_id in labels:
            catalogs.delete("label", label_id)

    def test_concurrent_opposite_dependencies_do_not_create_cycle(self) -> None:
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from time import sleep

        a, b = [self.service.create_task(title=name, status_id=1, priority_id=1).id for name in ("Concorrente A", "Concorrente B")]
        query = sql.SQL("INSERT INTO {} (id_tarefa_bloqueadora, id_tarefa_bloqueada) VALUES (%s, %s)").format(
            sql.Identifier(self.context.schema, "dependencia_tarefa"))
        started = Event()

        def reverse_edge():
            try:
                with psycopg.connect(self.dsn) as second:
                    started.set()
                    second.execute(query, (b, a))
            except psycopg.errors.CheckViolation:
                return "rejected"
            return "inserted"

        with psycopg.connect(self.dsn) as first, ThreadPoolExecutor(max_workers=1) as executor:
            first.execute(query, (a, b))
            future = executor.submit(reverse_edge)
            try:
                self.assertTrue(started.wait(5))
                sleep(0.1)
            finally:
                first.commit()
            self.assertEqual(future.result(timeout=10), "rejected")
        self.service.delete_task(a)
        self.service.delete_task(b)

    def test_embeddings_cache_ranking_stale_text_and_project_scope(self) -> None:
        class Backend(LocalEmbeddings):
            calls = 0

            def encode(self, texts):
                self.calls += 1
                return [[1.0, 0.0] + [0.0] * (DIMENSIONS - 2) if "login" in text else
                        [0.0, 1.0] + [0.0] * (DIMENSIONS - 2) for text in texts]

        backend = Backend()
        service = EmbeddingService(self.connection, self.context, backend)
        tasks = [self.service.create_task(title=title, status_id=1, priority_id=1)
                 for title in ("login usuário", "login senha", "cores interface")]
        a, b, c = (task.id for task in tasks)
        first = service.search(a)
        self.assertEqual([row.id for row in first.tasks][:2], [b, c])
        self.assertAlmostEqual(first.tasks[0].score, 1)
        self.assertNotIn(a, [row.id for row in first.tasks])
        calls = backend.calls
        self.assertEqual(service.search(a).indexed, 0)
        self.assertEqual(backend.calls, calls)
        # Direct SQL writers also invalidate results: source text is checked in SQL.
        self.connection.execute(sql.SQL("UPDATE {} SET descricao = 'Texto mudou' WHERE id_tarefa = %s").format(
            sql.Identifier(self.context.schema, "tarefa")), (b,))
        with service.operation():
            rows = service.repository.similar(self.context.project_id, a, MODEL_KEY, DIMENSIONS)
            self.assertNotIn(b, [row[0] for row in rows])
        self.assertEqual(service.search(a).indexed, 1)
        # Old vectors of another dimension must not reach the cosine operator.
        self.connection.execute(sql.SQL("UPDATE {} SET vetor = '[1,0]' WHERE id_tarefa = %s").format(
            sql.Identifier(self.context.schema, "embedding_tarefa")), (c,))
        self.assertEqual(service.search(a).indexed, 1)
        denied = EmbeddingService(self.connection, self.contexts[1], backend)
        with self.assertRaises(PermissionError):
            denied.search(a)
        for task in tasks:
            self.service.delete_task(task.id)
        count = self.connection.execute(sql.SQL("SELECT count(*) FROM {} WHERE id_tarefa = ANY(%s)").format(
            sql.Identifier(self.context.schema, "embedding_tarefa")), ([a, b, c],)).fetchone()[0]
        self.assertEqual(count, 0)

    def test_embedding_does_not_store_text_edited_during_inference(self) -> None:
        task = self.service.create_task(title="Antes da geração", status_id=1, priority_id=1)
        context, dsn = self.context, self.dsn

        class ConcurrentEdit(LocalEmbeddings):
            def encode(self, texts):
                with psycopg.connect(dsn) as other:
                    other.execute(sql.SQL("UPDATE {} SET titulo = 'Editada durante a geração' WHERE id_tarefa = %s").format(
                        sql.Identifier(context.schema, "tarefa")), (task.id,))
                return [[1.0] + [0.0] * (DIMENSIONS - 1) for _ in texts]

        service = EmbeddingService(self.connection, context, ConcurrentEdit())
        with self.assertRaisesRegex(RuntimeError, "mudou durante"):
            service.search(task.id)
        row = self.connection.execute(sql.SQL("SELECT id_embedding FROM {} WHERE id_tarefa = %s").format(
            sql.Identifier(context.schema, "embedding_tarefa")), (task.id,)).fetchone()
        self.assertIsNone(row)
        self.service.delete_task(task.id)

    def test_embedding_manual_lifecycle_and_version_checked_deletion(self) -> None:
        class Backend(LocalEmbeddings):
            calls = 0

            def encode(self, texts):
                self.calls += 1
                return [[1.0] + [0.0] * (DIMENSIONS - 1) for _ in texts]

        backend = Backend()
        embeddings = EmbeddingService(self.connection, self.context, backend)
        task = self.service.create_task(title="Vetor manual", description="Texto com 'aspas' e acentuação", status_id=1, priority_id=1)
        self.addCleanup(self.service.delete_task, task.id)
        missing = embeddings.info(task.id)
        self.assertIsNone(missing.id)
        self.assertFalse(missing.current)
        self.assertEqual(backend.calls, 0)
        first = embeddings.generate(task.id)
        self.assertTrue(first.current)
        self.assertEqual((first.task_id, first.model, first.dimensions), (task.id, MODEL_KEY, DIMENSIONS))
        self.assertEqual(first.source, task.title + "\n\n" + task.description)
        second = embeddings.generate(task.id)
        self.assertEqual(first.id, second.id)
        self.assertNotEqual(first.generated_at, second.generated_at)
        self.assertEqual(backend.calls, 2)
        with self.assertRaisesRegex(RuntimeError, "mudou"):
            embeddings.delete(first)
        self.assertEqual(embeddings.info(task.id), second)
        embeddings.delete(second)
        self.assertIsNone(embeddings.info(task.id).id)
        self.assertEqual(next(t for t in self.service.list_tasks() if t.id == task.id), task)
        with self.assertRaises(ValueError):
            embeddings.delete(missing)
        self.assertEqual(self.connection.info.transaction_status, TransactionStatus.IDLE)

    def test_embedding_metadata_detects_text_model_and_dimension_changes(self) -> None:
        class Backend(LocalEmbeddings):
            def encode(self, texts):
                return [[1.0] + [0.0] * (DIMENSIONS - 1) for _ in texts]

        embeddings = EmbeddingService(self.connection, self.context, Backend())
        task = self.service.create_task(title="Versão inicial", status_id=1, priority_id=1)
        self.addCleanup(self.service.delete_task, task.id)
        embeddings.generate(task.id)
        self.service.update_task(task_id=task.id, title="Texto alterado", description="Nova descrição", status_id=1, priority_id=1)
        self.assertFalse(embeddings.info(task.id).current)
        updated = embeddings.generate(task.id)
        self.assertEqual(updated.source, "Texto alterado\n\nNova descrição")
        table = sql.Identifier(self.context.schema, "embedding_tarefa")
        self.connection.execute(sql.SQL("UPDATE {} SET modelo = 'legado' WHERE id_tarefa = %s").format(table), (task.id,))
        self.assertFalse(embeddings.info(task.id).current)
        self.connection.execute(sql.SQL("UPDATE {} SET modelo = %s, vetor = '[1,0]' WHERE id_tarefa = %s").format(table), (MODEL_KEY, task.id))
        info = embeddings.info(task.id)
        self.assertEqual(info.dimensions, 2)
        self.assertFalse(info.current)
        self.assertTrue(embeddings.generate(task.id).current)
        self.connection.execute(sql.SQL("UPDATE {} SET texto_origem = NULL WHERE id_tarefa = %s").format(table), (task.id,))
        self.assertFalse(embeddings.info(task.id).current)

    def test_embedding_generation_failure_or_cancellation_preserves_previous_vector(self) -> None:
        cancelled = Event()

        class Backend(LocalEmbeddings):
            mode = "normal"

            def encode(self, texts):
                if self.mode == "fail":
                    raise RuntimeError("Modelo indisponível")
                if self.mode == "cancel":
                    cancelled.set()
                return [[1.0] + [0.0] * (DIMENSIONS - 1) for _ in texts]

        backend = Backend()
        embeddings = EmbeddingService(self.connection, self.context, backend)
        task = self.service.create_task(title="Preservar vetor", status_id=1, priority_id=1)
        self.addCleanup(self.service.delete_task, task.id)
        original = embeddings.generate(task.id)
        backend.mode = "fail"
        with self.assertRaisesRegex(RuntimeError, "indisponível"):
            embeddings.generate(task.id)
        self.assertEqual(embeddings.info(task.id), original)
        cancelled.set()
        self.assertIsNone(embeddings.generate(task.id, cancelled))
        cancelled.clear()
        backend.mode = "cancel"
        self.assertIsNone(embeddings.generate(task.id, cancelled))
        self.assertEqual(embeddings.info(task.id), original)

    def test_embedding_manual_generation_rejects_concurrent_text_edit(self) -> None:
        task = self.service.create_task(title="Antes do vetor", status_id=1, priority_id=1)
        self.addCleanup(self.service.delete_task, task.id)
        context, dsn = self.context, self.dsn

        class ConcurrentEdit(LocalEmbeddings):
            def encode(self, texts):
                with psycopg.connect(dsn) as other:
                    other.execute(sql.SQL("UPDATE {} SET titulo = 'Mudou durante a geração' WHERE id_tarefa = %s").format(
                        sql.Identifier(context.schema, "tarefa")), (task.id,))
                return [[1.0] + [0.0] * (DIMENSIONS - 1)]

        embeddings = EmbeddingService(self.connection, self.context, ConcurrentEdit())
        with self.assertRaisesRegex(RuntimeError, "mudou durante"):
            embeddings.generate(task.id)
        self.assertIsNone(embeddings.info(task.id).id)

    def test_embedding_manual_operations_check_task_and_project_access(self) -> None:
        task = self.service.create_task(title="Acesso aos vetores", status_id=1, priority_id=1)
        self.addCleanup(self.service.delete_task, task.id)

        class Backend(LocalEmbeddings):
            def encode(self, texts):
                return [[1.0] + [0.0] * (DIMENSIONS - 1)]

        embeddings = EmbeddingService(self.connection, self.context, Backend())
        info = embeddings.generate(task.id)
        denied = EmbeddingService(self.connection, self.contexts[1], Backend())
        for operation in (lambda: denied.info(task.id), lambda: denied.generate(task.id), lambda: denied.delete(info)):
            with self.assertRaises(PermissionError):
                operation()
        with self.assertRaises(LookupError):
            embeddings.info(-1)
        with self.assertRaises(LookupError):
            embeddings.generate(-1)
        self.assertEqual(embeddings.info(task.id), info)

    def test_reports_count_each_task_once_and_exclude_done_from_workload(self) -> None:
        reports = ReportService(self.connection, self.context)
        tasks = [self.service.create_task(title=f"Relatório {i}", status_id=status, priority_id=priority)
                 for i, (status, priority) in enumerate(((1, 1), (1, 1), (2, 2), (3, 1)))]
        for task in tasks:
            self.addCleanup(self.service.delete_task, task.id)
        distribution = reports.run("distribution")
        self.assertEqual(distribution.total, 4)
        self.assertEqual({row.dimensions: row.count for row in distribution.rows}, {
            ("pendente", "baixa"): 2, ("em andamento", "média"): 1, ("concluída", "baixa"): 1,
        })
        workload = reports.run("workload")
        self.assertEqual(workload.total, 3)
        self.assertEqual({row.dimensions: row.count for row in workload.rows}, {
            ("Sem responsável", "baixa"): 2, ("Sem responsável", "média"): 1,
        })
        self.assertEqual(self.connection.info.transaction_status, TransactionStatus.IDLE)

    def test_completed_report_includes_last_day_and_respects_stage_and_timezone(self) -> None:
        start, end = date(2026, 10, 1), date(2026, 10, 31)
        lower = datetime.combine(start, time.min).astimezone()
        upper = datetime.combine(end + timedelta(days=1), time.min).astimezone()
        timestamps = (lower, upper - timedelta(microseconds=1), upper, lower - timedelta(microseconds=1))
        for index, timestamp in enumerate(timestamps):
            task = self.service.create_task(title=f"Data de relatório {index}", status_id=3, priority_id=1)
            self.addCleanup(self.service.delete_task, task.id)
            self.connection.execute(sql.SQL("UPDATE {} SET concluida_em = %s WHERE id_tarefa = %s").format(
                sql.Identifier(self.context.schema, "tarefa")), (timestamp, task.id))
        self.connection.execute("SET TIME ZONE 'Pacific/Auckland'")
        try:
            report = ReportService(self.connection, self.context).run("completed", start, end)
            self.assertEqual(report.total, 2)
            self.assertEqual(report.rows[0].dimensions, ("Sem responsável",))
            self.assertEqual((report.start, report.end), (start, end))
        finally:
            self.connection.execute("RESET TIME ZONE")

    def test_reports_validate_period_and_deny_other_projects(self) -> None:
        self.assertEqual(previous_month(date(2026, 1, 5)), (date(2025, 12, 1), date(2025, 12, 31)))
        self.assertEqual(previous_month(date(2024, 3, 1)), (date(2024, 2, 1), date(2024, 2, 29)))
        reports = ReportService(self.connection, self.context)
        for key, start, end in (("unknown", None, None), ("completed", None, None),
                                ("completed", date(2026, 2, 2), date(2026, 2, 1))):
            with self.assertRaises(ValueError):
                reports.run(key, start, end)
        denied = ReportService(self.connection, self.contexts[1])
        for key in ("distribution", "workload", "completed"):
            with self.assertRaises(PermissionError):
                denied.run(key, date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual(reports.run("distribution").rows, [])

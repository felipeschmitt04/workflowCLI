import psycopg
from psycopg import sql

from ..models.task_details import TaskComment, TaskDependency, TaskLabel


class TaskDetailsRepository:
    def __init__(self, connection: psycopg.Connection, schema: str) -> None:
        self.connection = connection
        self.schema = schema

    def table(self, name: str) -> sql.Identifier:
        return sql.Identifier(self.schema, name)

    def current_author(self, project_id: int) -> int:
        row = self.connection.execute("""
            SELECT u.id_participante FROM public.participante u
            JOIN public.participante_projeto pp USING (id_participante)
            WHERE u.usuario_banco = session_user AND pp.id_projeto = %s
        """, (project_id,)).fetchone()
        if row is None:
            raise PermissionError("A identidade atual não pertence a este projeto.")
        return row[0]

    def list_comments(self, task_id: int, project_id: int) -> list[TaskComment]:
        rows = self.connection.execute(sql.SQL("""
            SELECT c.id_comentario, c.texto, c.id_autor, u.nome, c.criado_em
            FROM {} c JOIN public.participante u ON u.id_participante = c.id_autor
            WHERE c.id_tarefa = %s AND c.id_projeto = %s
            ORDER BY c.criado_em, c.id_comentario
        """).format(self.table("comentario")), (task_id, project_id)).fetchall()
        return [TaskComment(*row) for row in rows]

    def save_comment(self, task_id: int, project_id: int, author_id: int, text: str, comment_id: int | None) -> None:
        if comment_id is None:
            self.connection.execute(sql.SQL("""
                INSERT INTO {} (id_tarefa, id_projeto, id_autor, texto) VALUES (%s, %s, %s, %s)
            """).format(self.table("comentario")), (task_id, project_id, author_id, text))
        else:
            cursor = self.connection.execute(sql.SQL("""
                UPDATE {} SET texto = %s
                WHERE id_comentario = %s AND id_tarefa = %s AND id_projeto = %s AND id_autor = %s
            """).format(self.table("comentario")), (text, comment_id, task_id, project_id, author_id))
            if cursor.rowcount == 0:
                raise PermissionError("O comentário não existe mais ou pertence a outra pessoa.")

    def delete_comment(self, task_id: int, project_id: int, author_id: int, comment_id: int) -> None:
        cursor = self.connection.execute(sql.SQL("""
            DELETE FROM {} WHERE id_comentario = %s AND id_tarefa = %s AND id_projeto = %s AND id_autor = %s
        """).format(self.table("comentario")), (comment_id, task_id, project_id, author_id))
        if cursor.rowcount == 0:
            raise PermissionError("O comentário não existe mais ou pertence a outra pessoa.")

    def list_labels(self, task_id: int) -> tuple[list[TaskLabel], list[TaskLabel]]:
        rows = self.connection.execute(sql.SQL("""
            SELECT l.id_label, l.nome, l.cor, tl.id_tarefa IS NOT NULL
            FROM {} l LEFT JOIN {} tl ON tl.id_label = l.id_label AND tl.id_tarefa = %s
            ORDER BY l.nome, l.id_label
        """).format(self.table("label"), self.table("tarefa_label")), (task_id,)).fetchall()
        assigned, available = [], []
        for label_id, name, color, linked in rows:
            (assigned if linked else available).append(TaskLabel(label_id, name, color))
        return assigned, available

    def save_label(self, task_id: int, label_id: int, previous_id: int | None) -> None:
        if previous_id is None:
            self.connection.execute(sql.SQL("INSERT INTO {} (id_tarefa, id_label) VALUES (%s, %s)").format(
                self.table("tarefa_label")), (task_id, label_id))
        else:
            cursor = self.connection.execute(sql.SQL("UPDATE {} SET id_label = %s WHERE id_tarefa = %s AND id_label = %s").format(
                self.table("tarefa_label")), (label_id, task_id, previous_id))
            if cursor.rowcount == 0:
                raise LookupError("A associação não existe mais. Atualize os detalhes.")

    def delete_label(self, task_id: int, label_id: int) -> None:
        cursor = self.connection.execute(sql.SQL("DELETE FROM {} WHERE id_tarefa = %s AND id_label = %s").format(
            self.table("tarefa_label")), (task_id, label_id))
        if cursor.rowcount == 0:
            raise LookupError("A associação não existe mais. Atualize os detalhes.")

    def list_dependencies(self, task_id: int) -> list[TaskDependency]:
        rows = self.connection.execute(sql.SQL("""
            SELECT id_tarefa_bloqueadora, id_tarefa_bloqueada FROM {}
            WHERE id_tarefa_bloqueadora = %s OR id_tarefa_bloqueada = %s
            ORDER BY id_tarefa_bloqueadora, id_tarefa_bloqueada
        """).format(self.table("dependencia_tarefa")), (task_id, task_id)).fetchall()
        return [TaskDependency(*row) for row in rows]

    def require_dependency_guard(self) -> None:
        row = self.connection.execute("""
            SELECT 1 FROM pg_catalog.pg_trigger t
            JOIN pg_catalog.pg_class c ON c.oid = t.tgrelid
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = %s AND c.relname = 'dependencia_tarefa'
              AND t.tgname = 'dependencia_validar_ciclo' AND NOT t.tgisinternal
              AND t.tgenabled IN ('O', 'A')
        """, (self.schema,)).fetchone()
        if row is None:
            raise RuntimeError("Atualize a estrutura do banco conforme o README antes de criar ou editar dependências.")

    def save_dependency(self, blocker_id: int, blocked_id: int, previous: TaskDependency | None) -> None:
        if previous is None:
            self.connection.execute(sql.SQL("""
                INSERT INTO {} (id_tarefa_bloqueadora, id_tarefa_bloqueada) VALUES (%s, %s)
            """).format(self.table("dependencia_tarefa")), (blocker_id, blocked_id))
        else:
            cursor = self.connection.execute(sql.SQL("""
                UPDATE {} SET id_tarefa_bloqueadora = %s, id_tarefa_bloqueada = %s
                WHERE id_tarefa_bloqueadora = %s AND id_tarefa_bloqueada = %s
            """).format(self.table("dependencia_tarefa")),
                (blocker_id, blocked_id, previous.blocker_id, previous.blocked_id))
            if cursor.rowcount == 0:
                raise LookupError("A dependência não existe mais. Atualize os detalhes.")

    def delete_dependency(self, dependency: TaskDependency) -> None:
        cursor = self.connection.execute(sql.SQL("""
            DELETE FROM {} WHERE id_tarefa_bloqueadora = %s AND id_tarefa_bloqueada = %s
        """).format(self.table("dependencia_tarefa")), (dependency.blocker_id, dependency.blocked_id))
        if cursor.rowcount == 0:
            raise LookupError("A dependência não existe mais. Atualize os detalhes.")

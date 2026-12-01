import psycopg
from psycopg import sql

from ..context import ProjectContext
from ..models.project import Project
from .admin_repository import AdminRepository, PROJECT_TABLES


class ProjectRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        self.connection = connection

    def list_projects(self) -> list[Project]:
        rows = self.connection.execute("""
            SELECT p.id_projeto, p.nome, p.nome_schema, p.caminho_raiz, p.descricao
            FROM public.projeto AS p
            JOIN public.participante_projeto AS pp USING (id_projeto)
            JOIN public.participante AS u USING (id_participante)
            JOIN pg_catalog.pg_namespace AS n ON n.nspname = p.nome_schema
            WHERE p.ativo AND u.usuario_banco = session_user
            ORDER BY p.nome, p.id_projeto
        """).fetchall()
        return [Project(*row) for row in rows]

    def find(self, context: ProjectContext, *, for_update: bool = False) -> Project | None:
        query = """
            SELECT id_projeto, nome, nome_schema, caminho_raiz, descricao
            FROM public.projeto WHERE id_projeto = %s AND nome_schema = %s
        """
        if for_update:
            query += " FOR UPDATE"
        row = self.connection.execute(
            query,
            (context.project_id, context.schema),
        ).fetchone()
        return Project(*row) if row is not None else None

    def find_by_root(self, root: str) -> Project | None:
        row = self.connection.execute(
            """
            SELECT id_projeto, nome, nome_schema, caminho_raiz, descricao
            FROM public.projeto WHERE caminho_raiz = %s
            """,
            (root,),
        ).fetchone()
        return Project(*row) if row is not None else None

    def exists(self, context: ProjectContext) -> bool:
        row = self.connection.execute(
            """
            SELECT 1 FROM public.projeto
            WHERE id_projeto = %s AND nome_schema = %s
            """,
            (context.project_id, context.schema),
        ).fetchone()
        return row is not None

    def get(self, context: ProjectContext, *, for_update: bool = False) -> Project:
        project = self.find(context, for_update=for_update)
        if project is None:
            raise LookupError("Projeto não encontrado. Atualize a lista.")
        return project

    def create(
        self,
        *,
        name: str,
        schema: str,
        root: str,
        description: str | None,
    ) -> Project:
        row = self.connection.execute(
            """
            INSERT INTO public.projeto (nome, nome_schema, caminho_raiz, descricao)
            VALUES (%s, %s, %s, %s)
            RETURNING id_projeto, nome, nome_schema, caminho_raiz, descricao
            """,
            (name, schema, root, description),
        ).fetchone()
        if row is None:
            raise RuntimeError("O PostgreSQL não retornou o projeto criado.")
        return Project(*row)

    def provision(self, context: ProjectContext) -> None:
        self.connection.execute(
            "SELECT public.criar_schema_projeto(%s, %s)",
            (context.schema, context.project_id),
        )

    def update(self, context: ProjectContext, name: str, description: str | None) -> Project:
        row = self.connection.execute("""
            UPDATE public.projeto SET nome = %s, descricao = %s
            WHERE id_projeto = %s AND nome_schema = %s
            RETURNING id_projeto, nome, nome_schema, caminho_raiz, descricao
        """, (name, description, context.project_id, context.schema)).fetchone()
        if row is None:
            raise LookupError("Projeto não encontrado. Atualize a lista.")
        return Project(*row)

    def delete(self, context: ProjectContext) -> None:
        tables = [sql.Identifier(schema, name)
                  for schema, name in AdminRepository(self.connection).all_tables()
                  if schema == context.schema and name in PROJECT_TABLES]
        if tables:
            self.connection.execute(sql.SQL("DROP TABLE {} RESTRICT").format(sql.SQL(", ").join(tables)))
        self.connection.execute(sql.SQL("DROP SCHEMA {} RESTRICT").format(sql.Identifier(context.schema)))
        self.connection.execute("DELETE FROM public.participante_projeto WHERE id_projeto = %s", (context.project_id,))
        cursor = self.connection.execute(
            "DELETE FROM public.projeto WHERE id_projeto = %s AND nome_schema = %s",
            (context.project_id, context.schema),
        )
        if cursor.rowcount != 1:
            raise LookupError("Projeto não encontrado. Atualize a lista.")

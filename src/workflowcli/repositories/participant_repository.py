import psycopg


class ParticipantRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        self.connection = connection

    def list_project_members(
            self, project_id: int
    ) -> list[tuple[int, str, str, str]]:
        with self.connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT u.id_participante, u.nome, u.email, pp.papel
                FROM public.participante AS u
                JOIN public.participante_projeto AS pp USING (id_participante)
                WHERE pp.id_projeto = %s
                ORDER BY u.nome ASC
                """,
                (project_id,),
            )
            return cursor.fetchall()

    def list_catalog(self) -> list[tuple[int, str, str, str]]:
        with self.connection.cursor() as cursor:
            cursor.execute("""
                SELECT id_participante, nome, email, nome_usuario
                FROM public.participante ORDER BY nome, id_participante
            """)
            return cursor.fetchall()

    def list_available(self, project_id: int) -> list[tuple[int, str, str, str]]:
        with self.connection.cursor() as cursor:
            cursor.execute("""
                SELECT u.id_participante, u.nome, u.email, u.nome_usuario
                FROM public.participante AS u
                WHERE NOT EXISTS (
                    SELECT 1 FROM public.participante_projeto AS pp
                    WHERE pp.id_participante = u.id_participante AND pp.id_projeto = %s
                ) ORDER BY u.nome, u.id_participante
            """, (project_id,))
            return cursor.fetchall()

    def get_participant(self, participant_id: int) -> tuple[int, str, str, str]:
        with self.connection.cursor() as cursor:
            cursor.execute("""
                SELECT id_participante, nome, email, nome_usuario
                FROM public.participante WHERE id_participante = %s
            """, (participant_id,))
            row = cursor.fetchone()
        if row is None:
            raise LookupError("Participante não encontrado. Atualize a lista.")
        return row

    def create(self, name: str, email: str, username: str) -> int:
        with self.connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO public.participante (nome, email, nome_usuario)
                VALUES (%s, %s, %s) RETURNING id_participante
            """, (name, email, username))
            row = cursor.fetchone()
        if row is None:
            raise RuntimeError("O PostgreSQL não retornou o participante criado.")
        return row[0]

    def upsert_current_identity(self, name: str, email: str, username: str) -> int:
        with self.connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id_participante
                FROM public.participante
                WHERE usuario_banco = session_user
                FOR UPDATE
                """
            )
            current = cursor.fetchone()
            if current is not None:
                cursor.execute(
                    """
                    UPDATE public.participante
                    SET nome = %s, email = %s, nome_usuario = %s
                    WHERE id_participante = %s
                    RETURNING id_participante
                    """,
                    (name, email, username, current[0]),
                )
                row = cursor.fetchone()
                if row is None:
                    raise RuntimeError("A identidade atual não pôde ser atualizada.")
                return row[0]
            cursor.execute(
                """
                INSERT INTO public.participante (nome, email, nome_usuario, usuario_banco)
                VALUES (%s, %s, %s, session_user)
                ON CONFLICT (email) DO UPDATE
                    SET nome = EXCLUDED.nome,
                        nome_usuario = EXCLUDED.nome_usuario,
                        usuario_banco = session_user
                    WHERE participante.usuario_banco IS NULL
                       OR participante.usuario_banco = session_user
                RETURNING id_participante
                """,
                (name, email, username),
            )
            row = cursor.fetchone()
        if row is None:
            raise PermissionError("O e-mail pertence a outra identidade do banco.")
        return row[0]

    def update(self, participant_id: int, name: str, email: str, username: str) -> None:
        with self.connection.cursor() as cursor:
            cursor.execute("""
                UPDATE public.participante SET nome = %s, email = %s, nome_usuario = %s
                WHERE id_participante = %s
            """, (name, email, username, participant_id))
            if cursor.rowcount == 0:
                raise LookupError("Participante não encontrado. Atualize a lista.")

    def add_membership(self, participant_id: int, project_id: int, role: str) -> None:
        with self.connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO public.participante_projeto (id_participante, id_projeto, papel)
                VALUES (%s, %s, %s)
            """, (participant_id, project_id, role))

    def update_role(self, participant_id: int, project_id: int, role: str) -> None:
        with self.connection.cursor() as cursor:
            cursor.execute("""
                UPDATE public.participante_projeto SET papel = %s
                WHERE id_participante = %s AND id_projeto = %s
            """, (role, participant_id, project_id))
            if cursor.rowcount == 0:
                raise LookupError("Este participante não pertence mais ao projeto.")

    def is_current_user(self, participant_id: int) -> bool:
        with self.connection.cursor() as cursor:
            cursor.execute("""
                SELECT 1 FROM public.participante
                WHERE id_participante = %s AND usuario_banco = session_user
            """, (participant_id,))
            return cursor.fetchone() is not None

    def remove_membership(self, participant_id: int, project_id: int) -> None:
        with self.connection.cursor() as cursor:
            cursor.execute("""
                DELETE FROM public.participante_projeto
                WHERE id_participante = %s AND id_projeto = %s
            """, (participant_id, project_id))
            if cursor.rowcount == 0:
                raise LookupError("Este participante não pertence mais ao projeto.")

    def delete(self, participant_id: int) -> None:
        with self.connection.cursor() as cursor:
            cursor.execute("DELETE FROM public.participante WHERE id_participante = %s", (participant_id,))
            if cursor.rowcount == 0:
                raise LookupError("Participante não encontrado. Atualize a lista.")

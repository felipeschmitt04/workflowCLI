"""Reproducible Portuguese semantic checks with the real cached model.

Run from the project root. --postgres creates and removes a disposable database;
it never creates tasks, schemas or vectors in the configured application database.
"""
import argparse
from datetime import datetime, timezone
import json
from math import isclose, sqrt
from pathlib import Path
from uuid import uuid4

from workflowcli.embeddings import DIMENSIONS, MODEL_NAME, LocalEmbeddings


# Each anchor has two independently worded tasks about the same topic.
CASES = {
    "acesso": (
        ("Implementar login de usuários", "Permitir acesso ao sistema usando e-mail e senha."),
        ("Criar autenticação com credenciais", "Validar o usuário e sua senha antes de entrar na aplicação."),
        ("Desenvolver tela de entrada", "Autenticar a pessoa antes de liberar o acesso ao sistema."),
    ),
    "recuperacao_senha": (
        ("Recuperar senha esquecida", "Enviar um link para redefinir a senha de acesso por e-mail."),
        ("Implementar redefinição de senha", "Permitir que a pessoa escolha uma nova senha quando esquecer a antiga."),
        ("Restaurar acesso à conta", "Gerar um token temporário para trocar a senha perdida."),
    ),
    "relatorios": (
        ("Relatório de tarefas concluídas", "Contar entregas por responsável e mostrar os totais em um gráfico de barras."),
        ("Exibir produtividade da equipe", "Apresentar a quantidade de atividades finalizadas por participante."),
        ("Consultar totais de conclusões", "Agrupar tarefas encerradas por desenvolvedor usando COUNT e GROUP BY."),
    ),
    "backup": (
        ("Criar backup automático do PostgreSQL", "Copiar os dados do banco toda noite para permitir recuperação após falhas."),
        ("Agendar cópia de segurança da base", "Salvar periodicamente um dump para restaurar as informações em caso de perda."),
        ("Proteger os dados contra perda", "Gerar diariamente um arquivo de backup do banco e testar sua restauração."),
    ),
    "aparencia": (
        ("Ajustar as cores da interface", "Melhorar a paleta do tema escuro e o contraste dos botões e painéis."),
        ("Personalizar tema visual", "Escolher cores para os fundos e textos das telas do terminal."),
        ("Revisar contraste da TUI", "Harmonizar as cores dos campos, menus e botões da aplicação."),
    ),
    "dependencias": (
        ("Impedir ciclos entre tarefas", "Recusar uma dependência quando a tarefa voltar a bloquear a si mesma indiretamente."),
        ("Validar grafo de dependências", "Não permitir relações circulares de bloqueio entre atividades."),
        ("Detectar bloqueios circulares", "Percorrer as relações entre tarefas para rejeitar ciclos antes de salvar."),
    ),
    "anexos": (
        ("Anexar documentos às tarefas", "Permitir o envio de arquivos PDF e imagens como anexos de uma atividade."),
        ("Implementar upload de arquivos", "Receber documentos e associá-los à tarefa selecionada."),
        ("Adicionar comprovantes à atividade", "Vincular arquivos e documentos enviados pelo usuário como anexos."),
    ),
    "notificacoes": (
        ("Avisar sobre prazos próximos", "Enviar lembretes por e-mail antes do vencimento das tarefas."),
        ("Notificar entregas atrasadas", "Alertar os responsáveis quando o prazo de uma atividade terminar."),
        ("Criar lembretes de vencimento", "Disparar avisos aos participantes sobre atividades perto da data limite."),
    ),
}


class MeasuredBackend(LocalEmbeddings):
    def __init__(self):
        super().__init__(allow_download=False)
        self.calls = 0

    def encode(self, texts):
        self.calls += 1
        return super().encode(texts)


def cosine(left, right):
    return sum(a * b for a, b in zip(left, right, strict=True))


def check_postgres(backend, records, vectors):
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict

    from workflowcli.config import DatabaseConfig
    from workflowcli.context import ProjectContext
    from workflowcli.repositories.admin_repository import AdminRepository
    from workflowcli.services.embedding_service import EmbeddingService
    from workflowcli.services.task_service import TaskService

    options = conninfo_to_dict(DatabaseConfig.from_environment().dsn)
    options.setdefault("connect_timeout", "5")
    database = "workflowcli_semantic_check_" + uuid4().hex
    result = {}
    with psycopg.connect(**options, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        try:
            with psycopg.connect(**(options | {"dbname": database}), autocommit=True) as connection:
                AdminRepository(connection).setup()
                participant = connection.execute("""
                    INSERT INTO public.participante (nome, email, nome_usuario, usuario_banco)
                    VALUES ('Validação', 'validacao@example.invalid', 'validacao', session_user)
                    RETURNING id_participante
                """).fetchone()[0]
                contexts = []
                for schema in ("semantic_own", "semantic_other"):
                    project = connection.execute("""
                        INSERT INTO public.projeto (nome, nome_schema, caminho_raiz)
                        VALUES (%s, %s, %s) RETURNING id_projeto
                    """, (schema, schema, f"/validation/{schema}")).fetchone()[0]
                    connection.execute("SELECT public.criar_schema_projeto(%s, %s)", (schema, project))
                    connection.execute("INSERT INTO public.participante_projeto (id_participante, id_projeto) VALUES (%s, %s)",
                                       (participant, project))
                    contexts.append(ProjectContext(project, schema))
                tasks = TaskService(connection, contexts[0])
                saved = [tasks.create_task(title=title, description=description, status_id=1, priority_id=1)
                         for _, title, description in records]
                embeddings = EmbeddingService(connection, contexts[0], backend)
                first = embeddings.search(saved[0].id)
                assert first.indexed == len(records) and first.pending == 0
                assert saved[0].id not in [row.id for row in first.tasks]
                assert len(first.tasks) == 10
                assert [row.score for row in first.tasks] == sorted((row.score for row in first.tasks), reverse=True)
                calls = backend.calls
                assert embeddings.search(saved[0].id).indexed == 0 and backend.calls == calls
                sources = connection.execute("SELECT texto_origem, vetor::text FROM semantic_own.embedding_tarefa ORDER BY id_tarefa").fetchall()
                for (_, title, description), (source, vector) in zip(records, sources, strict=True):
                    assert source == title + "\n\n" + description
                    stored = json.loads(vector)
                    assert len(stored) == DIMENSIONS
                    assert isclose(sqrt(sum(v * v for v in stored)), 1, abs_tol=1e-6)
                positions = {task.id: index for index, task in enumerate(saved)}
                expected = sorted(range(1, len(records)), key=lambda i: cosine(vectors[0], vectors[i]), reverse=True)[:10]
                assert [positions[row.id] for row in first.tasks] == expected
                max_error = max(abs(row.score - cosine(vectors[0], vectors[positions[row.id]])) for row in first.tasks)
                assert max_error < 1e-6

                # Equal source text in another authorized schema must never leak.
                other_tasks = TaskService(connection, contexts[1])
                other_tasks.create_task(title="Reserva", status_id=1, priority_id=1)
                foreign = other_tasks.create_task(title="PROJETO EXTERNO: Implementar login", description=records[0][2],
                                                 status_id=1, priority_id=1)
                EmbeddingService(connection, contexts[1], backend).generate(foreign.id)
                scoped = embeddings.search(saved[0].id)
                assert all(not row.title.startswith("PROJETO EXTERNO") for row in scoped.tasks)

                # Direct SQL edits invalidate old vectors before inference runs again.
                changed = saved[1]
                new_description = "Ajustar cores e contraste dos botões do tema escuro da interface."
                connection.execute("UPDATE semantic_own.tarefa SET titulo = 'Revisar paleta visual', descricao = %s WHERE id_tarefa = %s",
                                   (new_description, changed.id))
                assert not embeddings.info(changed.id).current
                stale_rows = embeddings.repository.similar(contexts[0].project_id, saved[0].id,
                                                           backend.model_key, DIMENSIONS)
                assert changed.id not in [row[0] for row in stale_rows]
                assert embeddings.search(saved[0].id).indexed == 1
                assert embeddings.info(changed.id).current
                generated = embeddings.generate(changed.id)
                embeddings.delete(generated)
                assert embeddings.info(changed.id).id is None
                assert next(task for task in tasks.list_tasks() if task.id == changed.id).title == "Revisar paleta visual"
                assert embeddings.search(saved[0].id).indexed == 1
                result = {"passed": True, "indexed": first.indexed, "cached_search_inference_calls": 0,
                          "maximum_python_sql_score_error": max_error,
                          "checks": ["source_text", "384_dimensions", "unit_norm", "descending_cosine",
                                     "exclude_self", "top_10", "reuse_cache", "project_isolation",
                                     "invalidate_edited_text", "regenerate_only_changed", "manual_generate_delete"]}
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database)))
            print("Banco temporário removido; dados do projeto preservados.", flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres", action="store_true", help="Também valida em um banco PostgreSQL temporário.")
    parser.add_argument("--output", type=Path, help="Grava o resultado em JSON, sem credenciais.")
    args = parser.parse_args()
    backend = MeasuredBackend()
    records = [(group, title, description) for group, examples in CASES.items() for title, description in examples]
    texts = [title + "\n\n" + description for _, title, description in records]
    print(f"Executando modelo real em {len(texts)} tarefas, sem download…", flush=True)
    vectors = backend.encode(texts)
    assert all(len(vector) == DIMENSIONS for vector in vectors)
    assert all(isclose(sqrt(sum(v * v for v in vector)), 1, abs_tol=1e-6) for vector in vectors)
    assert max(abs(a - b) for a, b in zip(vectors[0], backend.encode([texts[0]])[0], strict=True)) < 1e-5
    cases = []
    for index in range(0, len(records), 3):
        group, title, _ = records[index]
        ranked = sorted(((cosine(vectors[index], vector), candidate) for candidate, vector in enumerate(vectors)
                         if candidate != index), reverse=True)
        matches = [{"title": records[i][1], "group": records[i][0], "score": score} for score, i in ranked[:3]]
        cases.append({"query": title, "group": group, "top3": matches,
                      "same_group_at_1": matches[0]["group"] == group,
                      "same_group_in_top3": any(match["group"] == group for match in matches)})
        print(title, "→", "; ".join(f"{item['title']} ({item['score']:.3f})" for item in matches), flush=True)
    contrast_vectors = backend.encode([
        "Exigir autenticação com senha em todas as rotas da aplicação.",
        "Remover a autenticação e permitir acesso às rotas sem senha.",
        "Criar backup automático do banco de dados durante a madrugada.",
    ])
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "model": MODEL_NAME,
              "model_key": backend.model_key, "dimensions": DIMENSIONS, "allow_download": False,
              "sample_tasks": len(records), "sample_topics": len(CASES),
              "top1_same_topic": sum(case["same_group_at_1"] for case in cases),
              "top3_contains_same_topic": sum(case["same_group_in_top3"] for case in cases),
              "cases": cases,
              "limitations": {"opposite_intent_cosine": cosine(contrast_vectors[0], contrast_vectors[1]),
                              "different_topic_cosine": cosine(contrast_vectors[0], contrast_vectors[2]),
                              "note": "Proximidade temática não confirma duplicidade ou intenção equivalente. Amostra pequena, sem limiar calibrado."}}
    if args.postgres:
        report["postgres"] = check_postgres(backend, records, vectors)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Mesmo tópico em primeiro: {report['top1_same_topic']}/{len(cases)}; presente entre os três primeiros: {report['top3_contains_same_topic']}/{len(cases)}.")
    print("Amostra exploratória: os escores não são probabilidades de duplicidade.")


if __name__ == "__main__":
    main()

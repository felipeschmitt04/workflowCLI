# 8. Desenvolvimento e validação

## 8.1 Ambiente local

Siga o [guia de execução](../README.md#como-executar) para configurar o banco e instale as dependências com:

```sh
uv sync --frozen
```

O projeto utiliza layout `src`, setuptools e testes da biblioteca padrão `unittest`. As dependências resolvidas ficam em [uv.lock](../uv.lock); alterações nas dependências devem atualizar também esse arquivo.

As credenciais ficam no arquivo local `.env`, criado a partir do [exemplo](../.env.example). O marcador de projeto e as preferências locais não devem ser versionados. Os [dados de demonstração](../src/workflowcli/data/) usam identidades e tarefas fictícias.

## 8.2 Testes sem PostgreSQL

```sh
uv run --frozen python -m unittest discover -s tests -q
```

Essa execução cobre configuração, comandos, contexto, preferências, serviços com mocks e telas em modo headless pelo Textual Pilot. Os testes de integração usam `skipUnless` e são ignorados quando suas variáveis de conexão não estão definidas. O resumo de `unittest` informa quantos testes foram descobertos e quantos foram ignorados.

## 8.3 Suíte com PostgreSQL real

```sh
uv run --frozen python scripts/verify_application.py
```

O [verificador](../scripts/verify_application.py) lê a conexão configurada, cria dois databases exclusivos com nomes aleatórios e configura `TEST_DATABASE_URL` e `TEST_ADMIN_DATABASE_URL` para a execução. Ao final, remove os databases criados e restaura as variáveis do processo. Os dados da aplicação no banco configurado não são alterados.

O login precisa de `CREATEDB`. O teste que exercita outro login pode ser ignorado quando não houver superusuário para criar a role temporária. A extensão pgvector deve estar instalada no servidor e disponível nos bancos novos.

Para salvar um resumo sem credenciais:

```sh
uv run --frozen python scripts/verify_application.py \
  --output build/validation/application.json
```

As integrações exercitam persistência, rollback, FKs, isolamento por projeto, triggers, alterações concorrentes no grafo, relatórios, administração e carga demonstrativa repetível. Os testes de vetores usam backends controlados; não baixam o modelo de IA.

Também é possível fornecer as duas URLs diretamente ao `unittest`. Nesse caso, use bancos exclusivos e descartáveis: os testes administrativos removem estruturas e não podem apontar para a base de uso cotidiano.

A [integração contínua](../.github/workflows/ci.yml) usa Python 3.12 e um serviço PostgreSQL 16 com pgvector, instala o lockfile e executa esse mesmo verificador. Ela não substitui a checagem de inferência real descrita abaixo.

## 8.4 Validação semântica

Prepare o modelo uma vez com acesso à internet:

```sh
uv run --frozen workflowcli embeddings-prepare
```

Com o modelo em cache, a [validação semântica](../scripts/validate_embeddings.py) compara tarefas fictícias em português e pode conferir os resultados contra pgvector em um database descartável:

```sh
uv run --frozen python scripts/validate_embeddings.py \
  --postgres --output build/validation/semantic.json
```

Essa etapa requer acesso ao PostgreSQL, permissão de criação de databases e o modelo em cache. Para uma checagem menor, sem banco e sem rede:

```sh
uv run --frozen workflowcli embeddings-prepare --offline
```

## 8.5 Ferramentas auxiliares

| Ferramenta | Finalidade |
| --- | --- |
| [ddl.sql](../scripts/ddl.sql) | Criar catálogo, funções, triggers e provisionamento dos schemas. |
| [upgrade.sql](../scripts/upgrade.sql) | Reaplicar o DDL aos projetos existentes via `psql`; não substitui migrações versionadas. |
| [verify_installed.py](../scripts/verify_installed.py) | Verificar um wheel instalado fora do checkout; depende de banco e modelo em cache. Consulte `--help` e a docstring antes de executar. |
| [generate_report_screenshots.py](../scripts/generate_report_screenshots.py) | Gerar capturas SVG da TUI com dados fictícios controlados. |
| [preview_animations.py](../scripts/preview_animations.py) | Gerar estudos visuais em uma pasta ignorada pelo Git; requer FFmpeg com librsvg. |
| [populate_development.py](../scripts/populate_development.py) | Carregar dados fictícios ampliados no contexto previsto pelo script; consulte `--help` e a docstring antes de executar. |

Os [artefatos do relatório](report-examples/README.md) registram execuções anteriores. Ao gerar novas evidências, preserve a data e as condições reais da execução; não atualize totais manualmente.

## 8.6 Alterações no projeto

1. Identifique a regra ou o fluxo afetado e consulte as [decisões de projeto](07-decisoes-de-projeto.md).
2. Mantenha SQL nos repositórios e coordenação de acesso e transações nos serviços.
3. Para mudanças de comportamento, execute os testes relacionados; alterações no DDL também precisam das integrações PostgreSQL.
4. Atualize os documentos e diagramas quando a regra de negócio ou o modelo mudar.
5. Confira `git diff --check` e revise o diff antes de enviar uma contribuição.

Os detalhes dos fluxos estão no [guia da implementação](09-guia-da-implementacao.md).

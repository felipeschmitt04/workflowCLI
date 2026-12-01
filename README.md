# workflowCLI

**Gerenciamento de projetos no terminal, com PostgreSQL, integridade relacional e busca semântica local.**

![Python 3.12 ou superior](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Interface Textual](https://img.shields.io/badge/TUI-Textual-222222)
[![Licença MIT](https://img.shields.io/badge/Licen%C3%A7a-MIT-2E7D32)](LICENSE)

O workflowCLI centraliza tarefas, responsáveis, prazos, comentários e dependências de pequenas equipes em uma interface de terminal. Cada projeto possui seu próprio schema PostgreSQL; participantes são identidades globais que podem integrar várias equipes.

Desenvolvido na disciplina **Banco de Dados I (DEC7129), da Universidade Federal de Santa Catarina**, o projeto percorre a modelagem conceitual e lógica, a implementação do banco e a construção de uma aplicação para operar e analisar os dados.

![Interface de tarefas com busca, filtros por etapa, prioridades, prazos e resumo da tarefa selecionada.](docs/report-examples/application-tasks.png)

*Tela da aplicação com dados fictícios. [Veja outras telas e os relatórios](docs/report-examples/).*

[Executar](#como-executar) · [Arquitetura](#arquitetura) · [Banco de dados](#modelagem-e-integridade) · [Testes](#testes) · [Documentação](#documentação)

## O que o sistema faz

| Área | Funcionalidades |
| --- | --- |
| Projetos e equipe | Criação e seleção de projetos; cadastro de participantes e vínculos com papéis por projeto. |
| Tarefas | CRUD, responsável, prazo, prioridade, status, categoria e checkpoint; busca sem acentos e filtros por etapa ou responsável atual. |
| Relacionamentos | Comentários com autoria, labels e dependências direcionadas entre tarefas. |
| Relatórios | Conclusões por responsável, distribuição por status e prioridade e tarefas em aberto; resultados em tabela e gráfico. |
| Busca semântica | Embeddings locais para sugerir tarefas com significado semelhante dentro do projeto ativo. |
| Administração | Preparação da estrutura, carga fictícia repetível, inventário e remoção confirmada das tabelas. |

## Como executar

### Pré-requisitos

- [Python 3.12 ou superior](https://www.python.org/downloads/) e [uv](https://docs.astral.sh/uv/getting-started/installation/).
- Docker com Docker Compose para iniciar o PostgreSQL com pgvector.
- Um terminal interativo. Para explorar as telas, recomenda-se pelo menos 100 colunas e 30 linhas.

### 1. Clonar e configurar

```sh
git clone https://github.com/felipeschmitt04/workflowCLI.git
cd workflowCLI
cp .env.example .env
```

Edite o arquivo `.env` e preencha `POSTGRES_PASSWORD` com uma senha de sua escolha. Os demais valores do exemplo já correspondem ao banco definido no Compose. Esse arquivo é ignorado pelo Git.

### 2. Iniciar o banco e instalar a aplicação

```sh
docker compose up -d --wait db
uv sync --frozen
uv run --frozen workflowcli db-check
uv run --frozen workflowcli db-setup
```

O banco utiliza PostgreSQL 16 com pgvector, publica a porta `5432` em `127.0.0.1` e mantém os dados em um volume. A preparação cria o catálogo global e as funções de provisionamento; as tabelas operacionais são criadas para cada projeto.

### 3. Explorar com dados de demonstração

```sh
uv run --frozen workflowcli admin
```

Na administração, selecione **Carregar demo** e depois **Ver tarefas**. Em um clone novo, isso cria um projeto demonstrativo separado com **120 tarefas fictícias**, comentários, labels e dependências. A carga pode ser repetida sem duplicar as tarefas. Se já houver um projeto ativo na pasta, a administração usa esse contexto para a carga.

Explore as abas **Tarefas**, **Projetos**, **Equipe**, **Cadastros** e **Relatórios**. Pressione `F3` para abrir os relatórios e selecione uma tarefa para consultar seus detalhes.

### 4. Criar seu próprio projeto

```sh
uv run --frozen workflowcli
```

Em uma pasta sem projeto associado, o assistente solicita os dados do projeto e do participante. Após a criação, o marcador local `.workflowcli/context.json` permite reabri-lo a partir dessa pasta ou de uma subpasta. Ele guarda apenas o ID e o schema; o acesso é validado novamente no banco.

<details>
<summary>Executar a aplicação também em Docker</summary>

Com o arquivo `.env` configurado e o banco iniciado:

```sh
docker compose build app
docker compose run --rm app db-setup
docker compose run --rm app admin
```

Essa opção dispensa Python e uv no computador e permite explorar a demonstração. A aplicação roda em um terminal interativo do contêiner. Para trabalhar com projetos associados às pastas do computador, use a instalação local descrita acima.

Para preparar a busca semântica no contêiner, execute `docker compose run --rm app embeddings-prepare`. O modelo fica em um volume de cache reutilizado nas próximas execuções.

</details>

<details>
<summary>Usar um PostgreSQL já instalado</summary>

Disponibilize um banco PostgreSQL 16 com a extensão pgvector instalada no servidor. Ajuste `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER` e a senha no arquivo `.env`, ou configure `DATABASE_URL`. Depois, execute os comandos de instalação e preparação sem iniciar o serviço Docker.

O preparo exige o proprietário do banco ou um superusuário e permissão para criar a extensão `vector`. Variáveis exportadas pelo processo têm precedência sobre o arquivo. Veja os detalhes no [guia de configuração](docs/09-guia-da-implementacao.md#92-configuração-da-conexão).

</details>

### Comandos e atalhos

Após a instalação, os comandos podem ser chamados com `uv run --frozen workflowcli`:

| Comando | Uso |
| --- | --- |
| `workflowcli` ou `workflowcli open` | Abrir o projeto da pasta atual ou iniciar o assistente. |
| `workflowcli init` | Criar um projeto pelo assistente. |
| `workflowcli projects` | Listar projetos acessíveis ao login atual. |
| `workflowcli recover` | Recuperar um marcador local a partir do cadastro no banco. |
| `workflowcli admin` | Abrir administração e carga demonstrativa. |
| `workflowcli db-check` | Verificar a conexão. |
| `workflowcli settings` | Configurar temas e animações. |
| `workflowcli --help` | Consultar os comandos disponíveis. |

Na aba de tarefas: `n` cria, `e` ou `Enter` edita, `v` abre detalhes, `s` avança o status, `/` busca e `d` solicita a exclusão. `F2` abre configurações, `F3` relatórios e `F4` administração.

## Arquitetura

```mermaid
flowchart LR
    UI[CLI e TUI · Textual] --> S[Serviços · regras e transações]
    S --> R[Repositórios · SQL com Psycopg]
    R --> DB[(PostgreSQL + pgvector)]
    S --> E[FastEmbed · inferência local]
```

A interface coleta e apresenta dados. Os serviços validam acesso e coordenam as transações; os repositórios concentram o SQL e convertem os resultados. O PostgreSQL reforça as regras de integridade. A inferência de embeddings ocorre fora das transações de gravação para evitar manter locks durante o processamento.

| Tecnologia | Papel no projeto |
| --- | --- |
| Python e Textual | Comandos, formulários, tabelas, gráficos e navegação no terminal. |
| PostgreSQL e PL/pgSQL | Persistência, constraints, triggers, consultas recursivas e locks transacionais. |
| Psycopg 3 | Conexões, transações, parâmetros e composição segura de identificadores SQL. |
| pgvector e FastEmbed | Armazenamento de vetores, distância de cosseno e inferência local em CPU. |
| uv, setuptools e Docker Compose | Dependências travadas, empacotamento e ambiente de banco. |
| unittest e Textual Pilot | Testes de serviços, integração e interação com a TUI. |

## Modelagem e integridade

O catálogo em `public` contém **participante**, **projeto** e **participante_projeto**. Cada projeto recebe **11 tabelas operacionais**, incluindo uma tabela técnica de contexto. Essa estratégia, chamada *schema-per-project*, separa tarefas e cadastros de cada projeto e permite reutilizar as identidades dos participantes.

[![Modelo lógico com catálogo global, tarefas e tabelas associativas por projeto.](docs/Diagrama_Logico.png)](docs/Diagrama_Logico.png)

As principais decisões estão implementadas no [DDL](scripts/ddl.sql):

- **Vínculos válidos:** chaves estrangeiras compostas garantem que o responsável por uma tarefa e o autor de um comentário pertençam ao projeto.
- **Dependências sem ciclos:** um trigger percorre o grafo com `WITH RECURSIVE`; um advisory lock transacional por projeto serializa alterações concorrentes.
- **Conclusão consistente:** triggers sincronizam a data de conclusão e impedem concluir uma tarefa com bloqueadoras abertas.
- **Exclusões conforme o domínio:** `RESTRICT` protege classificações obrigatórias em uso, `SET NULL` preserva tarefas ao remover agrupamentos opcionais e `CASCADE` remove relações dependentes.
- **SQL parametrizado:** valores são enviados como parâmetros; schemas e tabelas dinâmicos são compostos com `psycopg.sql.Identifier`.

O isolamento por schema simplifica a separação dos dados, mas exige atualizar a estrutura de todos os projetos quando o modelo evolui. O [modelo lógico](docs/04-modelo-logico.md) e as [decisões de projeto](docs/07-decisoes-de-projeto.md) detalham esse e outros compromissos.

### Consultas analíticas

Cada relatório envolve pelo menos três tabelas e calcula suas contagens no PostgreSQL. O mesmo resultado alimenta a tabela e o gráfico da interface.

| Pergunta respondida | Implementação |
| --- | --- |
| Quantas tarefas foram concluídas por responsável em um período? | [completed.sql](src/workflowcli/queries/completed.sql) — `COUNT`, `LEFT JOIN` e intervalo de datas semiaberto. |
| Como as tarefas se distribuem entre status e prioridades? | [distribution.sql](src/workflowcli/queries/distribution.sql) — agrupamento pelas duas classificações. |
| Como o trabalho em aberto está distribuído? | [workload.sql](src/workflowcli/queries/workload.sql) — responsável e prioridade, incluindo tarefas sem responsável. |

![Relatório de tarefas em aberto com a tabela de contagens e o gráfico correspondente.](docs/report-examples/workload.png)

As [consultas comentadas](docs/06-consultas.md) explicam os agrupamentos e os cuidados para evitar contagens duplicadas. As figuras do relatório usam uma base reduzida de seis tarefas, independente da demonstração de 120 tarefas.

## Busca semântica local

A busca transforma **título + descrição** em vetores de **384 dimensões**, usando o modelo multilíngue `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`. O pgvector compara esses vetores por distância de cosseno e apresenta até dez tarefas semelhantes do projeto ativo.

Para habilitar o recurso, prepare o modelo uma vez com acesso à internet:

```sh
uv run --frozen workflowcli embeddings-prepare
```

Depois, a inferência funciona localmente em CPU, sem chave de API. Para conferir o cache sem rede:

```sh
uv run --frozen workflowcli embeddings-prepare --offline
```

Nos detalhes da tarefa, gere o embedding e consulte as tarefas semelhantes. Vetores ausentes ou desatualizados podem ser gerados pela interface. A busca considera apenas vetores com modelo, dimensão e texto de origem compatíveis; antes de salvar, o serviço confere se a tarefa foi editada durante a inferência.

Semelhança é uma sugestão para revisão humana: não há limiar calibrado de duplicidade nem alteração automática das tarefas. O modelo pode truncar descrições longas. O CRUD e os relatórios funcionam sem preparar o modelo.

## Testes

Para executar os testes locais, incluindo interações com a TUI:

```sh
uv run --frozen python -m unittest discover -s tests -q
```

Sem as URLs de bancos de teste, as integrações são explicitamente ignoradas. Para executar a suíte com PostgreSQL real, use o verificador:

```sh
uv run --frozen python scripts/verify_application.py
```

Ele usa as configurações de conexão para criar **dois bancos descartáveis**, executar os testes e removê-los ao final. O login precisa de `CREATEDB`; a checagem de permissões com outro login também requer a criação de uma role temporária. Os testes exercitam FKs, rollback, triggers, concorrência, isolamento, relatórios e operações administrativas. Os testes de embeddings da suíte usam vetores controlados; a inferência real possui [validação própria](docs/08-desenvolvimento-e-validacao.md).

A [configuração de CI](.github/workflows/ci.yml) executa a suíte em Python 3.12 com PostgreSQL 16 e pgvector. As [evidências da apresentação](docs/report-examples/README.md) registram execuções anteriores e suas condições.

## Estrutura do repositório

```text
src/workflowcli/
├── cli.py                  # Entrada dos comandos
├── tui.py e *_ui.py         # Telas, formulários e interações
├── models/                 # Objetos de dados e especificações
├── services/               # Regras, acesso e transações
├── repositories/           # Persistência e SQL
├── queries/                # Consultas agregadas
└── data/                   # Dados fictícios de demonstração
scripts/                    # DDL, atualização e ferramentas de validação
tests/                      # Testes de unidade, TUI e integração
docs/                       # Modelos, decisões, relatório e apresentação
.github/workflows/           # Integração contínua
```

## Documentação

- [Índice da documentação](docs/README.md) — roteiro de leitura do projeto.
- [Objetivo e escopo](docs/01-objetivo-e-escopo.md) e [requisitos](docs/02-requisitos.md).
- [Modelo conceitual](docs/03-modelo-conceitual.md), [modelo lógico](docs/04-modelo-logico.md) e [DDL explicado](docs/05-script-ddl.md).
- [Decisões de projeto](docs/07-decisoes-de-projeto.md) e [guia da implementação](docs/09-guia-da-implementacao.md).
- [Desenvolvimento e validação](docs/08-desenvolvimento-e-validacao.md).
- [Relatório acadêmico em PDF](docs/relatorio/relatorio.pdf) e [fontes LaTeX](docs/relatorio/).
- [Apresentação em PDF](docs/slides/apresentacao.pdf) e [fontes Beamer](docs/slides/).

## Limitações e possíveis evoluções

Esta versão atende ao recorte acadêmico de uma aplicação local. A identidade do operador vem do login PostgreSQL; compartilhar esse login compartilha a identidade na aplicação. Os papéis de gestor, desenvolvedor e colaborador são registrados, mas ainda não definem permissões diferentes na TUI. O isolamento descrito é da organização dos dados e das validações da aplicação; não foi implementada uma política de privilégios SQL por projeto.

Não há API web, colaboração em tempo real, paginação nem histórico de atribuições e status. Os relatórios refletem o responsável atual. Como próximos passos, cabem permissões por papel, histórico de alterações, migrações versionadas e paginação da lista de tarefas.

## Autores e licença

Desenvolvido por **[Felipe Luan Schmitt](https://github.com/felipeschmitt04)** e **Nycollas Moretz Sohn Gonçalves Ramos da Silva**, em Engenharia de Computação na UFSC, para a disciplina ministrada pelo Prof. Alexandre Leopoldo Gonçalves.

Disponibilizado sob a [licença MIT](LICENSE).

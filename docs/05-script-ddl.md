# 5. Script DDL

O script DDL do projeto está em [scripts/ddl.sql](../scripts/ddl.sql). Ele é a
fonte única utilizada pelo Docker, pela administração da aplicação e pelo
pacote instalado.

## 5.1 Objetos criados

O script executa as seguintes etapas:

1. instala a extensão pgvector, quando ainda não está disponível;
2. cria as tabelas globais `participante`, `projeto` e
   `participante_projeto`;
3. cria as funções de sincronização da conclusão, validação de dependências e
   bloqueio de conclusões prematuras;
4. cria a função `criar_schema_projeto`;
5. por meio dessa função, cria as onze tabelas de cada schema de projeto;
6. instala os triggers de conclusão, prevenção de ciclos e validação das
   tarefas bloqueadoras;
7. insere os status e prioridades básicos quando as respectivas tabelas são
   criadas.

## 5.2 SQL dinâmico seguro

Schemas variam conforme o projeto e, por isso, não podem ser passados como
parâmetros de valor. A função valida o formato do nome e usa `format` com `%I`
para tratá-lo como identificador PostgreSQL. Valores como IDs continuam sendo
enviados separadamente por `USING` ou pelo Psycopg.

A aplicação adota o mesmo princípio: `psycopg.sql.Identifier` compõe schemas,
tabelas e colunas, enquanto `%s` representa valores.

## 5.3 Execução automática

Em um volume Docker novo, o Compose monta o DDL em
`/docker-entrypoint-initdb.d/001-ddl.sql`. O PostgreSQL executa esse diretório
somente durante a criação inicial do volume.

Também é possível aplicar a estrutura pela aplicação:

```sh
uv run workflowcli db-setup
```

Para preparar a estrutura e criar uma demonstração independente:

```sh
uv run workflowcli db-setup --demo
```

## 5.4 Atualização de bancos existentes

O script [upgrade.sql](../scripts/upgrade.sql) reaplica o DDL, percorre os
projetos cadastrados e chama `criar_schema_projeto` para cada schema:

```sh
psql -v ON_ERROR_STOP=1 -f scripts/upgrade.sql
```

Com o PostgreSQL fornecido pelo Compose:

```sh
docker compose exec -T db \
  psql -U workflowcli -d workflowcli -v ON_ERROR_STOP=1 \
  -f /workflowcli-scripts/upgrade.sql
```

O processo é transacional. Em caso de erro, as alterações da atualização são
desfeitas. `CREATE TABLE IF NOT EXISTS` preserva registros, mas não constitui
um sistema geral de migrações para qualquer estrutura arbitrária.

## 5.5 Remoção da estrutura

A aplicação inventaria todas as tabelas conhecidas e as remove em uma única
instrução `DROP TABLE ... RESTRICT`. Isso resolve dependências internas entre
as tabelas, mas permite que objetos externos bloqueiem a operação e provoquem
rollback.

Depois das tabelas, a aplicação remove os schemas de projeto e as funções
auxiliares. Não são removidos:

- o database PostgreSQL;
- o schema `public`;
- a extensão pgvector;
- tabelas ou schemas externos ao workflowCLI.

A confirmação textual deve conter `EXCLUIR` e o nome exato do banco conectado.

## 5.6 Inclusão no relatório

No relatório final, esta seção deve apresentar a finalidade e a organização do
DDL. O conteúdo integral de [scripts/ddl.sql](../scripts/ddl.sql) pode ser
incluído em um apêndice, mantendo a seção principal legível e garantindo que o
script exigido acompanhe o trabalho.

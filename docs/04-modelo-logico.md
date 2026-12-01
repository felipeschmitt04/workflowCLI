# 4. Modelo lógico

O modelo lógico utiliza PostgreSQL e a estratégia **schema-per-project**. O
schema `public` contém o catálogo global; cada projeto possui um schema com as
mesmas onze tabelas operacionais.

No total, a estrutura possui:

- três tabelas no catálogo global;
- dez tabelas de domínio em cada schema de projeto;
- uma tabela técnica de contexto em cada schema de projeto.

São, portanto, **13 tabelas de domínio e uma tabela técnica** quando se
considera um projeto.

## 4.1 Catálogo global

### `public.participante`

| Coluna | Tipo | Restrições |
|---|---|---|
| `id_participante` | `INTEGER` identity | PK |
| `nome` | `VARCHAR(100)` | NOT NULL |
| `email` | `VARCHAR(100)` | NOT NULL, UNIQUE |
| `nome_usuario` | `VARCHAR(50)` | NOT NULL, UNIQUE |
| `usuario_banco` | `NAME` | UNIQUE, opcional |
| `criado_em` | `TIMESTAMPTZ` | NOT NULL, padrão `CURRENT_TIMESTAMP` |

`usuario_banco` associa a identidade ao `session_user` do PostgreSQL. Ele não é
editado pelo formulário comum de participantes.

### `public.projeto`

| Coluna | Tipo | Restrições |
|---|---|---|
| `id_projeto` | `INTEGER` identity | PK |
| `nome` | `VARCHAR(150)` | NOT NULL |
| `nome_schema` | `VARCHAR(63)` | NOT NULL, UNIQUE, formato validado |
| `descricao` | `TEXT` | opcional |
| `caminho_raiz` | `TEXT` | NOT NULL, UNIQUE |
| `criado_em` | `TIMESTAMPTZ` | NOT NULL, padrão `CURRENT_TIMESTAMP` |
| `ativo` | `BOOLEAN` | NOT NULL, padrão `TRUE` |

O nome do schema aceita letras minúsculas, números e underscore, deve começar
com letra e não pode ser reservado pelo PostgreSQL.

### `public.participante_projeto`

| Coluna | Tipo | Restrições |
|---|---|---|
| `id_participante` | `INTEGER` | PK, FK para `participante`, NOT NULL |
| `id_projeto` | `INTEGER` | PK, FK para `projeto`, NOT NULL |
| `papel` | `VARCHAR(50)` | NOT NULL, padrão `desenvolvedor` |
| `associado_em` | `TIMESTAMPTZ` | NOT NULL, padrão `CURRENT_TIMESTAMP` |

A chave primária composta impede vínculos repetidos. As duas FKs usam
`ON DELETE RESTRICT`.

## 4.2 Schema de projeto

Nos exemplos seguintes, `<projeto>` representa o schema ativo.

### `<projeto>.contexto_projeto`

| Coluna | Tipo | Restrições |
|---|---|---|
| `id_projeto` | `INTEGER` | PK, FK para `public.projeto`, NOT NULL |

É uma tabela técnica criada pelo provisionamento. Ela ancora as FKs que
associam tarefas e comentários ao projeto correto. A aplicação insere a
referência durante a criação do schema e a remove somente com o ciclo de vida
do projeto; não existe edição independente na TUI.

### `<projeto>.status`

| Coluna | Tipo | Restrições |
|---|---|---|
| `id_status` | `INTEGER` identity | PK |
| `nome` | `VARCHAR(50)` | NOT NULL, UNIQUE |
| `descricao` | `TEXT` | opcional |
| `etapa` | `VARCHAR(20)` | NOT NULL, `pending`, `progress` ou `done` |

Vários status podem compartilhar a mesma etapa. Isso permite nomes diferentes
sem alterar a semântica dos filtros e da conclusão.

### `<projeto>.prioridade`

| Coluna | Tipo | Restrições |
|---|---|---|
| `id_prioridade` | `INTEGER` identity | PK |
| `nome` | `VARCHAR(50)` | NOT NULL, UNIQUE |
| `nivel` | `INTEGER` | NOT NULL, UNIQUE, maior que zero |

### `<projeto>.categoria`

| Coluna | Tipo | Restrições |
|---|---|---|
| `id_categoria` | `INTEGER` identity | PK |
| `nome` | `VARCHAR(100)` | NOT NULL, UNIQUE |
| `descricao` | `TEXT` | opcional |

### `<projeto>.checkpoint`

| Coluna | Tipo | Restrições |
|---|---|---|
| `id_checkpoint` | `INTEGER` identity | PK |
| `nome` | `VARCHAR(150)` | NOT NULL |
| `descricao` | `TEXT` | opcional |
| `data_inicio` | `DATE` | opcional |
| `data_fim` | `DATE` | opcional, não anterior ao início |

### `<projeto>.label`

| Coluna | Tipo | Restrições |
|---|---|---|
| `id_label` | `INTEGER` identity | PK |
| `nome` | `VARCHAR(100)` | NOT NULL, UNIQUE |
| `cor` | `VARCHAR(20)` | opcional |

A aplicação aceita cores no formato hexadecimal `#RRGGBB`.

### `<projeto>.tarefa`

| Coluna | Tipo | Restrições |
|---|---|---|
| `id_tarefa` | `INTEGER` identity | PK |
| `titulo` | `VARCHAR(200)` | NOT NULL, texto não vazio |
| `descricao` | `TEXT` | opcional |
| `criada_em` | `TIMESTAMPTZ` | NOT NULL, padrão `CURRENT_TIMESTAMP` |
| `prazo` | `DATE` | opcional |
| `concluida_em` | `TIMESTAMPTZ` | opcional, mantida por trigger |
| `id_status` | `INTEGER` | FK para `status`, NOT NULL, RESTRICT |
| `id_prioridade` | `INTEGER` | FK para `prioridade`, NOT NULL, RESTRICT |
| `id_categoria` | `INTEGER` | FK para `categoria`, opcional, SET NULL |
| `id_checkpoint` | `INTEGER` | FK para `checkpoint`, opcional, SET NULL |
| `id_responsavel` | `INTEGER` | parte de FK composta, opcional |
| `id_projeto` | `INTEGER` | FK para `contexto_projeto`, NOT NULL |

A FK composta `(id_responsavel, id_projeto)` referencia
`public.participante_projeto`. Assim, quando há responsável, ele deve estar
vinculado ao mesmo projeto.

### `<projeto>.embedding_tarefa`

| Coluna | Tipo | Restrições |
|---|---|---|
| `id_embedding` | `INTEGER` identity | PK |
| `id_tarefa` | `INTEGER` | NOT NULL, UNIQUE, FK para `tarefa`, CASCADE |
| `vetor` | `vector` | NOT NULL |
| `modelo` | `VARCHAR(100)` | NOT NULL |
| `texto_origem` | `TEXT` | opcional para compatibilidade com vetores legados |
| `gerado_em` | `TIMESTAMPTZ` | NOT NULL, padrão `CURRENT_TIMESTAMP` |

`id_tarefa UNIQUE` limita a um embedding ativo por tarefa. O tipo `vector` não
fixa a dimensão na coluna; a consulta filtra explicitamente modelo e dimensão
antes de calcular a distância.

### `<projeto>.comentario`

| Coluna | Tipo | Restrições |
|---|---|---|
| `id_comentario` | `INTEGER` identity | PK |
| `id_tarefa` | `INTEGER` | FK para `tarefa`, NOT NULL, CASCADE |
| `id_autor` | `INTEGER` | parte de FK composta, NOT NULL |
| `id_projeto` | `INTEGER` | FK para `contexto_projeto`, NOT NULL |
| `texto` | `TEXT` | NOT NULL, texto não vazio |
| `criado_em` | `TIMESTAMPTZ` | NOT NULL, padrão `CURRENT_TIMESTAMP` |

A FK composta `(id_autor, id_projeto)` referencia
`public.participante_projeto`, garantindo que o autor pertença ao projeto.

### `<projeto>.tarefa_label`

| Coluna | Tipo | Restrições |
|---|---|---|
| `id_tarefa` | `INTEGER` | PK, FK para `tarefa`, NOT NULL, CASCADE |
| `id_label` | `INTEGER` | PK, FK para `label`, NOT NULL, CASCADE |
| `associada_em` | `TIMESTAMPTZ` | NOT NULL, padrão `CURRENT_TIMESTAMP` |

A chave primária composta impede a associação repetida da mesma label à mesma
tarefa.

### `<projeto>.dependencia_tarefa`

| Coluna | Tipo | Restrições |
|---|---|---|
| `id_tarefa_bloqueadora` | `INTEGER` | PK, FK para `tarefa`, NOT NULL, CASCADE |
| `id_tarefa_bloqueada` | `INTEGER` | PK, FK para `tarefa`, NOT NULL, CASCADE |
| `criada_em` | `TIMESTAMPTZ` | NOT NULL, padrão `CURRENT_TIMESTAMP` |

A chave composta impede arestas repetidas. Uma restrição `CHECK` impede a
autorreferência e um trigger rejeita ciclos indiretos.

## 4.3 Políticas de exclusão

| Referência | Política | Efeito |
|---|---|---|
| participante–projeto | `RESTRICT` | Um participante vinculado não é excluído. |
| projeto–vínculo | `RESTRICT` | O projeto é removido pela operação transacional da aplicação. |
| tarefa–status/prioridade | `RESTRICT` | Cadastros usados não são excluídos. |
| tarefa–categoria/checkpoint | `SET NULL` | A tarefa é preservada sem o agrupamento. |
| tarefa–responsável | `RESTRICT` | O vínculo responsável não é removido enquanto estiver em uso. |
| tarefa–comentário/embedding/label/dependência | `CASCADE` | Registros dependentes são removidos junto da tarefa. |
| label–tarefa_label | `CASCADE` | Excluir a label remove somente suas associações. |

## 4.4 Funções e triggers

### `public.criar_schema_projeto`

Valida o nome e a associação entre projeto e schema, cria as onze tabelas do
schema e insere os status e prioridades iniciais quando necessário.

### `public.sincronizar_conclusao_tarefa`

Executado antes de inserir ou atualizar uma tarefa. Se o status estiver na
etapa `done`, preenche `concluida_em` quando ainda estiver nula. Em qualquer
outra etapa, limpa a data.

### `public.validar_dependencia_tarefa`

Executado antes de inserir ou atualizar uma dependência. Obtém um advisory lock
transacional por projeto e usa uma consulta recursiva para verificar se a nova
aresta criaria um caminho de volta à tarefa de origem.

### `public.validar_conclusao_tarefa`

Executado antes de inserir uma tarefa ou alterar seu status. Obtém o mesmo
advisory lock transacional usado na edição do grafo e rejeita a etapa `done`
quando existir alguma tarefa bloqueadora fora dessa etapa. Assim, a regra vale
também para alterações feitas diretamente por SQL.

## 4.5 Correspondência com o modelo conceitual

As entidades conceituais correspondem diretamente às 13 tabelas de domínio.
`contexto_projeto` é uma estrutura técnica introduzida no modelo lógico para
garantir a referência ao projeto correto dentro de cada schema.

O script [ddl.sql](../scripts/ddl.sql) é a fonte executável deste modelo.

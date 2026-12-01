# 9. Guia da implementação

Este guia explica como a versão atual é organizada e como uma operação percorre
a aplicação. Para o modelo de dados, consulte [Modelo lógico](04-modelo-logico.md);
para regras de escolha, consulte [Decisões de projeto](07-decisoes-de-projeto.md).

## 9.1 Estrutura do repositório

| Caminho | Responsabilidade |
|---|---|
| [`src/workflowcli/`](../src/workflowcli/) | Pacote Python da aplicação. |
| [`src/workflowcli/models/`](../src/workflowcli/models/) | Objetos de dados e especificações fechadas. |
| [`src/workflowcli/services/`](../src/workflowcli/services/) | Regras, acesso e transações. |
| [`src/workflowcli/repositories/`](../src/workflowcli/repositories/) | SQL e conversão de resultados. |
| [`src/workflowcli/task_editor_ui.py`](../src/workflowcli/task_editor_ui.py) | Formulário e confirmação de tarefas. |
| [`src/workflowcli/task_relations_ui.py`](../src/workflowcli/task_relations_ui.py) | Formulários de comentários, labels e dependências. |
| [`src/workflowcli/queries/`](../src/workflowcli/queries/) | Três consultas agregadas empacotadas. |
| [`src/workflowcli/data/`](../src/workflowcli/data/) | Cargas fictícias empacotadas. |
| [`scripts/`](../scripts/) | DDL, atualização e validações. |
| [`tests/`](../tests/) | Testes locais, de TUI e de integração. |
| [`docs/`](.) | Modelos, decisões e evidências. |

O projeto usa layout `src`, setuptools e o comando instalado
`workflowcli = workflowcli.cli:main`. Consultas e JSONs são recursos do pacote;
o DDL é instalado em `share/workflowcli`.

## 9.2 Configuração da conexão

[`config.py`](../src/workflowcli/config.py) procura o `.env` mais próximo; se
não encontrar na árvore de diretórios, usa a configuração global em
`~/.config/workflowcli/.env` ou em `XDG_CONFIG_HOME`. O arquivo é lido sem
execução ou interpolação. Em seguida, seus valores são combinados com o
ambiente do processo, que possui precedência.

A ordem é:

1. usar `DATABASE_URL`, quando definida;
2. caso contrário, exigir `PGHOST`, `PGDATABASE` e `PGUSER`;
3. usar `PGPASSWORD` ou, como alternativa, `POSTGRES_PASSWORD`;
4. delegar a interpretação da conexão à libpq/Psycopg.

O DSN não é exibido em mensagens. A conexão comum é aberta por
[`db.connection`](../src/workflowcli/db.py), que confirma a transação ao sair
sem erro, desfaz em exceções e fecha o recurso.

## 9.3 Contexto local

[`context.py`](../src/workflowcli/context.py) define `ProjectContext`, valida o
schema e lê ou escreve `.workflowcli/context.json`.

Um contexto válido exige:

- ID inteiro positivo;
- schema com até 63 caracteres;
- início por letra minúscula;
- somente letras minúsculas, números e underscore;
- nome diferente de `public`, `information_schema` e prefixos `pg_`.

[`access.py`](../src/workflowcli/access.py) consulta o catálogo e confere:

- ID e schema pertencem ao mesmo projeto;
- o projeto está ativo;
- o namespace existe;
- o `session_user` corresponde a um participante;
- existe vínculo entre esse participante e o projeto.

Essa validação ocorre novamente em cada serviço, não apenas na abertura da TUI.

## 9.4 Comandos e abertura

[`cli.py`](../src/workflowcli/cli.py) interpreta os argumentos e coordena os
fluxos de alto nível. A persistência de criação e recuperação pertence a
[`InitializationService`](../src/workflowcli/services/initialization_service.py).

Na abertura normal:

1. resolve a pasta solicitada;
2. procura o marcador;
3. verifica se o catálogo existe;
4. tenta validar o projeto indicado ou recuperar o projeto pelo caminho;
5. abre o assistente se nenhum projeto válido existir;
6. inicia `TaskApp` com conexão em `autocommit` e transações explícitas nos
   serviços.

Na criação, o serviço de inicialização:

1. valida a pasta, o schema e os campos;
2. prepara o catálogo se ele ainda não existir;
3. recusa uma pasta já cadastrada;
4. cria ou reutiliza a identidade do `session_user`; quando já existe, atualiza
   os dados da mesma identidade em vez de duplicar o participante;
5. cria projeto e vínculo;
6. chama `public.criar_schema_projeto`;
7. confirma a transação;
8. devolve o contexto para a CLI gravar o marcador.

O marcador é escrito somente depois do commit. Se essa gravação falhar, o
comando `recover` recompõe o arquivo a partir do projeto já salvo.

## 9.5 Interface principal

[`tui.py`](../src/workflowcli/tui.py) contém `TaskApp` e o formulário de
tarefas. A aplicação cria serviços para o contexto ativo e monta seis abas:

- Tarefas;
- Projetos;
- Equipe;
- Cadastros;
- Relatórios;
- Configurações.

Trocar de projeto substitui o contexto e todos os serviços dependentes dele.
Resultados e listas do projeto anterior são descartados antes da nova carga.

Atalhos globais de tarefa são recusados quando um modal está aberto ou outra
aba está ativa. Formulários preservam os valores quando uma gravação falha.
Na lista, `s` avança para o próximo status cadastrado. O filtro “Minhas
tarefas” usa a associação do responsável com o `session_user`; a busca local
normaliza acentos e considera os metadados exibidos e relacionados.

## 9.6 Caminho de uma tarefa

Uma criação percorre:

```text
TaskEditor
  → TaskService.create_task
    → validate_access
      → TaskRepository.create_task
        → INSERT em tarefa
          → trigger de conclusão
```

Depois do `INSERT`, o repositório consulta diretamente a tarefa pelo par
`(id_projeto, id_tarefa)`, juntando status, prioridade, responsável, categoria,
checkpoint e labels. A interface recebe um objeto `Task` imutável.

A edição atualiza os mesmos campos. Antes de entrar em uma etapa `done`, o
serviço consulta as dependências de entrada. O banco repete essa garantia em um
trigger, sob o mesmo advisory lock usado para alterar o grafo. A exclusão filtra por `id_tarefa` e
`id_projeto`; as FKs em `CASCADE` removem comentários, embedding, associações e
dependências da tarefa.

O `SET LOCAL search_path` do repositório vale apenas durante a transação. As
referências globais usam `public` de forma explícita.

## 9.7 Projetos

[`ProjectService`](../src/workflowcli/services/project_service.py) lista apenas
projetos acessíveis. Nome e descrição são editáveis; schema e caminho ficam
imutáveis para preservar a identidade do contexto.

A exclusão:

1. adquire o mesmo lock usado pela administração global;
2. valida o acesso e bloqueia o registro do projeto;
3. exige `EXCLUIR` seguido do nome atual;
4. remove, em uma instrução, todas as tabelas conhecidas do schema;
5. remove o schema com `RESTRICT`;
6. exclui os vínculos;
7. exclui o projeto.

Qualquer dependência externa desfaz a transação inteira. Participantes globais
e outros projetos são preservados.

## 9.8 Participantes e vínculos

[`ParticipantService`](../src/workflowcli/services/participant_service.py)
valida nome, e-mail, usuário e papel. O repositório separa operações sobre
`participante` e `participante_projeto`.

Cadastrar um membro cria os dois registros na mesma transação. Vincular uma
pessoa existente cria apenas a associação. Alterar papel modifica somente o
vínculo. Excluir o cadastro exige ausência de vínculos em todos os projetos.

FKs impedem remover um vínculo usado como responsável ou autor. A interface
também impede que o operador exclua a própria identidade ou vínculo atual.

## 9.9 Cadastros auxiliares

[`models/catalog.py`](../src/workflowcli/models/catalog.py) define uma coleção
fechada de tabelas e campos permitidos. O usuário nunca escolhe livremente uma
tabela ou coluna SQL.

[`CatalogRepository`](../src/workflowcli/repositories/catalog_repository.py)
compõe os identificadores a partir dessas especificações. O mesmo formulário é
reutilizado para categoria, checkpoint, status, prioridade e label.

Ao alterar a etapa de um status, o repositório executa uma atualização neutra
nas tarefas relacionadas. Isso aciona o trigger e reconcilia as datas de
conclusão.

## 9.10 Comentários, labels e dependências

[`TaskDetailsService`](../src/workflowcli/services/task_details_service.py)
carrega a tarefa, autor atual, comentários, labels, dependências e demais
tarefas do projeto.

- comentários são alterados e excluídos somente quando `id_autor` corresponde
  ao participante autenticado;
- editar uma associação de label atualiza a PK composta para outra label;
- editar uma dependência permite trocar a outra tarefa ou a direção;
- o serviço confirma que as duas tarefas pertencem ao mesmo projeto;
- o repositório exige que o trigger de ciclo esteja instalado e habilitado.

## 9.11 Relatórios

[`ReportService`](../src/workflowcli/services/report_service.py) seleciona uma
das três especificações fechadas. Para conclusões, converte o período em um
intervalo de timestamps com fuso no horário local da máquina.

[`ReportRepository`](../src/workflowcli/repositories/report_repository.py) lê o
arquivo SQL empacotado, qualifica as tabelas do schema e executa a consulta. As
linhas são convertidas em `ReportRow`, com dimensões textuais e uma contagem.

[`ReportChart`](../src/workflowcli/reports_ui.py) recebe essas mesmas linhas e
desenha barras em escala comum. A interface não consulta novamente o banco nem
recalcula os totais.

## 9.12 Embeddings

[`LocalEmbeddings`](../src/workflowcli/embeddings.py) encapsula FastEmbed. O
modelo é importado somente quando a funcionalidade é utilizada. O CRUD comum
não carrega pesos nem inicia downloads.

O fluxo da busca é:

1. validar acesso e confirmar a existência da tarefa base;
2. consultar tarefas sem vetor atual;
3. encerrar a transação;
4. gerar vetores em lotes de 16;
5. para cada lote, abrir transação curta e conferir o texto sob lock;
6. gravar com UPSERT somente quando o texto continua igual;
7. consultar até dez vizinhos válidos por cosseno.

[`EmbeddingRepository`](../src/workflowcli/repositories/embedding_repository.py)
filtra projeto, modelo, dimensão e texto de origem antes da comparação. A
própria tarefa base é excluída.

Na TUI, a inferência roda em thread com uma conexão própria. O fechamento da
tela solicita cancelamento entre lotes; um lote já iniciado pode terminar.

## 9.13 Administração

[`AdminService`](../src/workflowcli/services/admin_service.py) verifica se o
login é proprietário do database ou superusuário e adquire um advisory lock.

[`AdminRepository`](../src/workflowcli/repositories/admin_repository.py):

- localiza o DDL no checkout ou na instalação;
- aplica a estrutura;
- atualiza cada schema cadastrado;
- inventaria tabelas conhecidas e externas;
- remove a estrutura sem `CASCADE`.

A carga demonstrativa usa uma transação externa. Serviços internos abrem
savepoints, mas não confirmam partes isoladas; um conflito no final desfaz toda
a carga.

## 9.14 Dados demonstrativos

O botão **Carregar demo** usa
[`development.json`](../src/workflowcli/data/development.json), com 120 tarefas
fictícias que simulam o desenvolvimento do próprio workflowCLI. A carga é
repetível: tarefas com o mesmo conteúdo são reutilizadas, sem duplicação. Se
houver a fixture antiga identificada por `[Demo]`, ela é substituída somente
quando não possui comentários ou dependências manuais. Os dados são
explicitamente fictícios e não constituem o histórico real do projeto.

## 9.15 Temas e preferências

[`preferences.py`](../src/workflowcli/preferences.py) grava a aparência no
diretório XDG do usuário por substituição atômica. A preferência é global e não
pertence a um projeto.

[`themes.py`](../src/workflowcli/themes.py) define as seis paletas. As oito
animações são renderizadas pelo próprio programa e podem ser desativadas sem
perder a seleção.

## 9.16 Tratamento de transações

Serviços comuns usam `connection.transaction()` para leituras e gravações. Isso
é necessário porque:

- `SET LOCAL` precisa de escopo transacional;
- validação de acesso e alteração devem observar um estado coerente;
- falhas de integridade precisam liberar a conexão para a próxima tentativa;
- operações compostas devem confirmar ou desfazer juntas.

A conexão da TUI usa `autocommit=True`, mas cada serviço abre explicitamente
suas transações. Inferência ocorre fora delas.

## 9.17 Testes

Os testes locais cobrem configuração, contexto, comandos, preferências,
formulários, telas e comportamento dos serviços com mocks. Testes PostgreSQL
reais cobrem persistência, rollback, FKs, triggers, concorrência, relatórios,
administração e embeddings.

O workspace habilita a descoberta de `unittest` no VS Code. Os testes de
integração são ignorados quando as URLs dos bancos descartáveis não estão
definidas. O resumo da execução informa o total e os testes ignorados.

Execução local:

```sh
uv run --frozen python -m unittest discover -s tests -q
```

Execução completa em bancos descartáveis:

```sh
uv run --frozen python scripts/verify_application.py \
  --output build/validation/application.json
```

O verificador cria dois databases descartáveis, configura as URLs dos testes e
os remove ao final; o banco da conexão configurada fornece os parâmetros de
acesso. O login precisa de `CREATEDB`. Se fornecer as URLs diretamente ao
`unittest`, use bancos exclusivos e descartáveis. Consulte o
[guia de desenvolvimento e validação](08-desenvolvimento-e-validacao.md).

## 9.18 Limites da implementação

- as operações comuns de PostgreSQL são síncronas;
- a lista principal não possui paginação;
- não existe histórico de mudanças de responsável ou status;
- o schema-per-project exige atualização de todos os schemas;
- permissões por papel não estão implementadas.

Esses limites não alteram o recorte funcional entregue, mas orientam futuras
refatorações.

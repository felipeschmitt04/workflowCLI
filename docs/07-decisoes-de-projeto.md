# 7. Decisões de projeto

Este documento registra as decisões técnicas da versão atual. O objetivo é
explicar as escolhas que afetam o modelo de dados, a integridade e o
funcionamento da aplicação.

## 7.1 PostgreSQL e pgvector

O PostgreSQL foi escolhido por oferecer transações, chaves compostas,
restrições, triggers, consultas recursivas e schemas. A extensão pgvector
permite armazenar os embeddings no mesmo banco das tarefas e calcular
distância de cosseno em SQL.

Manter dados relacionais e vetores no mesmo servidor simplifica o recorte local
do trabalho e permite aplicar o mesmo isolamento por projeto às duas partes.

## 7.2 Isolamento por schema

Participantes e projetos ficam em `public`, enquanto cada projeto recebe um
schema próprio. A escolha oferece isolamento explícito dos registros
operacionais e permite remover um projeto inteiro sem consultar linhas de
outros projetos.

O custo é repetir as tabelas por projeto e atualizar todos os schemas quando a
estrutura evolui. Relatórios entre vários projetos também seriam mais
complexos. Para o domínio e a escala da aplicação, o isolamento explícito foi
priorizado.

## 7.3 Identidade global e vínculo com projeto

Participantes não são duplicados em cada schema. A tabela
`participante_projeto` resolve a relação muitos-para-muitos e armazena o papel
da pessoa em cada projeto.

O operador local é identificado por `session_user`. Essa associação evita
guardar senhas na aplicação e permite validar o acesso em cada operação. Ela
não substitui um sistema completo de autenticação: compartilhar o mesmo login
PostgreSQL significa compartilhar a mesma identidade para a aplicação.

## 7.4 Contexto descoberto pela pasta

O marcador `.workflowcli/context.json` contém somente `project_id` e `schema`.
Ele pode ser localizado na pasta atual ou em uma pasta superior. O marcador
facilita a abertura do projeto, mas não concede acesso: a combinação entre ID,
schema, projeto ativo, namespace existente e identidade autenticada é conferida
no PostgreSQL.

A gravação usa arquivo temporário, sincronização e substituição atômica. Se o
projeto for confirmado no banco e a escrita local falhar, o comando `recover`
recria o marcador sem duplicar o projeto.

## 7.5 Interface de terminal

Textual foi escolhido para disponibilizar formulários, tabelas, modais,
atalhos e gráficos diretamente no terminal. Essa interface atende ao requisito
de um menu principal sem exigir navegador ou servidor web.

A aplicação adapta larguras, empilha áreas em terminais estreitos e utiliza
rolagem quando necessário. Operações de banco comuns são síncronas; a inferência
de embeddings, que é mais demorada, é executada em uma thread com conexão
própria.

## 7.6 Separação em camadas

O fluxo principal segue:

```text
Interface → Serviço → Repositório → PostgreSQL
```

- a interface coleta e apresenta dados;
- o serviço valida regras, acesso e transações;
- o repositório contém SQL e converte resultados;
- o banco reforça integridade independentemente da interface.

O fluxo de criação e recuperação de projetos utiliza um serviço de
inicialização próprio. A CLI resolve argumentos e arquivos locais, enquanto o
serviço coordena catálogo, identidade, projeto, vínculo e provisionamento por
meio dos repositórios. Cargas demonstrativas também possuem serviços próprios.

## 7.7 Regras reforçadas no banco

Regras essenciais não dependem apenas da TUI:

- FKs compostas garantem que responsável e autor pertençam ao projeto;
- `RESTRICT` protege status, prioridades e vínculos usados;
- `SET NULL` preserva tarefas ao excluir categoria ou checkpoint;
- `CASCADE` remove relações dependentes junto da tarefa;
- um trigger sincroniza a data de conclusão;
- um trigger impede ciclos de dependências;
- outro trigger impede concluir tarefas cujas bloqueadoras continuam abertas.

Isso protege o modelo também quando registros são gravados por outro cliente
SQL.

## 7.8 Etapa estável do status

O nome do status é conteúdo apresentado ao usuário e pode ser alterado. A
coluna `etapa` armazena `pending`, `progress` ou `done` e fornece uma semântica
estável para filtros, relatórios e conclusão.

Vários status podem compartilhar uma etapa. Alterar a etapa pela aplicação
reexecuta a sincronização das tarefas que usam aquele status.

## 7.9 Dependências sem ciclos

A relação `dependencia_tarefa` representa uma aresta direcionada da tarefa
bloqueadora para a bloqueada. A PK composta impede repetição e um `CHECK`
impede autorreferência.

Antes de inserir ou atualizar uma aresta, um trigger usa `WITH RECURSIVE` para
verificar se a tarefa bloqueadora já pode ser alcançada a partir da bloqueada.
Se existir esse caminho, a nova aresta fecharia um ciclo e é recusada.

Um advisory lock transacional por projeto serializa mudanças concorrentes do
grafo. Assim, duas conexões não conseguem confirmar simultaneamente arestas
opostas que, em conjunto, formariam um ciclo.

## 7.10 Texto e validade do embedding

O texto de entrada é:

```text
título + duas quebras de linha + descrição
```

Cada embedding armazena uma cópia desse texto em `texto_origem`, além do modelo
e da data. A consulta considera o vetor atual somente quando:

- o texto de origem é igual ao texto atual da tarefa;
- o identificador do modelo é o esperado;
- a dimensão é 384.

A redundância de `texto_origem` é deliberada: permite detectar edições feitas
até mesmo por SQL direto, sem depender de um trigger de invalidação ou de todos
os escritores chamarem o mesmo código Python.

## 7.11 Inferência fora da transação

O serviço consulta os textos pendentes em uma transação curta, encerra essa
transação e somente então chama o modelo. Depois da inferência, abre outra
transação, bloqueia a tarefa e confere se o texto ainda é o mesmo.

Se a tarefa tiver sido editada ou excluída, o vetor antigo não é gravado. Essa
estratégia evita manter locks durante o processamento do modelo e impede
associar um vetor a uma versão diferente do texto.

## 7.12 Busca exata por cosseno

Os projetos demonstrativos são pequenos, portanto a consulta usa busca exata e
não cria índice HNSW. Um CTE materializado filtra projeto, modelo, dimensão e
origem antes de aplicar o operador de distância de cosseno.

A aplicação mostra até dez vizinhos em ordem decrescente de semelhança. Não há
limiar calibrado de duplicidade: textos tematicamente próximos ou até intenções
opostas podem receber valores altos. O resultado é apresentado como sugestão,
não como decisão automática.

## 7.13 Relatórios calculados no PostgreSQL

As contagens são feitas no banco, não em Python. Cada relatório executa uma
única instrução e o mesmo resultado alimenta tabela e gráfico. Isso evita
divergências entre duas implementações da agregação.

`LEFT JOIN` preserva tarefas sem responsável. As consultas não juntam labels,
pois uma relação muitos-para-muitos poderia multiplicar as linhas contadas.

## 7.14 Administração conservadora

A preparação e a remoção exigem proprietário do database ou superusuário,
independentemente do papel armazenado no projeto. Um advisory lock por database
serializa operações administrativas.

A limpeza global:

- inventaria tabelas conhecidas;
- recusa tabelas externas;
- usa `DROP TABLE ... RESTRICT`;
- remove schemas também com `RESTRICT`;
- não remove database, `public` ou pgvector.

Essa política privilegia rollback e preservação diante de dependências
inesperadas.

## 7.15 Limites assumidos

- a aplicação é local e não possui API web;
- papéis não alteram permissões da TUI;
- relatórios representam o estado atual, sem histórico de atribuições;
- o modelo processa até 128 tokens e pode truncar o final de descrições longas;
- a busca semântica não é uma classificação de duplicidade;
- a atualização do DDL não substitui um sistema geral de migrações.

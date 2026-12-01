# 3. Modelo conceitual

O modelo conceitual representa o domínio de gerenciamento de projetos e
tarefas. Ele contém **13 entidades**, sendo dez entidades principais e três
entidades associativas. Assim, o modelo continua atendendo ao mínimo de dez
entidades mesmo quando as associativas são contadas separadamente.

O desenho é dividido em duas áreas lógicas:

- **catálogo global:** participantes, projetos e seus vínculos;
- **dados do projeto:** tarefas e os registros que pertencem ao projeto ativo.

A separação física por schemas é uma decisão do modelo lógico. No modelo
conceitual, `Projeto` continua se relacionando com as entidades operacionais.

## 3.1 Convenção de cardinalidade

O diagrama utiliza a convenção de cardinalidade adotada na disciplina. Para
evitar ambiguidade na leitura, as seções abaixo também descrevem cada regra em
linguagem natural. Ao atualizar o artefato gráfico, deve-se manter a forma de
representação ensinada pelo professor.

## 3.2 Entidades do catálogo global

### Participante

Representa uma pessoa cadastrada no sistema. A identidade é global e pode ser
associada a vários projetos.

**Atributos:**

- `id_participante` — identificador;
- `nome`;
- `email`;
- `nome_usuario`;
- `usuario_banco` — login PostgreSQL associado à identidade, quando houver;
- `criado_em`.

### Projeto

Representa um projeto gerenciado pelo sistema.

**Atributos:**

- `id_projeto` — identificador;
- `nome`;
- `descricao`;
- `nome_schema` — nome do schema que implementa o isolamento;
- `caminho_raiz` — pasta associada ao projeto;
- `criado_em`;
- `ativo`.

### ParticipanteProjeto

Entidade associativa que resolve a relação muitos-para-muitos entre
`Participante` e `Projeto`.

**Atributos:**

- `id_participante`;
- `id_projeto`;
- `papel` — gestor, desenvolvedor ou colaborador;
- `associado_em`.

## 3.3 Entidades do projeto

### Tarefa

Representa uma atividade planejada ou executada pela equipe.

**Atributos:**

- `id_tarefa` — identificador;
- `titulo`;
- `descricao`;
- `criada_em`;
- `prazo`;
- `concluida_em`;
- referências para status, prioridade, categoria, checkpoint e responsável.

### Status

Representa uma situação disponível no fluxo de trabalho. O nome exibido pode
ser alterado; a etapa preserva o significado operacional.

**Atributos:**

- `id_status` — identificador;
- `nome`;
- `descricao`;
- `etapa` — pendente, em andamento ou concluída.

### Prioridade

Representa o grau de urgência de uma tarefa.

**Atributos:**

- `id_prioridade` — identificador;
- `nome`;
- `nivel`.

### Categoria

Representa uma classificação funcional opcional da tarefa.

**Atributos:**

- `id_categoria` — identificador;
- `nome`;
- `descricao`.

### Checkpoint

Representa uma etapa, marco ou objetivo temporal do projeto.

**Atributos:**

- `id_checkpoint` — identificador;
- `nome`;
- `descricao`;
- `data_inicio`;
- `data_fim`.

### Label

Representa uma classificação reutilizável e visual.

**Atributos:**

- `id_label` — identificador;
- `nome`;
- `cor`.

### Comentario

Representa uma observação registrada por um participante sobre uma tarefa.

**Atributos:**

- `id_comentario` — identificador;
- `texto`;
- `criado_em`;
- referência para autor e tarefa.

### EmbeddingTarefa

Representa o vetor calculado a partir do texto de uma tarefa.

**Atributos:**

- `id_embedding` — identificador;
- `vetor`;
- `modelo`;
- `texto_origem`;
- `gerado_em`;
- referência para tarefa.

### TarefaLabel

Entidade associativa que resolve a relação muitos-para-muitos entre `Tarefa` e
`Label`.

**Atributos:**

- `id_tarefa`;
- `id_label`;
- `associada_em`.

### DependenciaTarefa

Entidade associativa recursiva que representa uma relação direcionada de
bloqueio entre duas tarefas.

**Atributos:**

- `id_tarefa_bloqueadora`;
- `id_tarefa_bloqueada`;
- `criada_em`.

## 3.4 Relacionamentos e semântica

| Relacionamento | Semântica |
|---|---|
| Participante — participa de — Projeto | Um participante pode estar em nenhum ou vários projetos; um projeto deve possuir ao menos um participante inicial. |
| Projeto — contém — Tarefa | Um projeto pode possuir nenhuma ou várias tarefas; toda tarefa pertence a um único projeto. |
| Participante — é responsável por — Tarefa | Um participante pode responder por várias tarefas; uma tarefa pode estar sem responsável ou possuir um responsável. |
| Status — classifica — Tarefa | Um status pode classificar várias tarefas; toda tarefa possui exatamente um status. |
| Prioridade — define — Tarefa | Uma prioridade pode ser usada por várias tarefas; toda tarefa possui exatamente uma prioridade. |
| Categoria — organiza — Tarefa | Uma categoria pode organizar várias tarefas; uma tarefa pode não possuir categoria ou possuir uma. |
| Checkpoint — agrupa — Tarefa | Um checkpoint pode agrupar várias tarefas; uma tarefa pode não possuir checkpoint ou possuir um. |
| Tarefa — recebe — Comentario | Uma tarefa pode receber vários comentários; todo comentário pertence a uma tarefa. |
| Participante — escreve — Comentario | Um participante pode escrever vários comentários; todo comentário possui exatamente um autor. |
| Tarefa — possui — Label | Uma tarefa pode possuir várias labels e uma label pode ser usada por várias tarefas. |
| Tarefa — possui — EmbeddingTarefa | Uma tarefa pode ainda não possuir embedding; cada embedding pertence exatamente a uma tarefa. |
| Tarefa — bloqueia — Tarefa | Uma tarefa pode bloquear várias outras e também pode depender de várias tarefas. |

## 3.5 Restrições conceituais

- o responsável e o autor de comentário devem participar do mesmo projeto da
  tarefa;
- uma tarefa não pode bloquear a si mesma;
- dependências não podem formar ciclos;
- uma tarefa possui no máximo um embedding ativo;
- uma associação participante–projeto não pode se repetir;
- uma associação tarefa–label não pode se repetir;
- uma dependência entre o mesmo par orientado de tarefas não pode se repetir.

No modelo lógico, a participação do responsável e do autor é protegida por
chaves estrangeiras compostas. As demais regras são implementadas por chaves,
restrições e triggers.

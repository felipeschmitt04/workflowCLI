# 6. Consultas e visualizações

A aba **Relatórios** executa três consultas agregadas. Cada consulta:

- envolve pelo menos três tabelas;
- projeta duas ou mais colunas;
- utiliza `COUNT` como função de agregação;
- apresenta uma amostra tabular;
- gera um gráfico de barras com as mesmas linhas retornadas pelo SQL.

Os arquivos SQL pertencem ao pacote da aplicação. Os marcadores `{tarefa}`,
`{status}` e `{prioridade}` são substituídos por identificadores qualificados
com `psycopg.sql.Identifier`. Os `%s` recebem valores separadamente.

## 6.1 Conclusões por responsável

**Objetivo:** contar as tarefas atualmente concluídas dentro de um período,
agrupando-as pelo responsável atual. O período padrão é o mês calendário
anterior e pode ser alterado na interface.

**Tabelas envolvidas:** `tarefa`, `status` e `public.participante`.

**Arquivo executado:**
[completed.sql](../src/workflowcli/queries/completed.sql).

```sql
SELECT CASE WHEN u.id_participante IS NULL THEN 'Sem responsável'
            ELSE u.nome || ' (#' || u.id_participante || ')' END AS responsavel,
       COUNT(*) AS concluidas
FROM {tarefa} AS t
JOIN {status} AS s ON s.id_status = t.id_status
LEFT JOIN public.participante AS u ON u.id_participante = t.id_responsavel
WHERE t.id_projeto = %s
  AND s.etapa = 'done'
  AND t.concluida_em >= %s
  AND t.concluida_em < %s
GROUP BY u.id_participante, u.nome
ORDER BY concluidas DESC, responsavel ASC;
```

O intervalo é semiaberto: começa à meia-noite do primeiro dia e termina antes
da meia-noite seguinte ao último dia. Assim, o dia final é incluído por inteiro.

**Amostra de 01/10/2026 a 31/10/2026:**

| Responsável | Concluídas |
|---|---:|
| Ana (#2) | 1 |
| Bruno (#3) | 1 |

**Representação visual:**
[completed.svg](report-examples/completed.svg).

**Amostra exportada:**
[completed.csv](report-examples/completed.csv).

## 6.2 Distribuição por status e prioridade

**Objetivo:** apresentar todas as tarefas do projeto agrupadas pela combinação
de status e prioridade. A consulta representa o estado atual e não utiliza
filtro de datas.

**Tabelas envolvidas:** `tarefa`, `status` e `prioridade`.

**Arquivo executado:**
[distribution.sql](../src/workflowcli/queries/distribution.sql).

```sql
SELECT s.nome AS status, p.nome AS prioridade, COUNT(*) AS tarefas
FROM {tarefa} AS t
JOIN {status} AS s ON s.id_status = t.id_status
JOIN {prioridade} AS p ON p.id_prioridade = t.id_prioridade
WHERE t.id_projeto = %s
GROUP BY s.id_status, s.nome, p.id_prioridade, p.nome, p.nivel
ORDER BY tarefas DESC, s.nome ASC, p.nivel DESC, p.nome ASC;
```

Labels não participam do `JOIN`, pois uma tarefa com várias labels produziria
várias linhas e inflaria a contagem. Como status e prioridade são obrigatórios,
cada tarefa aparece em exatamente um grupo.

**Amostra:**

| Status | Prioridade | Tarefas |
|---|---|---:|
| pendente | baixa | 2 |
| concluída | alta | 1 |
| concluída | média | 1 |
| em andamento | média | 1 |
| pendente | alta | 1 |

**Representação visual:**
[distribution.svg](report-examples/distribution.svg).

**Amostra exportada:**
[distribution.csv](report-examples/distribution.csv).

## 6.3 Tarefas em aberto por responsável e prioridade

**Objetivo:** contar tarefas pendentes ou em andamento, agrupando-as pelo
responsável e pela prioridade. A consulta mede quantidade de tarefas, não horas
ou complexidade.

**Tabelas envolvidas:** `tarefa`, `public.participante`, `prioridade` e
`status`.

**Arquivo executado:**
[workload.sql](../src/workflowcli/queries/workload.sql).

```sql
SELECT CASE WHEN u.id_participante IS NULL THEN 'Sem responsável'
            ELSE u.nome || ' (#' || u.id_participante || ')' END AS responsavel,
       p.nome AS prioridade, COUNT(*) AS tarefas_em_aberto
FROM {tarefa} AS t
LEFT JOIN public.participante AS u ON u.id_participante = t.id_responsavel
JOIN {prioridade} AS p ON p.id_prioridade = t.id_prioridade
JOIN {status} AS s ON s.id_status = t.id_status
WHERE t.id_projeto = %s AND s.etapa IN ('pending', 'progress')
GROUP BY u.id_participante, u.nome, p.id_prioridade, p.nome, p.nivel
ORDER BY tarefas_em_aberto DESC, responsavel ASC, p.nivel DESC, p.nome ASC;
```

O `LEFT JOIN` preserva tarefas sem responsável. O agrupamento inclui o ID do
participante para não fundir pessoas homônimas.

**Amostra:**

| Responsável | Prioridade | Tarefas em aberto |
|---|---|---:|
| Ana (#2) | baixa | 2 |
| Bruno (#3) | média | 1 |
| Sem responsável | alta | 1 |

**Representação visual:**
[workload.svg](report-examples/workload.svg).

**Amostra exportada:**
[workload.csv](report-examples/workload.csv).

## 6.4 Execução na aplicação

Na TUI, abra **Relatórios** ou pressione `F3`. A interface seleciona uma
especificação fechada, valida o acesso e executa o SQL dentro de uma transação.
O resultado é convertido em linhas formadas por dimensões e contagem. Essas
mesmas linhas alimentam a tabela e o gráfico; não existe uma segunda agregação
em Python.

Ao trocar de projeto, o serviço de relatórios é recriado para o novo contexto e
os resultados anteriores são descartados. Uma consulta vazia mostra total zero
e não desenha barras fictícias.

## 6.5 Origem das amostras

As tabelas e capturas desta seção foram produzidas com seis tarefas fictícias
em um banco PostgreSQL temporário. A base continha duas tarefas concluídas em
outubro de 2026 e quatro abertas. O banco foi removido ao final da validação e
nenhum dado do usuário foi utilizado.

Os resultados completos estão em
[results.json](report-examples/results.json). Essa base reduzida foi escolhida
para tornar os cálculos fáceis de conferir no relatório; ela é independente das
cargas de demonstração com 30 ou 120 tarefas usadas em outros testes.

# Exemplos de relatórios

Resultados obtidos com as consultas reais em uma base PostgreSQL temporária,
com seis tarefas fictícias. Estes arquivos não contêm dados do projeto do usuário.

| Consulta | Tabela CSV | Captura da TUI | Total |
|---|---|---|---:|
| Conclusões por responsável, outubro de 2026 | [CSV](completed.csv) | [SVG](completed.svg) | 2 |
| Distribuição por status e prioridade | [CSV](distribution.csv) | [SVG](distribution.svg) | 6 |
| Tarefas em aberto por responsável e prioridade | [CSV](workload.csv) | [SVG](workload.svg) | 4 |

As capturas mostram tabela e gráfico executando sobre a mesma base. Abra os
SVGs em um navegador ou visualizador compatível. Os dados completos estão em
[results.json](results.json), e o SQL com a explicação das regras está em
[Consultas e visualizações](../06-consultas.md).

A base tinha duas tarefas concluídas em 15/10/2026 (Ana/alta e Bruno/média),
duas pendentes de prioridade baixa para Ana, uma em andamento de prioridade
média para Bruno e uma pendente de prioridade alta sem responsável. Os IDs
2 e 3 desses participantes pertencem apenas à base de demonstração.

Os arquivos CSV são amostras produzidas na validação, e não um recurso de
exportação disponível no menu da aplicação. O banco temporário foi removido
ao fim da checagem; nenhum exemplo foi inserido no banco do usuário.

As capturas `application-tasks`, `application-projects`, `application-team` e
`application-catalog` apresentam os demais módulos da TUI com dados fictícios.
Elas, assim como a captura de tarefas em aberto, podem ser regeneradas com
`scripts/generate_report_screenshots.py`.

## Outros artefatos de validação

Os arquivos desta pasta utilizam conjuntos de dados diferentes conforme a
finalidade:

| Arquivo | Finalidade |
|---|---|
| [application-validation.json](application-validation.json) | Resultado de uma execução completa anterior da suíte em dois databases descartáveis. |
| [installation-validation.json](installation-validation.json) | Instalação isolada do pacote no Python mínimo, recursos empacotados, TUI, relatórios e embeddings. |
| [semantic-validation.json](semantic-validation.json) | Inferência com 24 tarefas, ranking local e conferência contra pgvector. |
| [development-data.json](development-data.json) | Resumo da carga fictícia ampliada com 120 tarefas. |
| [theme-contrast.json](theme-contrast.json) | Medições das quatro paletas alternativas. |

A carga da administração possui 120 tarefas fictícias, derivadas de
`development.json`, e é independente da base de seis tarefas usada nas figuras
do relatório. Os números não devem ser comparados como se viessem da mesma
execução.

Os arquivos registram a data e as condições da validação. Quando código ou
testes forem alterados, a evidência correspondente deve ser gerada novamente em
vez de apenas editar seus totais manualmente.

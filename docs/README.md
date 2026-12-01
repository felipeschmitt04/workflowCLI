# Documentação do workflowCLI

O [README principal](../README.md) apresenta o sistema e as instruções de execução. Este índice reúne a documentação técnica e o material acadêmico que fundamentam o projeto.

## Roteiro de leitura

| Documento | O que explica |
| --- | --- |
| [01 · Objetivo e escopo](01-objetivo-e-escopo.md) | Problema, usuários, funcionalidades e limites do sistema. |
| [02 · Requisitos](02-requisitos.md) | Requisitos funcionais, não funcionais e regras de negócio. |
| [03 · Modelo conceitual](03-modelo-conceitual.md) | Entidades, relacionamentos e cardinalidades do domínio. |
| [04 · Modelo lógico](04-modelo-logico.md) | Relações, chaves, normalização e organização por schemas. |
| [05 · Script DDL](05-script-ddl.md) | Estrutura SQL, provisionamento e integridade. |
| [06 · Consultas e visualizações](06-consultas.md) | SQL dos três relatórios, amostras e interpretação dos resultados. |
| [07 · Decisões de projeto](07-decisoes-de-projeto.md) | Motivações, alternativas e custos das escolhas técnicas. |
| [08 · Desenvolvimento e validação](08-desenvolvimento-e-validacao.md) | Ambiente, testes e ferramentas de verificação. |
| [09 · Guia da implementação](09-guia-da-implementacao.md) | Como os fluxos percorrem interface, serviços, repositórios e banco. |

Para revisar o código, comece pelo [serviço de tarefas](../src/workflowcli/services/task_service.py), pelo [repositório correspondente](../src/workflowcli/repositories/task_repository.py) e pelo [DDL](../scripts/ddl.sql). A [validação de dependências](../scripts/ddl.sql) e o [serviço de embeddings](../src/workflowcli/services/embedding_service.py) concentram duas decisões de consistência importantes.

## Diagramas e material acadêmico

- [Diagrama conceitual](Diagrama_Conceitual.png).
- [Diagrama lógico](Diagrama_Logico.png).
- [Relatório em PDF](relatorio/relatorio.pdf) e [instruções de compilação](relatorio/README.md).
- [Apresentação em PDF](slides/apresentacao.pdf) e [fontes Beamer](slides/README.md).
- [Telas, amostras e evidências de validação](report-examples/README.md).

Os PDFs preservam o material da apresentação acadêmica. Para os comandos e o comportamento da versão atual, consulte o [README principal](../README.md), os documentos técnicos e os testes. As capturas e os dados de exemplo são fictícios; as evidências de validação são registros datados, não resultados de uma execução contínua.

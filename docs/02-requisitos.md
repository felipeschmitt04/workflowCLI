# 2. Requisitos

Os requisitos abaixo descrevem a versão acadêmica implementada. Integrações
externas não fazem parte deste recorte.

## 2.1 Requisitos funcionais

### Projetos e contexto

- **RF01:** permitir criar um projeto e seu schema PostgreSQL exclusivo.
- **RF02:** permitir consultar e selecionar os projetos acessíveis ao operador.
- **RF03:** permitir alterar nome e descrição de um projeto.
- **RF04:** permitir excluir um projeto, seu schema e seus vínculos após
  confirmação explícita.
- **RF05:** localizar o marcador do projeto na pasta atual ou em uma pasta
  superior.
- **RF06:** recuperar o marcador quando o projeto já estiver cadastrado para a
  pasta e o operador possuir acesso.
- **RF07:** impedir que um contexto associe o ID de um projeto ao schema de
  outro projeto.

### Participantes e equipe

- **RF08:** permitir cadastrar, consultar, alterar e excluir participantes.
- **RF09:** manter cada participante como identidade global, reutilizável em
  diferentes projetos.
- **RF10:** permitir vincular um participante existente a um projeto.
- **RF11:** permitir alterar o papel do participante no projeto.
- **RF12:** permitir remover o vínculo sem excluir o cadastro global.
- **RF13:** impedir a exclusão ou desvinculação quando existirem dependências
  que devam ser preservadas.
- **RF14:** impedir que o operador remova a própria identidade ou seu vínculo
  com o projeto ativo pela interface.

### Tarefas e cadastros

- **RF15:** permitir cadastrar, consultar, alterar e excluir tarefas.
- **RF16:** registrar título, descrição, status, prioridade, prazo,
  responsável, categoria e checkpoint, respeitando os campos opcionais.
- **RF17:** garantir que toda tarefa pertença ao projeto do schema ativo.
- **RF18:** permitir CRUD de categorias, checkpoints, status, prioridades e
  labels.
- **RF19:** classificar cada status em uma etapa estável: pendente, em andamento
  ou concluída.
- **RF20:** manter a data de conclusão coerente com a etapa do status.
- **RF21:** permitir buscar tarefas por ID, título, descrição, status,
  prioridade, responsável, categoria, checkpoint e labels, ignorando acentos.
- **RF21a:** permitir filtrar tarefas por etapa e exibir apenas as tarefas
  atribuídas à identidade atual.
- **RF21b:** permitir avançar o status da tarefa selecionada sem abrir o
  formulário completo.

### Comentários, labels e dependências

- **RF22:** permitir criar, consultar, alterar e excluir comentários.
- **RF23:** permitir que somente o autor altere ou exclua seu comentário.
- **RF24:** permitir associar, consultar, trocar e remover labels de uma tarefa.
- **RF25:** permitir criar, consultar, alterar e excluir dependências entre
  tarefas do mesmo projeto.
- **RF26:** rejeitar dependências repetidas, autorreferentes ou que criem ciclos
  diretos ou indiretos.

### Consultas e visualizações

- **RF27:** executar três consultas agregadas, cada uma envolvendo ao menos
  três tabelas e uma função de agregação.
- **RF28:** apresentar o resultado de cada consulta em formato tabular.
- **RF29:** apresentar um gráfico associado ao mesmo resultado tabular.
- **RF30:** permitir escolher o período da consulta de conclusões.

### Administração do banco

- **RF31:** conectar-se a um banco PostgreSQL já existente.
- **RF32:** criar o catálogo e as tabelas a partir de um banco vazio.
- **RF33:** inserir valores iniciais de status e prioridade ao provisionar um
  projeto.
- **RF34:** carregar um conjunto de dados fictícios por uma opção da aplicação.
- **RF35:** permitir repetir a carga demonstrativa sem duplicar as tarefas já
  identificadas.
- **RF36:** permitir eliminar todas as tabelas do workflowCLI mediante
  confirmação que contenha o nome exato do banco.
- **RF37:** recusar a limpeza global quando o banco possuir tabelas externas ao
  sistema ou objetos dependentes.

### Inteligência artificial

- **RF38:** gerar embeddings a partir do título e da descrição das tarefas.
- **RF39:** armazenar o vetor, o modelo, o texto de origem e a data de geração.
- **RF40:** identificar embeddings ausentes, incompatíveis ou desatualizados.
- **RF41:** buscar tarefas semanticamente semelhantes somente dentro do projeto
  ativo.
- **RF42:** permitir gerar, regenerar, consultar e remover o embedding de uma
  tarefa sem excluir a tarefa.
- **RF43:** apresentar a semelhança como apoio à decisão, sem classificar ou
  remover registros automaticamente.

### Interface e comandos

- **RF44:** disponibilizar um menu principal com acesso a tarefas, projetos,
  equipe, cadastros, relatórios e administração.
- **RF45:** permitir iniciar a aplicação com `workflowcli`, `workflowcli .` ou
  `workflowcli open`.
- **RF46:** permitir criar projetos com `workflowcli init`.
- **RF47:** permitir listar projetos e administrar o banco por comandos
  específicos.
- **RF48:** adaptar a interface a diferentes tamanhos de terminal.

## 2.2 Requisitos não funcionais

- **RNF01:** a aplicação deve ser desenvolvida em Python 3.12 ou superior.
- **RNF02:** a interface deve utilizar Textual e executar no terminal.
- **RNF03:** a persistência deve utilizar PostgreSQL com pgvector.
- **RNF04:** valores SQL devem ser enviados como parâmetros, sem concatenação
  de entrada do usuário.
- **RNF05:** schemas e tabelas dinâmicos devem ser compostos como
  identificadores SQL.
- **RNF06:** nomes de schema devem ser validados antes de qualquer operação.
- **RNF07:** o marcador local não deve armazenar credenciais.
- **RNF08:** cada operação de domínio deve validar o acesso ao projeto.
- **RNF09:** gravações relacionadas devem ser atômicas e sofrer rollback em
  caso de falha.
- **RNF10:** a geração de embeddings não deve manter transações abertas durante
  a inferência.
- **RNF11:** depois do preparo inicial, a inferência deve funcionar sem um
  serviço externo.
- **RNF12:** operações destrutivas devem exigir confirmação explícita.
- **RNF13:** a aplicação deve preservar dados em falhas de validação ou de
  integridade.
- **RNF14:** datas exibidas ao usuário devem usar o formato brasileiro
  `DD/MM/AAAA`.

## 2.3 Regras de negócio

- **RN01:** e-mail e nome de usuário identificam participantes globalmente e
  devem ser únicos.
- **RN02:** schema e caminho raiz identificam projetos e devem ser únicos.
- **RN03:** um participante só pode possuir um vínculo com o mesmo projeto.
- **RN04:** o responsável e o autor de comentário devem estar associados ao
  projeto.
- **RN05:** toda tarefa deve possuir exatamente um status e uma prioridade.
- **RN06:** categoria, checkpoint e responsável são opcionais.
- **RN07:** o nível da prioridade deve ser inteiro positivo e único no schema.
- **RN08:** a data final de um checkpoint não pode anteceder a data inicial.
- **RN09:** títulos de tarefa e textos de comentário não podem ser vazios.
- **RN10:** uma tarefa não pode bloquear a si mesma nem participar de um ciclo
  de dependências.
- **RN11:** excluir uma tarefa remove seus comentários, embeddings,
  associações de labels e dependências.
- **RN12:** excluir categoria ou checkpoint deixa a referência da tarefa nula.
- **RN13:** status e prioridades em uso não podem ser excluídos.
- **RN14:** a etapa `done` preenche a data de conclusão; reabrir a tarefa limpa
  essa data.
- **RN15:** uma tarefa bloqueada só pode entrar na etapa `done` quando todas as
  suas tarefas bloqueadoras estiverem concluídas.
- **RN16:** o ranking semântico considera somente vetores atuais, de mesmo
  modelo e mesma dimensão.

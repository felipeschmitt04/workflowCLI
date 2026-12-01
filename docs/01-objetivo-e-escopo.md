# 1. Objetivo geral e escopo

## 1.1 Objetivo geral

O workflowCLI é um sistema de gerenciamento de projetos e tarefas destinado a
pequenas equipes, como grupos de estudantes, pesquisadores e desenvolvedores.
Seu objetivo é centralizar em um banco PostgreSQL as informações de projetos,
participantes, tarefas, responsáveis, prioridades, prazos, classificações e
dependências, oferecendo uma interface de terminal para consultar e manter
esses dados. Cada projeto possui um espaço de dados isolado, enquanto as
identidades dos participantes podem ser reutilizadas em diferentes projetos.
Além das operações de cadastro, o sistema produz relatórios agregados para
apoiar o acompanhamento do trabalho e utiliza embeddings para localizar
tarefas semanticamente semelhantes, mantendo a decisão final com o usuário.

## 1.2 Problema tratado

Equipes pequenas precisam acompanhar atividades, responsáveis, prazos e
bloqueios sem perder a relação entre as informações. Quando esses dados ficam
espalhados em anotações e arquivos, torna-se difícil responder perguntas
simples: quais tarefas estão abertas, quem está responsável, quais atividades
foram concluídas, que itens estão bloqueados e onde há trabalho possivelmente
duplicado.

O workflowCLI reúne essas informações em um modelo relacional com regras de
integridade. A interface TUI permite operar o sistema pelo terminal, com
navegação por teclado ou mouse, sem exigir uma aplicação web ou gráfica
convencional.

## 1.3 Usuários e identidade

O domínio possui participantes globais. Um participante pode estar associado a
vários projetos e recebe um papel diferente em cada vínculo: gestor,
desenvolvedor ou colaborador.

Na versão local, o operador é identificado pelo login PostgreSQL autenticado,
armazenado em `participante.usuario_banco`. Antes de acessar um projeto, a
aplicação verifica se esse login corresponde a uma identidade ativa e vinculada
ao projeto. Os papéis representam a função da pessoa na equipe, mas não criam
níveis diferentes de permissão dentro da TUI.

## 1.4 Escopo funcional

O sistema inclui:

- criação, consulta, edição, seleção e exclusão de projetos;
- cadastro global de participantes;
- associação e desvinculação de participantes e projetos;
- criação, consulta, edição e exclusão de tarefas;
- manutenção de status, prioridades, categorias, checkpoints e labels;
- definição de responsável, prazo, categoria e checkpoint da tarefa;
- comentários com autoria;
- associações muitos-para-muitos entre tarefas e labels;
- dependências direcionadas entre tarefas, sem ciclos;
- três consultas agregadas com tabela e gráfico;
- criação, atualização, carga demonstrativa e remoção das tabelas;
- geração, consulta, regeneração e remoção de embeddings;
- busca de tarefas semanticamente semelhantes.

## 1.5 Organização dos projetos

O banco utiliza a estratégia **schema-per-project**:

- `public` contém participantes, projetos e associações de acesso;
- cada projeto possui um schema exclusivo;
- o schema do projeto contém tarefas e os demais dados operacionais;
- tabelas de projetos diferentes não compartilham registros.

O nome físico do schema é registrado no catálogo global. A pasta associada ao
projeto contém um marcador `.workflowcli/context.json` com o ID e o nome do
schema. O marcador serve para descoberta de contexto e não armazena senhas.

## 1.6 Fluxos principais

### Inicialização

Ao executar `workflowcli` em uma pasta sem projeto válido, o sistema abre um
assistente. Após a confirmação, cria ou reutiliza a identidade do operador,
cadastra o projeto, associa os dois registros, provisiona o schema e grava o
marcador local.

### Operação cotidiana

Com o projeto aberto, o usuário navega pelas áreas de Tarefas, Projetos,
Equipe, Cadastros, Relatórios e Configurações. Todas as operações consultam o
contexto ativo e validam novamente o acesso antes de executar SQL.

### Administração

Um proprietário do banco ou superusuário pode preparar a estrutura, carregar
dados fictícios, consultar o inventário de tabelas e eliminar toda a estrutura
do workflowCLI. Operações destrutivas exigem confirmação explícita.

### Busca semântica

O sistema transforma o título e a descrição de cada tarefa em um vetor. A
busca compara vetores do mesmo projeto e apresenta um ranking de proximidade.
Ela não une, remove ou modifica tarefas automaticamente.

## 1.7 Fora do escopo

Não fazem parte da versão acadêmica:

- API web ou sincronização entre computadores;
- autenticação social ou gerenciamento de senhas da aplicação;
- integrações externas de versionamento ou hospedagem de código;
- permissões diferentes na TUI conforme o papel do participante;
- edição colaborativa em tempo real;
- classificação automática ou remoção de tarefas pela IA.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS public.participante (
  id_participante INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  nome            VARCHAR(100) NOT NULL,
  email           VARCHAR(100) NOT NULL UNIQUE,
  nome_usuario    VARCHAR(50) NOT NULL UNIQUE,
  usuario_banco   NAME UNIQUE,
  criado_em       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE public.participante
  ADD COLUMN IF NOT EXISTS usuario_banco NAME UNIQUE;

CREATE TABLE IF NOT EXISTS public.projeto (
  id_projeto    INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  nome          VARCHAR(150) NOT NULL,
  nome_schema   VARCHAR(63) NOT NULL UNIQUE,
  descricao     TEXT,
  caminho_raiz  TEXT NOT NULL UNIQUE,
  criado_em     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  ativo         BOOLEAN NOT NULL DEFAULT TRUE,

  CONSTRAINT projeto_nome_schema_valido
      CHECK (nome_schema ~ '^[a-z][a-z0-9_]{0,62}$')
);

CREATE TABLE IF NOT EXISTS public.participante_projeto (
  id_participante INTEGER NOT NULL,
  id_projeto      INTEGER NOT NULL,
  papel           VARCHAR(50) NOT NULL DEFAULT 'desenvolvedor',
  associado_em    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

  PRIMARY KEY (id_participante, id_projeto),

  CONSTRAINT participante_projeto_participante_fk
    FOREIGN KEY (id_participante)
    REFERENCES public.participante (id_participante)
    ON DELETE RESTRICT,

  CONSTRAINT participante_projeto_projeto_fk
    FOREIGN KEY (id_projeto)
    REFERENCES public.projeto (id_projeto)
    ON DELETE RESTRICT
);

CREATE OR REPLACE FUNCTION public.sincronizar_conclusao_tarefa()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = pg_catalog
AS $$
DECLARE
  v_concluida BOOLEAN;
BEGIN
  EXECUTE format(
      'SELECT etapa = %L FROM %I.status WHERE id_status = $1',
      'done', TG_TABLE_SCHEMA
  ) INTO v_concluida USING NEW.id_status;

  IF coalesce(v_concluida, FALSE) THEN
      NEW.concluida_em := coalesce(NEW.concluida_em, CURRENT_TIMESTAMP);
  ELSE
      NEW.concluida_em := NULL;
  END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION public.validar_dependencia_tarefa()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = pg_catalog
AS $$
DECLARE
  v_projeto INTEGER;
  v_ciclo BOOLEAN;
  v_status_incoerente BOOLEAN;
  v_bloqueadora_antiga INTEGER;
  v_bloqueada_antiga INTEGER;
BEGIN
  IF NEW.id_tarefa_bloqueadora = NEW.id_tarefa_bloqueada THEN
    RAISE EXCEPTION 'Uma tarefa não pode bloquear a si mesma' USING ERRCODE = '23514';
  END IF;

  EXECUTE format('SELECT id_projeto FROM %I.contexto_projeto', TG_TABLE_SCHEMA) INTO v_projeto;
  PERFORM pg_advisory_xact_lock(7129, v_projeto);
  IF TG_OP = 'UPDATE' THEN
    v_bloqueadora_antiga := OLD.id_tarefa_bloqueadora;
    v_bloqueada_antiga := OLD.id_tarefa_bloqueada;
  END IF;

  EXECUTE format($query$
      WITH RECURSIVE alcancaveis(id) AS (
          SELECT $1::INTEGER
          UNION
          SELECT d.id_tarefa_bloqueada
          FROM %I.dependencia_tarefa d JOIN alcancaveis a ON d.id_tarefa_bloqueadora = a.id
          WHERE NOT (d.id_tarefa_bloqueadora IS NOT DISTINCT FROM $3
                 AND d.id_tarefa_bloqueada IS NOT DISTINCT FROM $4)
      )
      SELECT EXISTS (SELECT 1 FROM alcancaveis WHERE id = $2)
  $query$, TG_TABLE_SCHEMA)
  INTO v_ciclo USING NEW.id_tarefa_bloqueada, NEW.id_tarefa_bloqueadora,
                    v_bloqueadora_antiga, v_bloqueada_antiga;
  IF v_ciclo THEN
    RAISE EXCEPTION 'Esta dependência criaria um ciclo' USING ERRCODE = '23514';
  END IF;

  EXECUTE format($query$
      SELECT bloqueadora_status.etapa <> 'done' AND bloqueada_status.etapa = 'done'
      FROM %I.tarefa bloqueadora
      JOIN %I.status bloqueadora_status
        ON bloqueadora_status.id_status = bloqueadora.id_status
      JOIN %I.tarefa bloqueada ON bloqueada.id_tarefa = $2
      JOIN %I.status bloqueada_status
        ON bloqueada_status.id_status = bloqueada.id_status
      WHERE bloqueadora.id_tarefa = $1
  $query$, TG_TABLE_SCHEMA, TG_TABLE_SCHEMA, TG_TABLE_SCHEMA, TG_TABLE_SCHEMA)
  INTO v_status_incoerente
  USING NEW.id_tarefa_bloqueadora, NEW.id_tarefa_bloqueada;
  IF coalesce(v_status_incoerente, FALSE) THEN
    RAISE EXCEPTION 'Uma tarefa concluída não pode depender de uma tarefa não concluída'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION public.validar_conclusao_tarefa()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = pg_catalog
AS $$
DECLARE
  v_projeto INTEGER;
  v_bloqueada BOOLEAN;
BEGIN
  EXECUTE format('SELECT id_projeto FROM %I.contexto_projeto', TG_TABLE_SCHEMA)
    INTO v_projeto;
  PERFORM pg_advisory_xact_lock(7129, v_projeto);

  EXECUTE format($query$
      SELECT EXISTS (
          SELECT 1
          FROM %I.status destino
          JOIN %I.dependencia_tarefa d
            ON d.id_tarefa_bloqueada = $1
          JOIN %I.tarefa bloqueadora
            ON bloqueadora.id_tarefa = d.id_tarefa_bloqueadora
          JOIN %I.status atual
            ON atual.id_status = bloqueadora.id_status
          WHERE destino.id_status = $2
            AND destino.etapa = 'done'
            AND atual.etapa <> 'done'
      )
  $query$, TG_TABLE_SCHEMA, TG_TABLE_SCHEMA, TG_TABLE_SCHEMA, TG_TABLE_SCHEMA)
  INTO v_bloqueada USING NEW.id_tarefa, NEW.id_status;

  IF v_bloqueada THEN
    RAISE EXCEPTION 'A tarefa possui dependências bloqueadoras não concluídas'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION public.criar_schema_projeto(
  p_nome_schema TEXT,
  p_id_projeto INTEGER
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
  v_nome_schema TEXT;
  v_status_novo BOOLEAN;
  v_prioridade_nova BOOLEAN;
BEGIN
  IF p_nome_schema IS NULL
      OR p_nome_schema !~ '^[a-z][a-z0-9_]{0,62}$' THEN
      RAISE EXCEPTION
          'Nome de schema inválido: %. Use letras minúsculas, números e underscore.',
          p_nome_schema;
  END IF;

  IF p_nome_schema IN ('public', 'information_schema')
      OR left(p_nome_schema, 3) = 'pg_' THEN
      RAISE EXCEPTION
          'O schema % não pode ser utilizado como schema de projeto.',
          p_nome_schema;
  END IF;

  SELECT nome_schema
    INTO v_nome_schema
    FROM public.projeto
   WHERE id_projeto = p_id_projeto;

  IF NOT FOUND OR v_nome_schema <> p_nome_schema THEN
      RAISE EXCEPTION
          'Projeto % não encontrado ou schema incompatível: %.',
          p_id_projeto, p_nome_schema;
  END IF;

  EXECUTE format('CREATE SCHEMA IF NOT EXISTS %I', p_nome_schema);
  v_status_novo := to_regclass(format('%I.status', p_nome_schema)) IS NULL;
  v_prioridade_nova := to_regclass(format('%I.prioridade', p_nome_schema)) IS NULL;

  EXECUTE format($sql$
      CREATE TABLE IF NOT EXISTS %I.contexto_projeto (
          id_projeto INTEGER PRIMARY KEY,

          CONSTRAINT contexto_projeto_fk
              FOREIGN KEY (id_projeto)
              REFERENCES public.projeto (id_projeto)
              ON DELETE RESTRICT
      )
  $sql$, p_nome_schema);

  EXECUTE format(
      'INSERT INTO %I.contexto_projeto (id_projeto) VALUES ($1) ON CONFLICT DO NOTHING',
      p_nome_schema
  ) USING p_id_projeto;

  EXECUTE format($sql$
      CREATE TABLE IF NOT EXISTS %I.status (
          id_status   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          nome        VARCHAR(50) NOT NULL UNIQUE,
          descricao   TEXT,
          etapa       VARCHAR(20) NOT NULL DEFAULT 'pending',
          CONSTRAINT status_etapa_valida CHECK (etapa IN ('pending', 'progress', 'done'))
      )
  $sql$, p_nome_schema);

  EXECUTE format('ALTER TABLE %I.status ADD COLUMN IF NOT EXISTS etapa VARCHAR(20)', p_nome_schema);
  EXECUTE format($sql$
      UPDATE %I.status SET etapa = CASE
          WHEN nome = 'concluída' THEN 'done'
          WHEN nome = 'em andamento' THEN 'progress'
          ELSE 'pending' END
      WHERE etapa IS NULL
  $sql$, p_nome_schema);
  EXECUTE format('ALTER TABLE %I.status ALTER COLUMN etapa SET DEFAULT %L', p_nome_schema, 'pending');
  EXECUTE format('ALTER TABLE %I.status ALTER COLUMN etapa SET NOT NULL', p_nome_schema);
  EXECUTE format('ALTER TABLE %I.status DROP CONSTRAINT IF EXISTS status_etapa_valida', p_nome_schema);
  EXECUTE format($sql$
      ALTER TABLE %I.status ADD CONSTRAINT status_etapa_valida
      CHECK (etapa IN ('pending', 'progress', 'done'))
  $sql$, p_nome_schema);

  EXECUTE format($sql$
      CREATE TABLE IF NOT EXISTS %I.prioridade (
          id_prioridade INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          nome          VARCHAR(50) NOT NULL UNIQUE,
          nivel         INTEGER NOT NULL UNIQUE,
          CONSTRAINT prioridade_nivel_positivo CHECK (nivel > 0)
      )
  $sql$, p_nome_schema);

  EXECUTE format($sql$
      CREATE TABLE IF NOT EXISTS %I.categoria (
          id_categoria INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          nome         VARCHAR(100) NOT NULL UNIQUE,
          descricao    TEXT
      )
  $sql$, p_nome_schema);

  EXECUTE format($sql$
      CREATE TABLE IF NOT EXISTS %I.checkpoint (
          id_checkpoint    INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          nome        VARCHAR(150) NOT NULL,
          descricao   TEXT,
          data_inicio DATE,
          data_fim    DATE,

          CONSTRAINT checkpoint_datas_validas
              CHECK (
                  data_fim IS NULL
                  OR data_inicio IS NULL
                  OR data_fim >= data_inicio
              )
      )
  $sql$, p_nome_schema);

  EXECUTE format($sql$
      CREATE TABLE IF NOT EXISTS %I.label (
          id_label INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          nome        VARCHAR(100) NOT NULL UNIQUE,
          cor         VARCHAR(20)
      )
  $sql$, p_nome_schema);

  EXECUTE format($sql$
      CREATE TABLE IF NOT EXISTS %I.tarefa (
          id_tarefa       INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          titulo          VARCHAR(200) NOT NULL,
          descricao       TEXT,
          criada_em       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
          prazo           DATE,
          concluida_em    TIMESTAMPTZ,

          id_status       INTEGER NOT NULL,
          id_prioridade   INTEGER NOT NULL,
          id_categoria    INTEGER,
          id_checkpoint        INTEGER,
          id_responsavel  INTEGER,
          id_projeto      INTEGER NOT NULL,

          CONSTRAINT tarefa_status_fk
              FOREIGN KEY (id_status)
              REFERENCES %I.status (id_status)
              ON DELETE RESTRICT,

          CONSTRAINT tarefa_prioridade_fk
              FOREIGN KEY (id_prioridade)
              REFERENCES %I.prioridade (id_prioridade)
              ON DELETE RESTRICT,

          CONSTRAINT tarefa_categoria_fk
              FOREIGN KEY (id_categoria)
              REFERENCES %I.categoria (id_categoria)
              ON DELETE SET NULL,

          CONSTRAINT tarefa_checkpoint_fk
              FOREIGN KEY (id_checkpoint)
              REFERENCES %I.checkpoint (id_checkpoint)
              ON DELETE SET NULL,

          CONSTRAINT tarefa_responsavel_fk
              FOREIGN KEY (id_responsavel, id_projeto)
              REFERENCES public.participante_projeto (id_participante, id_projeto)
              ON DELETE RESTRICT,

          CONSTRAINT tarefa_projeto_fk
              FOREIGN KEY (id_projeto)
              REFERENCES %I.contexto_projeto (id_projeto)
              ON DELETE RESTRICT,

          CONSTRAINT tarefa_titulo_nao_vazio
              CHECK (length(trim(titulo)) > 0)
      )
  $sql$, p_nome_schema, p_nome_schema, p_nome_schema,
        p_nome_schema, p_nome_schema, p_nome_schema);

  IF v_status_novo THEN
    EXECUTE format($sql$
      INSERT INTO %I.status (nome, descricao, etapa)
      VALUES
          ('pendente', 'Tarefa ainda não iniciada', 'pending'),
          ('em andamento', 'Tarefa em execução', 'progress'),
          ('concluída', 'Tarefa finalizada', 'done')
      ON CONFLICT (nome) DO NOTHING
    $sql$, p_nome_schema);
  END IF;

  EXECUTE format(
      'ALTER TABLE %I.tarefa DROP CONSTRAINT IF EXISTS tarefa_conclusao_coerente',
      p_nome_schema
  );
  EXECUTE format($sql$
      CREATE OR REPLACE TRIGGER tarefa_sincronizar_conclusao
      BEFORE INSERT OR UPDATE ON %I.tarefa
      FOR EACH ROW EXECUTE FUNCTION public.sincronizar_conclusao_tarefa()
  $sql$, p_nome_schema);

  IF v_prioridade_nova THEN
    EXECUTE format($sql$
      INSERT INTO %I.prioridade (nome, nivel)
      VALUES
          ('baixa', 1),
          ('média', 2),
          ('alta', 3)
      ON CONFLICT (nome) DO NOTHING
    $sql$, p_nome_schema);
  END IF;

  EXECUTE format($sql$
      CREATE TABLE IF NOT EXISTS %I.embedding_tarefa (
          id_embedding INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          id_tarefa   INTEGER NOT NULL UNIQUE,
          vetor       vector NOT NULL,
          modelo      VARCHAR(100) NOT NULL,
          texto_origem TEXT,
          gerado_em   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

          CONSTRAINT embedding_tarefa_tarefa_fk
              FOREIGN KEY (id_tarefa)
              REFERENCES %I.tarefa (id_tarefa)
              ON DELETE CASCADE
      )
  $sql$, p_nome_schema, p_nome_schema);

  EXECUTE format('ALTER TABLE %I.embedding_tarefa ADD COLUMN IF NOT EXISTS texto_origem TEXT', p_nome_schema);

  EXECUTE format($sql$
      CREATE TABLE IF NOT EXISTS %I.comentario (
          id_comentario INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          id_tarefa     INTEGER NOT NULL,
          id_autor      INTEGER NOT NULL,
          id_projeto    INTEGER NOT NULL,
          texto         TEXT NOT NULL,
          criado_em     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

          CONSTRAINT comentario_tarefa_fk
              FOREIGN KEY (id_tarefa)
              REFERENCES %I.tarefa (id_tarefa)
              ON DELETE CASCADE,

          CONSTRAINT comentario_autor_fk
              FOREIGN KEY (id_autor, id_projeto)
              REFERENCES public.participante_projeto (id_participante, id_projeto)
              ON DELETE RESTRICT,

          CONSTRAINT comentario_projeto_fk
              FOREIGN KEY (id_projeto)
              REFERENCES %I.contexto_projeto (id_projeto)
              ON DELETE RESTRICT,

          CONSTRAINT comentario_texto_nao_vazio
              CHECK (length(trim(texto)) > 0)
      )
  $sql$, p_nome_schema, p_nome_schema, p_nome_schema);

  EXECUTE format($sql$
      CREATE TABLE IF NOT EXISTS %I.tarefa_label (
          id_tarefa   INTEGER NOT NULL,
          id_label INTEGER NOT NULL,
          associada_em TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

          PRIMARY KEY (id_tarefa, id_label),

          CONSTRAINT tarefa_label_tarefa_fk
              FOREIGN KEY (id_tarefa)
              REFERENCES %I.tarefa (id_tarefa)
              ON DELETE CASCADE,

          CONSTRAINT tarefa_label_label_fk
              FOREIGN KEY (id_label)
              REFERENCES %I.label (id_label)
              ON DELETE CASCADE
      )
  $sql$, p_nome_schema, p_nome_schema, p_nome_schema);

  EXECUTE format($sql$
      CREATE TABLE IF NOT EXISTS %I.dependencia_tarefa (
          id_tarefa_bloqueadora INTEGER NOT NULL,
          id_tarefa_bloqueada   INTEGER NOT NULL,
          criada_em             TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

          PRIMARY KEY (
              id_tarefa_bloqueadora,
              id_tarefa_bloqueada
          ),

          CONSTRAINT dependencia_bloqueadora_fk
              FOREIGN KEY (id_tarefa_bloqueadora)
              REFERENCES %I.tarefa (id_tarefa)
              ON DELETE CASCADE,

          CONSTRAINT dependencia_bloqueada_fk
              FOREIGN KEY (id_tarefa_bloqueada)
              REFERENCES %I.tarefa (id_tarefa)
              ON DELETE CASCADE,

          CONSTRAINT dependencia_nao_circular_direta
              CHECK (
                  id_tarefa_bloqueadora <> id_tarefa_bloqueada
              )
      )
  $sql$, p_nome_schema, p_nome_schema, p_nome_schema);

  EXECUTE format($sql$
      CREATE OR REPLACE TRIGGER dependencia_validar_ciclo
      BEFORE INSERT OR UPDATE ON %I.dependencia_tarefa
      FOR EACH ROW EXECUTE FUNCTION public.validar_dependencia_tarefa()
  $sql$, p_nome_schema);

  EXECUTE format($sql$
      CREATE OR REPLACE TRIGGER tarefa_validar_conclusao
      BEFORE INSERT OR UPDATE OF id_status ON %I.tarefa
      FOR EACH ROW EXECUTE FUNCTION public.validar_conclusao_tarefa()
  $sql$, p_nome_schema);

  RAISE NOTICE 'Schema de projeto criado: %', p_nome_schema;
END;
$$;

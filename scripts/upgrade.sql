
\set ON_ERROR_STOP on
BEGIN;
\ir ddl.sql

DO $$
DECLARE
  projeto RECORD;
BEGIN
  FOR projeto IN SELECT id_projeto, nome_schema FROM public.projeto LOOP
    PERFORM public.criar_schema_projeto(projeto.nome_schema, projeto.id_projeto);
    EXECUTE format($sql$
      UPDATE %I.tarefa AS t
      SET id_status = t.id_status
      FROM %I.status AS s
      WHERE s.id_status = t.id_status
        AND ((s.etapa = 'done' AND t.concluida_em IS NULL)
          OR (s.etapa <> 'done' AND t.concluida_em IS NOT NULL))
    $sql$, projeto.nome_schema, projeto.nome_schema);
  END LOOP;
END;
$$;
COMMIT;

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

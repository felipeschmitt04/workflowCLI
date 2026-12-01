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

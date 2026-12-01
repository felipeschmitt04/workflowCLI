SELECT s.nome AS status, p.nome AS prioridade, COUNT(*) AS tarefas
FROM {tarefa} AS t
JOIN {status} AS s ON s.id_status = t.id_status
JOIN {prioridade} AS p ON p.id_prioridade = t.id_prioridade
WHERE t.id_projeto = %s
GROUP BY s.id_status, s.nome, p.id_prioridade, p.nome, p.nivel
ORDER BY tarefas DESC, s.nome ASC, p.nivel DESC, p.nome ASC;

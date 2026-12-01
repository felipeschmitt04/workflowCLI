# Apresentação do workflowCLI

O [PDF da apresentação](apresentacao.pdf) preserva a versão usada na disciplina.
Os [fontes Beamer](main.tex) permitem recompilar os slides; o PDF recompilado
pode diferir das correções visuais feitas na versão apresentada.

Os slides foram preparados em Beamer, no formato 16:9. A identidade do tema
`Workflow` aparece na paleta, mas a composição segue uma grade acadêmica
minimalista: alinhamento à esquerda, poucos elementos por página e tipografia
monoespaçada restrita ao logotipo e ao SQL. O arquivo principal referencia
diretamente os diagramas, as capturas e os arquivos SQL do projeto, evitando
cópias que possam ficar desatualizadas.

## Compilação

Na pasta `docs/slides`:

```sh
latexmk -xelatex main.tex
```

O resultado de compilação é `main.pdf`, ignorado pelo Git. Depois de revisar
uma nova versão, copie-o para `apresentacao.pdf` para atualizar o PDF publicado.

Para remover somente os arquivos auxiliares gerados pela compilação:

```sh
latexmk -c main.tex
```

## Ritmo sugerido

- Slides 1–4: abertura, problema, requisitos e arquitetura — 3 minutos.
- Slides 5–8: modelos e integridade — 4 minutos.
- Slides 9–10: aplicação e ciclo do banco — 2 minutos.
- Slides 11–13: consultas e gráficos — 4 minutos.
- Slide 14: embeddings — 2 minutos.
- Slides 15–16: demonstração e conclusão — 2 minutos.

Tempo total estimado: 17 minutos, sem contar perguntas.

## Antes de apresentar

1. Compile novamente para incorporar qualquer atualização dos SQLs ou imagens.
2. Abra o PDF em tela cheia e confira a legibilidade no projetor.
3. Prepare o banco e execute a carga demonstrativa com antecedência.
4. Deixe abertas a aplicação, a apresentação e uma cópia de contingência do
   PDF.

# Relatório acadêmico

O [relatório em PDF](relatorio.pdf) apresenta objetivo, requisitos, modelagem conceitual e lógica, DDL, consultas e implementação da aplicação. Foi produzido para Banco de Dados I (DEC7129), no curso de Engenharia de Computação da UFSC.

## Fontes e compilação

O arquivo principal é [latex/main.tex](latex/main.tex); as seções ficam em [latex/secoes/](latex/secoes/) e os estilos compartilhados em [estilo/](estilo/). Os diagramas e as capturas são referenciados diretamente da documentação do projeto.

Com uma distribuição TeX que inclua `latexmk`, pdfLaTeX e os pacotes usados pelo template:

```sh
cd docs/relatorio/latex
latexmk -pdf main.tex
cp main.pdf ../relatorio.pdf
```

Para remover os arquivos auxiliares de compilação:

```sh
latexmk -c main.tex
```

O PDF publicado fica separado dos arquivos de compilação. A documentação navegável está no [índice](../README.md); as instruções atuais de instalação estão no [README principal](../../README.md).

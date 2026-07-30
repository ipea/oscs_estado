# Apêndice. Os scripts do repositório

**O que roda e o que é carregado.** Dos seis arquivos, só três se executam
diretamente: `exemplo_execucao.R`, `executar_testes.R` e `provas_rodada1.R`.
Os outros três definem funções e dados, e são carregados por `source()` a partir
deles. Rodar `fixtures.R` ou `testes_regressao.R` por conta própria não produz nada.

| Arquivo | Bloco | O que faz | Quando rodar |
|---|---|---|---|
| `pipeline_blocos.R` | A a H, Testes 1 e 3 | Define as 35 funções do pipeline, do parquet da RAIS ao rótulo. Não executa nada por conta própria. | Carregado com `source()` no início de qualquer sessão. |
| `fixtures.R` | todos | Gera dados sintéticos de estrutura conhecida e escreve os dicionários de exemplo em disco. | Nunca sozinho. É carregado pelos testes e pelo exemplo. |
| `exemplo_execucao.R` | A a H | Roda a classificação de ponta a ponta sobre dados sintéticos e imprime os oito relatórios, do universo à proveniência. | Na primeira vez, para conferir o ambiente, e depois de qualquer alteração no pipeline. |
| `testes_regressao.R` | todos | Reúne 40 testes e 136 asserções em cinco grupos: armadilhas já catalogadas, achados da auditoria, invariantes, critérios de aceitação e os Blocos C a G. | Nunca sozinho. É chamado por `executar_testes.R`. |
| `executar_testes.R` | — | Executa a suíte, devolve a contagem e encerra com código de erro se algo falhar. | Antes de cada commit, e depois de toda alteração no pipeline. |
| `provas_rodada1.R` | — | Reproduz, em execução, os nove defeitos do código anterior à auditoria, um a um. | Uma vez, para ver por que cada trava existe. Não depende dos demais arquivos. |

**O ponto de entrada.** `executar_classificacao()` encadeia os Blocos B a H na
ordem, com auditoria e proveniência. Todo caminho de arquivo é argumento, e
nenhuma função lê variável global. Devolve o universo, o diagnóstico de
granularidade, a cobertura do dicionário, a composição, a classificação, a
recomputação independente, o log de auditoria e a proveniência.

**Os quatro dicionários que precedem a execução.** Nenhum vem pronto no
repositório, de propósito: um código chutado produziria classificação errada em
silêncio. São o mapa de natureza jurídica para esfera, o dicionário de CBO do
Bloco E, o dicionário de CNAE do passo 3 e os padrões de razão social do passo 4.
Todos são validados na leitura, com domínio fechado, chave única, largura da
chave, revisor e data obrigatórios.

## Ordem sugerida na primeira vez

```bash
Rscript provas_rodada1.R      # por que as travas existem
Rscript executar_testes.R     # o ambiente está correto?
Rscript exemplo_execucao.R    # o pipeline inteiro, em dados sintéticos
```

Depois, prepare os quatro dicionários e troque os caminhos em
`exemplo_execucao.R` pelos arquivos reais.

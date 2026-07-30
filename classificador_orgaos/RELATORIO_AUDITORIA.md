# Auditoria do código R — Tutorial. Classificação Temática de Órgãos Públicos

**Escopo.** Os 6 blocos de código R embutidos no `.docx` (128 linhas): Etapa 0
(l. 86–107), Etapa 3 (l. 126–144), Etapa 4 (l. 148–179), Etapa 5 (l. 214–226),
Teste 1 (l. 239–261), Teste 3 (l. 287–305). Texto não tocado.

**Fora de escopo por indisponibilidade.** `pipeline_etapa0_m1.R` (754 l.),
`etapas_0_a_5_corrigido.R` (261 l.) e `simulacao_cnpj_unico.py` não estão nesta
máquina. Não foram auditados e nada aqui afirma coisa alguma sobre eles.

**Método.** R 4.6.0, `data.table`, `arrow`, `testthat`. Cada defeito foi
*reproduzido em execução* antes de ser relatado (`provas_rodada1.R`), e cada
correção fixada por teste de regressão (`testes_regressao.R`).

---

## Os 5 critérios

| # | Critério | O que mede |
|---|---|---|
| **C1** | Correção numérica e estatística | O código calcula o que declara; os invariantes valem; nenhum número errado sai sem mensagem |
| **C2** | Robustez e falha explícita | Disciplina de tipos, tratamento de `NA`, recusa de entrada inesperada; falhar alto em vez de degradar em silêncio |
| **C3** | Integridade referencial e semântica de `data.table` | Junções declaram perda, chaves são únicas, sem efeito colateral por referência, sem mascaramento de nomes |
| **C4** | Reprodutibilidade e determinismo | Independência da ordem das linhas, idempotência, ausência de estado global, proveniência registrada |
| **C5** | Testabilidade e estrutura | Funções puras com interface explícita, artefatos retornados e não impressos, cobertura de regressão |

---

## Iteração

| Rodada | C1 | C2 | C3 | C4 | C5 |
|---|---|---|---|---|---|
| **1** — código do tutorial | 4 | 3 | 4 | 4 | 3 |
| **2** — `pipeline_auditado.R` v1 | 8 | 8 | 9 | 8 | 9 |
| **3** — versão final | **9,5** | **9,5** | **9,5** | **9** | **9,5** |

Critério de parada atingido: ≥ 9 em todos. **29 testes, 94 asserções, 0 falhas.**

---

## Achados da rodada 1 (todos reproduzidos em execução)

### Regressões de armadilhas que o projeto dava por resolvidas

**R1. A armadilha do CBO inteiro continua viva, do lado da RAIS.** `[C1, C2]`
A Etapa 0 verifica `is.character(rais$cnpj_estab)` — e só. A Etapa 3 faz
`substr(cbo, 1L, 4L)` sobre uma coluna nunca tipada. Com `cbo` inteiro,
`010105` → `10105` → família **`1010`** em vez de `0101`. O comentário da
Etapa 3 alerta para o lado do *dicionário*; o lado da RAIS ficou aberto.
Prova: `[P2]`.

**R2. `merge` interno no Teste 1, descartando em silêncio.** `[C1, C3]`
`merge(cls[esfera == "federal"], gabarito_federal, by = "cnpj_estab")` sem
`all=`. Órgãos federais sem gabarito somem sem aviso, e são justamente os
difíceis: a acurácia sai **otimista**. `stopifnot(nrow(aval) > 0L)` não
detecta — com 15% de perda, ele passa. Prova: `[P5]`.

### Defeitos novos

**N1. Filtro vazio passa em todos os `stopifnot` por vacuidade.** `[C2]`
Se `nj_publicas` não casar (tipo trocado, código diferente), `collect()` devolve
0 linha e **tudo passa**: `all(logical(0))` é `TRUE`, `is.character` de um vetor
vazio é `TRUE`. O pipeline segue até o fim produzindo tabelas vazias. Prova: `[P1]`.

**N2. `order(-N)` não é ordem total: o critério de parada da Etapa 3 depende da
ordem das linhas de entrada.** `[C4]`
Empates em `N` são resolvidos pela ordem de aparição, que vem da RAIS. Logo
`acum`, `acum_ant` e `faltantes` mudam com a permutação das linhas — violando
o invariante declarado de independência de ordem. Correção: `order(-N, cbo_familia)`.
Prova: `[P3]`.

**N3. `by = .(esfera, cnpj_raiz)` conta a mesma raiz duas vezes.** `[C1]`
A esfera é atributo do *estabelecimento*. Uma raiz com estabelecimentos dentro
e fora do universo é partida em duas linhas: `n_raizes` soma mais que o total
de raízes, `mediana_estab` cai e `prop_raiz_unica` sobe — e essa é a métrica
que a Etapa 0 existe para produzir. Prova: `[P4]` (2 raízes reais, 3 reportadas).

**N4. `empate` por igualdade exata de ponto flutuante.** `[C1]`
`sum(p == max(p)) > 1L` é exato enquanto `p = N/n_marc` com `N` inteiro. Mas o
próprio Teste 3 prevê trocar a unidade de contagem para **horas contratadas**.
Aí `0.1+0.2 != 0.3` e o empate real deixa de ser detectado — o rótulo duro sai
de um desempate arbitrário. Prova: `[P6]`.

**N5. A coluna `metodo` não é uma partição.** `[C1, C5]`
`x[empate == TRUE, ...]` roda por último e sobrescreve `"sem_massa"`. Um órgão
com 3 marcadores e um empate é reportado como `"empate"`. Como o Teste 2 exige
acurácia *por método da cascata*, a conflação inviabiliza a leitura. Prova: `[P7]`.

**N6. A matriz de confusão é calculada e jogada fora.** `[C1, C5]`
`dcast(mat, verdade ~ pred, ...)` não é atribuído. É o artefato que a Seção 6
declara indispensável — sem ele toda medida de rede sai atenuada — e ele se
perde no console. Idem `rais[, .N, by = tipo]` da Etapa 4 ("registrar antes de
filtrar": nada é registrado) e a tabela final da Etapa 0.

**N7. A acurácia global nunca é calculada.** `[C1]`
A Seção 5 a exige explicitamente. Não existe no código.

**N8. `niveis` é global indefinida; uma classe esquecida sai das métricas em
silêncio.** `[C2]` O macro-F1 passa a ser média sobre um universo incompleto,
sem aviso. Prova: `[P8]`.

**N9. Invariantes declarados, nunca verificados.** `[C1]`
`sum(p) == 1`, `HHI ∈ [1/k, 1]`, `entropia ∈ [0, 1]`: zero asserções. E
`-sum(p*log(p))` devolve `NaN` silencioso se algum `p == 0` — possível assim
que a contagem deixa de ser inteira. Prova: `[P9]`.

**N10. Variáveis livres e mascaramento.** `[C3, C4]`
`nj_publicas`, `universo`, `gabarito_federal`, `niveis` nunca são definidas.
`library(dplyr)` depois de `data.table` mascara `first`, `last`, `between`. O
objeto `base` sombreia o nome do pacote base.

**N11. Quociente locacional contaminado pelo próprio órgão.** `[C1]`
`p_bar` inclui o órgão no denominador. Um ministério que domina sua esfera puxa
a média para si e tem o `lq` atenuado rumo a 1 — o valor que significa "sem
especialização". Adicionado `lq_loo` (deixa-um-de-fora).

---

## Defeitos encontrados na própria versão corrigida (rodadas 2 e 3)

Registrados por honestidade de método — foram achados e corrigidos aqui:

- `as.integer` na restauração de zeros **estoura em 14 dígitos** (> 2³¹) e
  devolve `NA` justamente na coluna que se queria consertar. Corrigido para
  `as.numeric` + `formatC`.
- O sinal `"reduz"` no log de auditoria era estrito, e derrubava o pipeline
  quando um filtro legitimamente não removia nada. Passou a ser não crescente.

---

## O que a versão final acrescenta

| Camada | Implementação |
|---|---|
| Auditoria | `registrar()` / `validar_log()`: cada passo declara unidade e sinal esperado; o validador interrompe quem violar o que declarou |
| Esquema | `exigir_colunas`, `exigir_chave_texto`, `exigir_chave_unica`, `exigir_nao_vazio` — mensagens que listam o que encontraram |
| Invariantes | `verificar_invariantes_composicao()`: soma 1, HHI, entropia, `p_dominante`, `lq`, unicidade — condição de parada |
| Recomputação | `reconferir_composicao()` e `reconferir_avaliacao()` refazem cada número publicável em R base (`table`, traço da matriz), motor diferente |
| Proveniência | MD5 dos insumos, versão de **todo** pacote carregado, semente, threads, locale |

---

## Cobertura de testes

**Grupo A (9)** — regressão das armadilhas catalogadas: CBO inteiro, dicionário
sem `colClasses`, join invertido (dicionário vazio *tem* de reprovar), robustez
por chave, `merge` interno, `esfera` na agregação, duas classes, chave duplicada,
`setorder` mutando o chamador.

**Grupo B (9)** — os achados novos acima.

**Grupo C (7)** — invariantes, auditoria de junções, idempotência, recuperação
da estrutura conhecida do fixture, **leitura real via `arrow`/parquet**,
proveniência, validação de entrada.

**Grupo D (4)** — critérios de aceitação: recomputação independente, estouro de
14 dígitos, `lq_loo`, proveniência.

> A leitura via `arrow` estava listada como *não verificada* no resumo
> metodológico. O pacote existe neste ambiente, então o teste `C5` grava um
> dataset parquet de verdade e exercita `open_dataset` → `filter` → `collect`,
> incluindo o caso do filtro que não casa nada. Essa lacuna está fechada.

---

## O que continua não verificado

- **Layouts reais.** Nomes de coluna de RAIS, CNES, Censo Escolar e Censo SUAS
  seguem presumidos. Os fixtures são sintéticos. A rotina de esquema falha com
  mensagem explícita quando divergirem — que é o comportamento certo para a
  primeira rodada nos arquivos verdadeiros, mas não substitui a conferência.
- **Etapas 1, 2 e os passos 3 a 5 da cascata** (CNAE, razão social, modelo de
  linguagem) não têm código no documento; nada foi auditado sobre eles.
- **O bloco do M1/raking** não está no `.docx`. Os invariantes de raking
  (margens compatíveis, massa distribuída) não puderam ser checados aqui.

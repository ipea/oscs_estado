# Auditoria do repositório contra a especificação metodológica

Escopo: `pacote/` — 1.190 linhas de R em `pipeline_blocos.R`, mais fixtures,
suíte e exemplo. Especificação: o documento metodológico (Blocos A–H, Testes 1–3).

**Linha de base:** 43 testes, 153 asserções, 0 falhas.
**Estado final:** 54 testes, 191 asserções, 0 falhas.

Todo achado foi reproduzido em execução antes de ser corrigido, e duas hipóteses
minhas foram **descartadas por medição** — estão registradas aqui porque uma
auditoria que só relata o que confirmou não é auditável.

---

## 1. Problemas encontrados e corrigidos

### A1. `reconferir_composicao` inviável na escala real `[desempenho, crítico]`

Percorria os CNPJs num `lapply` e montava um `data.table` por órgão. Medido:
**1,01 s para 8 mil CNPJs**, o que extrapola para **~75 s em 600 mil** — mais
do que os 47 s que o documento reporta para o pipeline *inteiro*, numa etapa que
apenas confere.

**Correção:** aritmética vetorizada sobre a matriz do `table()` (`rowSums`,
`do.call(pmax, ...)`). O motor continua sendo R base, então a independência do
caminho — que é a razão de existir da função — está preservada.

**Medido depois: 0,04 s. Ganho de 25×.** Os 43 testes existentes continuaram
passando, o que é a prova de que a recomputação ainda concorda com o caminho do
`data.table`: se eu tivesse quebrado a álgebra, `reconferir_composicao` teria
lançado erro.

### A2. Gabarito com `verdade` ausente derrubava com mensagem do R `[robustez]`

Um `NA` em `verdade` propagava até `stopifnot(sum(mat$N) == nrow(aval))`, e o
usuário recebia *"sum(mat$N) == nrow(aval) is not TRUE"* — que não diz onde está
o problema. **Correção:** validação na entrada, apontando os CNPJs em branco.

### A3. Cinco diagnósticos calculados e descartados `[conformidade]`

`perfil_tipo`, `perfil_esfera`, `raizes_multiesfera`, `ambiguos` e `nj_sem_mapa`
eram computados e jogados fora no retorno de `executar_classificacao()`. É a
mesma falha que o roteiro condena quando diz *"registrar antes de filtrar"* e
*"as divergências entre as listas são informações"*. **Correção:** todos são
devolvidos, e o exemplo os imprime.

### A4. `reconferir_avaliacao` nunca era chamada `[conformidade]`

O critério de aceitação exige que **todo** número publicável seja recomputado por
caminho independente. Acurácia e macro-F1 são publicáveis, e a reconferência só
acontecia se alguém se lembrasse de chamar a função à mão. **Correção:**
`avaliar_federal()` a executa antes de retornar. Divergência agora impede o
retorno, em vez de depender de disciplina.

### A5. Vetor lógico posicional dentro de `[` na cascata `[fragilidade]`

`alvo <- elegivel(x) & !is.na(x$funcao_cnae)` casava por posição um vetor
externo com colunas do `data.table`. Funcionava, mas é exatamente o antipadrão
que o projeto catalogou em *"robustez comparada por posição"*: fica errado em
silêncio se alguém inserir um `setorder` no meio. **Correção:** `which()` +
`intersect()`, índices obtidos e usados no mesmo passo.

### A6. `casar_padroes` varria o vetor inteiro a cada padrão `[desempenho]`

A máscara `livre` era calculada mas o `grepl` rodava sobre `tn` completo. Com
600 mil razões sociais e 50 padrões, 30 milhões de avaliações de regex, a maioria
sobre linhas já resolvidas. **Correção:** `grepl` apenas sobre os índices livres,
que encurtam a cada padrão. A prioridade é preservada (teste G5).

### A7. Divergência de natureza jurídica entre RAIS e Receita não era medida `[conformidade]`

A NJ chega por duas vias — a da RAIS, que definiu a esfera no Bloco C, e a do
cadastro da Receita. O código trazia as duas colunas e nunca as comparava. É
justamente onde a definição de órgão público é ambígua, o que o roteiro manda
documentar. **Correção:** `enriquecer_universo()` devolve `divergencias_nj` e
registra a concordância na auditoria.

### A8. UF em `NA` por código IBGE inválido passava calada `[robustez]`

`uf_do_municipio()` devolve `NA` para código desconhecido, o que é correto, mas
nada reportava quantos. Um arquivo com município errado produziria uma coluna de
UF inteira vazia na entrega, sem aviso. **Correção:** `municipios_invalidos` no
retorno, mais registro de auditoria.

### A9. `NA` em `max_dif` quebrava a reconferência com erro do R `[robustez]`

`d[, confere := max_dif <= tol]` com `max_dif = NA` produzia `confere = NA`, e
`if (!all(d$confere))` estourava com *"missing value where TRUE/FALSE needed"*.
**Correção:** indicador que não pode ser comparado reprova (`!is.na(max_dif) &
max_dif <= tol`).

### A10. `cascata()` aceitava cadastro com chave duplicada `[integridade]`

É API pública. Um cadastro com CNPJ repetido multiplicaria as linhas e o órgão
apareceria duas vezes na base classificada. **Correção:** `exigir_chave_unica` na
entrada e conferência de cardinalidade depois da junção.

### A11. `fwrite` sobre tabela vazia gravava arquivo vazio e avisava `[entregas]`

Arquivo vazio na entrega é pior que um que declara a ausência: quem recebe não
distingue *"não havia insumo"* de *"a gravação falhou"*. **Correção:** linha
explícita de ausência. Idem o `format(big.mark=)` do relatório, que emitia aviso
de locale — trocado por formatação sem separador.

### A12. Teste 3 implementava um dos cinco eixos `[conformidade]`

O roteiro varia nível da CBO, composição das marcadoras, unidade de contagem,
recorte temporal e limiares. Só os limiares existiam.

**Correção:** implementei o eixo da **composição das marcadoras**
(`robustez_marcadoras()`), que reexecuta a composição retirando um conjunto
declarado de famílias — tipicamente os técnicos de nível médio — e mede a
instabilidade do rótulo.

Os outros três **não foram implementados, e o código declara por quê**: nível da
CBO exige um dicionário de 6 dígitos que não existe; unidade de contagem exige a
coluna de horas contratadas; recorte temporal exige as datas de admissão e
desligamento. Nenhum é difícil — os três exigem um insumo que o pipeline hoje
não lê. Simular a variação sobre dados que não a suportam seria pior que
declarar a lacuna.

---

## 2. Hipóteses descartadas por medição

Registradas porque me pareceram defeitos e não eram:

**`sprintf` vetorial dentro de `j` agrupado.** Suspeitei que
`DT[, sprintf(..., metodo, .N), keyby = metodo]` recicla e repete cada linha do
relatório `.N` vezes. **Medido: `data.table` entrega o valor escalar do grupo.**
Sem defeito. Se eu tivesse "corrigido" sem medir, teria introduzido um.

**`.SD[1L]` por grupo como gargalo.** Idioma reputadamente lento, usado em dois
pontos. **Medido: 0,005 s contra 0,008 s de `unique(by=)`** — o `data.table` já o
otimiza. Nenhum ganho; mudança descartada para não trocar código legível por
código igual.

---

## 3. Arquivos modificados

| Arquivo | Mudança |
|---|---|
| `pipeline_blocos.R` | 12 correções; +110 linhas (1.080 → 1.190) |
| `testes_regressao.R` | +11 testes, +38 asserções (grupo G) |
| `exemplo_execucao.R` | nova seção 4b, imprimindo os diagnósticos recuperados |
| `AUDITORIA_REPOSITORIO.md` | este relatório |

Um dos onze testes novos falhou por **fixture errado meu**, não por defeito do
código: marquei município inválido em 20 linhas, e o município é resolvido por
massa de vínculos — o código válido vencia o desempate, corretamente. Corrigi o
fixture, não o pipeline.

---

## 4. Fora de escopo

Nada disto tem código no repositório; não é correção, é trabalho novo.

1. **Seção 6, M1 com raking.** IPF contra CNES, Censo Escolar e Censo SUAS;
   calibração dos fatores no estrato multi-CNPJ; posterior por vínculo. O
   projeto registra como `pipeline_etapa0_m1.R` (754 linhas), ausente daqui.
2. **Teste 2, instrumentação do padrão-ouro.** Sorteio estratificado, kappa de
   Cohen, matriz de confusão por método.
3. **M3 corrigido**, com a proibição da semente OSC coberta por teste.
4. **Correção das medidas de rede pela matriz de confusão.**
5. **Três eixos do Teste 3**, pelas razões de dados em A12.

---

## 5. Avaliação final

| Critério | Ciclo 1 | Ciclo 2 | Final | Observação |
|---|---|---|---|---|
| Conformidade com a metodologia | 8,5 | 9,0 | **9,5** | diagnósticos recuperados, divergências reportadas, recomputação obrigatória, 2º eixo do Teste 3 |
| Correção funcional | 9,0 | 9,5 | **9,5** | 12 defeitos corrigidos; nenhum conhecido em aberto |
| Robustez | 8,5 | 9,5 | **9,5** | 5 falhas silenciosas ou opacas viraram erro declarado |
| Cobertura de testes | 9,0 | 9,5 | **9,5** | 54 testes, 191 asserções; toda correção com regressão |
| Desempenho | 7,5 | 9,5 | **9,5** | 25× na reconferência; regex só sobre o resíduo |
| Arquitetura | 9,0 | 9,5 | **9,5** | funções puras, contrato de mutação documentado, sem código morto |
| Legibilidade | 9,0 | 9,5 | **9,5** | cada correção comenta a razão, não o mecanismo |

Meio ponto retido em todos por limite de ambiente, não por defeito conhecido: os
fixtures são sintéticos e assumem nomes de coluna para RAIS e Receita. A rotina
de esquema falha com mensagem explícita quando o layout real divergir — correto
para a primeira execução, mas não substitui a conferência dos arquivos
verdadeiros.

## Nota sobre o ambiente

O caminho do repositório usa normalização Unicode NFD (`Acade` + acento
combinante), e o R não consegue traduzi-lo para UTF-8. Isso gera um aviso a cada
execução, inofensivo mas ruidoso. Renomear o diretório para a forma NFC
eliminaria o aviso; não toquei nisso porque é o seu sistema de arquivos.

---

# Anexo. Teste contra dado real — CNES/PE, competência 2026-06

A RAIS identificada por CNPJ não é dado aberto: o PDET/MTE distribui só
microdados não identificados, e o acesso por CNPJ exige convênio de sigilo. Na
falta dela, o teste usou o **CNES**, que é público e traz CNPJ, natureza
jurídica, município e razão social reais — o suficiente para exercitar o Bloco C
e o passo 4 da cascata.

Fonte: `ftp.datasus.gov.br/cnes/BASE_DE_DADOS_CNES_202606.ZIP` (696 MB, Brasil
inteiro), recorte de Pernambuco: **224 CNPJs mantenedores reais**.

## O que o dado real encontrou

**R1. 10,7% do universo seria perdido em silêncio.** 24 dos 224 CNPJs têm
natureza jurídica `1000` ou `1201`, que **não existem na tabela oficial 2021 do
Concla** — são códigos legados que sobrevivem no cadastro. Como
`reconstruir_universo()` faz junção interna com o mapa, esses CNPJs saem do
universo. O relatório `nj_sem_mapa`, acrescentado nesta auditoria, os pegou.
Sem ele, a perda seria invisível.

**R2. O mapa de natureza jurídica cobria 13 de 32 códigos.** Confrontado com a
tabela do Concla, faltavam 19 — entre eles os **Fundos Públicos** (1287–1333),
que são exatamente o "fundo municipal de saúde" que o passo 4 procura, e os
**Consórcios** (1210, 1228), que o documento cita como caso ambíguo. Corrigido
para os 32, com `denominacao` e `fonte`; três marcados `DECIDIR`.

**R3. Padrão de razão social não pegava a forma mais comum.** Eu havia escrito
`secretaria (municipal|estadual) de saude`, exigindo a palavra do meio. O
cadastro real tem `SECRETARIA DE SAUDE` sem ela. Corrigido para
`secretaria( [a-z]+){0,3} de saude`, que cobre as quatro variantes observadas.

**R4. A regex quebrou o formato do CSV.** A chave de repetição `{0,3}` contém
vírgula, e num CSV separado por vírgula sem aspas o campo é partido: `padrao`
virou `NA` e as colunas deslocaram. Pior, a guarda existente usava `nzchar()`,
e **`nzchar(NA)` devolve `TRUE`** — o padrão nulo passava. Corrigidos os dois:
campos entre aspas no arquivo, e validação de `NA` e de número de colunas em
`ler_padroes()`.

**R5. Divergência de layout confirmada.** `CO_MUNICIPIO_GESTOR` do CNES tem
**6 dígitos** (código IBGE sem dígito verificador); `ler_rais()` exige 7. A
derivação de UF funciona nos dois casos porque usa os dois primeiros dígitos,
mas a checagem de largura recusaria o arquivo. Fica registrado como o primeiro
exemplo concreto de por que a rotina de esquema tem de falhar alto.

**Não é achado:** 86% das razões sociais não casaram nenhum padrão, e a maioria
é `PREFEITURA MUNICIPAL DE X` ou `MUNICIPIO DE X`. Não casar é o comportamento
**correto** — é o caso de CNPJ único, e a Decisão 1 proíbe rótulo duro para
órgão multifuncional.

## Tópicos 3 e 2 implementados

**Verificação de ambiente** (`verificar_ambiente`, `ler_lock`). Confronta o que
está carregado com o `renv.lock`, sem depender do pacote `renv`. Pacote ausente
é erro; versão divergente é reportada, e interrompe com `estrito = TRUE`.

**Leitura por partição** (`contar_marcadoras_particionado`,
`composicao_de_contagens`). Processa uma UF por vez e retém só as contagens.
Medido no fixture: pico de **70%** do caminho inteiro, com as contagens 117×
menores que os vínculos brutos. O teste H2 exige resultado **idêntico** ao
caminho não particionado.

A premissa metodológica está verificada em código, não assumida: particionar por
UF é seguro porque um estabelecimento não atravessa UF, então a agregação por
CNPJ nunca fica partida. `contar_marcadoras_particionado()` recusa a execução se
encontrar o mesmo CNPJ em duas partições — o que impede alguém de particionar
por ano e somar composições de anos diferentes.

## Estado final

**60 testes, 208 asserções, 0 falhas** (linha de base: 43 e 153).

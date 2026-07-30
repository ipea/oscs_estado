## Fixtures sinteticos de estrutura CONHECIDA: o teste verifica se o estimador
## recupera a estrutura que gerou os dados, nao apenas se o codigo roda.
suppressPackageStartupMessages(library(data.table))

FAMILIAS <- data.table(
  cbo_familia = c("0101", "2251", "2235", "2312", "2394", "2516",
                  "5211", "4110", "7823", "5143", "3222", "5151"),
  descricao   = c("oficiais generais", "medicos", "enfermeiros",
                  "professores de nivel superior", "professores fundamental",
                  "assistentes sociais", "vigilantes", "auxiliares administrativos",
                  "motoristas", "guardas municipais", "tecnicos de enfermagem",
                  "agentes comunitarios"),
  funcao_mog  = c(NA, "saude", "saude", "educacao", "educacao", "assistencia_social",
                  NA, NA, NA, "seguranca_publica", "saude", "saude"),
  tipo        = c("indefinida", "marcadora", "marcadora", "marcadora", "marcadora",
                  "marcadora", "transversal", "transversal", "transversal",
                  "marcadora", "marcadora", "marcadora"),
  revisor     = "fleite",
  data        = "2026-07-28")

escrever_dicionario <- function(dir, dados = FAMILIAS, familia_como_numero = FALSE) {
  f <- file.path(dir, "cbo_funcao.csv")
  d <- copy(dados)
  if (familia_como_numero) d[, cbo_familia := as.integer(cbo_familia)]
  fwrite(d, f, sep = ";")
  f
}

## Municipio de CNPJ unico e municipios multi-CNPJ, com composicao conhecida.
gerar_rais <- function(n_orgaos = 40L, semente = 42L, cbo_como_inteiro = FALSE,
                       pequenos = 0L) {
  set.seed(semente)
  perfis <- list(
    saude              = c("2251", "2235", "3222", "5151"),
    educacao           = c("2312", "2394"),
    assistencia_social = c("2516"),
    seguranca_publica  = c("5143"))
  transv <- c("5211", "4110", "7823")
  linhas <- rbindlist(lapply(seq_len(n_orgaos), function(i) {
    area <- names(perfis)[1L + (i - 1L) %% length(perfis)]
    raiz <- sprintf("%08d", 10000000L + (i - 1L) %/% 3L)
    cnpj <- paste0(raiz, sprintf("%06d", i))
    ## os 'pequenos' ficam abaixo do limiar de 30 marcadores e caem nos passos 3 a 5
    n_m <- if (i > n_orgaos - pequenos) sample(3:9, 1L) else sample(40:120, 1L)
    n_t <- sample(20:80, 1L)
    ## "0101" entra de proposito: e' a familia com zero a esquerda que a
    ## armadilha catalogada transformava em "1010".
    n_i <- sample(0:3, 1L)
    data.table(
      cnpj_estab = cnpj,
      cbo = c(sample(perfis[[area]], n_m, TRUE), sample(transv, n_t, TRUE),
              rep("0101", n_i)),
      natureza_juridica = "1244",
      municipio = sprintf("%07d", 3500000L + i),
      verdade_area = area)
  }))
  ## CBO de 6 digitos a partir da familia de 4.
  linhas[, cbo := paste0(cbo, sprintf("%02d", sample(0:99, .N, TRUE)))]
  if (cbo_como_inteiro) linhas[, cbo := as.integer(cbo)]
  linhas[]
}

gerar_universo <- function(rais, esfera = "federal", faltantes = 0L) {
  u <- unique(rais[, .(cnpj_estab)])[, esfera := esfera]
  if (faltantes > 0L) u <- u[seq_len(max(1L, .N - faltantes))]
  u[]
}

gerar_gabarito <- function(rais, faltantes = 0L) {
  g <- unique(rais[, .(cnpj_estab, verdade = verdade_area)])
  if (faltantes > 0L) g <- g[seq_len(max(1L, .N - faltantes))]
  g[]
}

escrever_parquet <- function(dir, rais) {
  d <- copy(rais)[, verdade_area := NULL]
  arrow::write_dataset(d, dir, format = "parquet")
  dir
}

## --- fixtures dos Blocos C, D e dos passos 3 a 5 -----------------------------
## Codigos de CNAE e de natureza juridica aqui sao ILUSTRATIVOS, para o teste.
## Os reais devem ser conferidos no Concla, como o roteiro manda.

escrever_mapa_nj <- function(dir, esfera_ruim = FALSE) {
  m <- data.table(natureza_juridica = c("1244", "1031", "1015", "1023"),
                  esfera = c("municipal", "municipal", "federal", "estadual"))
  if (esfera_ruim) m[1L, esfera := "Municipal"]
  ## nome proprio para o caso ruim: sobrescrever o bom contaminaria os testes seguintes
  f <- file.path(dir, if (esfera_ruim) "mapa_nj_ruim.csv" else "mapa_nj.csv")
  fwrite(m, f); f
}

escrever_atlas <- function(dir, rais, faltantes = 0L) {
  a <- unique(rais[, .(cnpj_estab)])
  if (faltantes > 0L) a <- a[seq_len(max(1L, .N - faltantes))]
  f <- file.path(dir, "atlas.csv"); fwrite(a, f); f
}

RAZOES <- c(saude = "FUNDO MUNICIPAL DE SAÚDE DE CIDADE %d",
            educacao = "ESCOLA MUNICIPAL PROFESSOR %d",
            assistencia_social = "CENTRO DE REFERÊNCIA DE ASSISTÊNCIA SOCIAL %d",
            seguranca_publica = "GUARDA MUNICIPAL DE CIDADE %d")
CNAES <- c(saude = "8610101", educacao = "8513900",
           assistencia_social = "8800600", seguranca_publica = "8425800")

escrever_receita <- function(dir, rais, com_cnae = TRUE) {
  v <- unique(rais[, .(cnpj_estab, verdade_area)])
  v[, i := seq_len(.N)]
  d <- v[, .(cnpj_estab,
             razao_social = sprintf(RAZOES[verdade_area], i),
             nome_fantasia = NA_character_,
             cnae_principal = if (com_cnae) unname(CNAES[verdade_area]) else "8411600",
             cnae_secundarios = NA_character_,
             natureza_juridica = "1244",
             situacao_cadastral = "02")]
  f <- file.path(dir, "receita.csv"); fwrite(d, f); f
}

escrever_dic_cnae <- function(dir) {
  d <- data.table(cnae = unname(CNAES), funcao_mog = names(CNAES),
                  revisor = "fleite", data = "2026-07-28")
  f <- file.path(dir, "dic_cnae.csv"); fwrite(d, f); f
}

escrever_padroes <- function(dir, prioridade_ruim = FALSE, regex_ruim = FALSE) {
  p <- data.table(
    padrao = c("unidade basica de saude", "fundo municipal de saude", "hospital",
               "escola municipal", "creche",
               "centro de referencia de assistencia social", "guarda municipal"),
    funcao_mog = c("saude", "saude", "saude", "educacao", "educacao",
                   "assistencia_social", "seguranca_publica"),
    prioridade = 1:7, revisor = "fleite", data = "2026-07-28")
  if (prioridade_ruim) p[2L, prioridade := 1L]
  if (regex_ruim) p[1L, padrao := "saude ((("]
  ## nome proprio para cada caso ruim: sobrescrever o bom contaminaria o resto
  f <- file.path(dir, if (regex_ruim) "padroes_regex_ruim.csv"
                      else if (prioridade_ruim) "padroes_prio_ruim.csv"
                      else "padroes.csv")
  fwrite(p, f); f
}

## Modelo de linguagem simulado: deterministico, sem rede. Rotula pelo texto.
modelo_falso <- function(rotulo = "saude", confianca = 0.9, inventar = FALSE) {
  function(alvo) {
    data.table(cnpj_estab = alvo$cnpj_estab,
               rotulo = if (inventar) "categoria_nova" else rotulo,
               confianca = confianca,
               resposta_bruta = sprintf('{"rotulo":"%s"}', rotulo))
  }
}

## RAIS sintetica com coluna de particao (uf derivada do municipio).
escrever_parquet_particionado <- function(dir, rais) {
  d <- copy(rais)[, verdade_area := NULL]
  d[, uf := substr(municipio, 1L, 2L)]
  arrow::write_dataset(d, dir, format = "parquet", partitioning = "uf")
  dir
}

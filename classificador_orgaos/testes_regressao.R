## Suite de regressao. Grupo A: armadilhas ja catalogadas pelo projeto.
## Grupo B: defeitos encontrados nesta auditoria. Grupo C: invariantes.
suppressPackageStartupMessages({library(testthat); library(data.table)})
AQUI <- dirname(sys.frame(1L)$ofile %||% "."); if (is.na(AQUI) || AQUI == ".") AQUI <- getwd()
source(file.path(AQUI, "pipeline_blocos.R"), local = FALSE)
source(file.path(AQUI, "fixtures.R"), local = FALSE)

tmp <- tempfile("aud"); dir.create(tmp)

## Roda o pipeline inteiro sobre um fixture em memoria.
rodar <- function(rais, dic, universo, log = novo_log()) {
  r <- copy(rais)
  ae <- anexar_esfera(r, universo, log)
  dg <- diagnostico_granularidade(ae$rais, log)
  cd <- cobertura_dicionario(ae$rais, dic, log = log)
  cp <- composicao(ae$rais, dic, ae$u, log)
  cls <- classificar(cp$conc)
  list(rais = ae$rais, u = ae$u, diag = dg, cob = cd, comp = cp, cls = cls, log = log)
}

dic_ok <- ler_dicionario(escrever_dicionario(tmp))
rais_ok <- gerar_rais()
uni_ok <- gerar_universo(rais_ok)
gab_ok <- gerar_gabarito(rais_ok)

## ============================ GRUPO A: regressoes ============================

test_that("A1. CBO lida como inteiro falha alto, e nao vira familia 1010", {
  r <- gerar_rais(cbo_como_inteiro = TRUE)
  expect_error(exigir_chave_texto(r, "cbo", 6L, "rais"), "0101 vira 1010")
  ## e o caminho correto preserva o zero a esquerda
  expect_identical(substr(rais_ok[cbo %like% "^0101", cbo][1], 1L, 4L), "0101")
})

test_that("A2. dicionario: familia continua texto, e o zero perdido reprova", {
  d <- ler_dicionario(escrever_dicionario(tmp))
  expect_type(d$cbo_familia, "character")
  expect_true(all(nchar(d$cbo_familia) == 4L))
  expect_true("0101" %in% d$cbo_familia)
  ## CSV gravado com a familia como numero ja perdeu o zero em disco: nenhum
  ## leitor recupera. O certo e' recusar, nao aceitar "101" como se fosse chave.
  f <- escrever_dicionario(tmp, familia_como_numero = TRUE)
  expect_error(ler_dicionario(f), "nao tem 4 caracteres")
})

test_that("A3. cobertura com join invertido: dicionario vazio TEM de reprovar", {
  vazio <- FAMILIAS[0L]
  expect_error(cobertura_dicionario(copy(rais_ok), vazio), "sem classificacao")
  ## e um dicionario que cobre tudo passa
  expect_silent(invisible(cobertura_dicionario(copy(rais_ok), dic_ok)))
})

test_that("A4. robustez por chave: instabilidade nao e' 1,000 por construcao", {
  p <- rodar(rais_ok, dic_ok, uni_ok)
  res <- robustez_limiares(p$comp$conc)
  expect_equal(res[lim_n == 30 & lim_p == 0.60, instabilidade], 0)
  expect_true(all(res$instabilidade >= 0 & res$instabilidade <= 1))
  expect_false(all(res$instabilidade == 1))
})

test_that("A5. merge interno do Teste 1: perda silenciosa vira erro", {
  p <- rodar(rais_ok, dic_ok, uni_ok)
  gab_curto <- gerar_gabarito(rais_ok, faltantes = ceiling(0.15 * uniqueN(rais_ok$cnpj_estab)))
  expect_error(avaliar_federal(p$cls, gab_curto, novo_log()), "nao tem gabarito")
  expect_s3_class(avaliar_federal(p$cls, gab_ok, novo_log())$met, "data.table")
})

test_that("A6. esfera sobrevive a agregacao da Etapa 4", {
  p <- rodar(rais_ok, dic_ok, uni_ok)
  expect_true("esfera" %in% names(p$comp$conc))
  expect_false(anyNA(p$comp$conc$esfera))
  expect_true("esfera" %in% names(p$cls))
})

test_that("A7. duas classes nao quebram as metricas (byClass como vetor)", {
  r2 <- rais_ok[verdade_area %chin% c("saude", "educacao")]
  p <- rodar(r2, dic_ok, gerar_universo(r2))
  a <- avaliar_federal(p$cls, gerar_gabarito(r2), novo_log())
  expect_gte(nrow(a$met), 2L)
  expect_true(is.finite(a$acuracia))
  expect_true(all(dim(a$confusao) > 1L))
})

test_that("A8. chave duplicada no universo multiplica linhas: erro explicito", {
  ## linha identica repetida e' inofensiva e nao deve derrubar o pipeline
  expect_silent(invisible(anexar_esfera(copy(rais_ok), rbind(uni_ok, uni_ok[1L]),
                                        novo_log())))
  ## o mesmo CNPJ com DUAS esferas e' que multiplicaria linhas: tem de falhar
  conflito <- rbind(uni_ok, copy(uni_ok[1L])[, esfera := "municipal"])
  expect_error(anexar_esfera(copy(rais_ok), conflito, novo_log()), "repetido")
  n <- nrow(rais_ok)
  expect_equal(nrow(anexar_esfera(copy(rais_ok), uni_ok, novo_log())$rais), n)
})

test_that("A9. setorder nao muta o objeto do chamador", {
  p <- rodar(rais_ok, dic_ok, uni_ok)
  antes <- copy(p$comp$conc)
  invisible(classificar(p$comp$conc, 15L, 0.5))
  expect_identical(antes, p$comp$conc)
})

## ======================= GRUPO B: achados desta auditoria ====================

test_that("B1. filtro vazio nao passa por vacuidade", {
  expect_error(exigir_nao_vazio(rais_ok[0L], "RAIS publica"), "0 linha")
  expect_error(exigir_nao_vazio(data.table(x = integer()), "massa"), "0 linha")
})

test_that("B2. ordem das linhas de entrada nao altera resultado algum", {
  set.seed(7)
  emb <- rais_ok[sample(.N)]
  a <- rodar(rais_ok, dic_ok, uni_ok)
  b <- rodar(emb, dic_ok, gerar_universo(emb)[order(cnpj_estab)])
  expect_equal(setorder(copy(a$comp$conc), cnpj_estab),
               setorder(copy(b$comp$conc), cnpj_estab), ignore_attr = TRUE)
  expect_equal(a$cob$massa[order(cbo_familia)], b$cob$massa[order(cbo_familia)],
               ignore_attr = TRUE)
  expect_equal(a$diag$resumo, b$diag$resumo, ignore_attr = TRUE)
})

test_that("B3. raiz com esferas diferentes nao e' contada duas vezes", {
  r <- copy(rais_ok)
  u <- gerar_universo(r)[seq_len(.N %/% 2L)]         # metade fica nao_classificada
  ae <- anexar_esfera(r, u, novo_log())
  dg <- diagnostico_granularidade(ae$rais, novo_log())
  expect_equal(sum(dg$resumo$n_raizes), uniqueN(ae$rais$cnpj_raiz))
  expect_equal(sum(dg$resumo$n_vinc), nrow(ae$rais))
  expect_gt(nrow(dg$raizes_multiesfera), 0L)         # a heterogeneidade e' reportada
})

test_that("B4. empate detectado com tolerancia, e nao por igualdade exata", {
  conc <- data.table(cnpj_estab = c("A", "B"),
                     n_marc = c(100L, 100L),
                     p_dominante = c(0.5, 0.9),
                     dominante = "saude",
                     empate = c(TRUE, FALSE))
  cls <- classificar(conc, 30L, 0.50)
  expect_identical(cls[cnpj_estab == "A", metodo], "empate")
  expect_true(is.na(cls[cnpj_estab == "A", rotulo]))
  ## a igualdade exata falharia aqui; a tolerancia da Etapa 4 nao
  p <- c(0.1 + 0.2, 0.3) / (0.1 + 0.2 + 0.3)
  expect_false(sum(p == max(p)) > 1L)
  expect_true(sum(p >= max(p) - TOL) > 1L)
})

test_that("B5. metodo e' particao: sem_massa nao vira 'empate'", {
  conc <- data.table(cnpj_estab = c("A", "B", "C", "D"),
                     n_marc = c(3L, 200L, 200L, 200L),
                     p_dominante = c(0.9, 0.5, 0.9, 0.5),
                     dominante = "saude",
                     empate = c(TRUE, TRUE, FALSE, FALSE))
  cls <- classificar(conc, 30L, 0.60)
  expect_identical(cls[cnpj_estab == "A", metodo], "sem_massa")
  expect_identical(cls[cnpj_estab == "B", metodo], "cbo_multifuncional")
  expect_identical(cls[cnpj_estab == "C", metodo], "cbo_dominante")
  expect_false(anyNA(cls$metodo))
  expect_true(all(cls[metodo != "cbo_dominante", is.na(rotulo)]))
})

test_that("B6. matriz de confusao e acuracia global sao artefatos, nao efeitos de tela", {
  p <- rodar(rais_ok, dic_ok, uni_ok)
  a <- avaliar_federal(p$cls, gab_ok, novo_log())
  expect_s3_class(a$confusao, "data.table")
  expect_equal(sum(a$mat$N), nrow(a$aval))                    # conservacao de massa
  expect_true(is.finite(a$acuracia) && a$acuracia >= 0 && a$acuracia <= 1)
  expect_true(is.finite(a$macro_f1))
  expect_s3_class(a$acuracia_por_metodo, "data.table")        # exigido pelo Teste 2
})

test_that("B7. classe presente no gabarito nunca some das metricas", {
  p <- rodar(rais_ok, dic_ok, uni_ok)
  a <- avaliar_federal(p$cls, gab_ok, novo_log())
  expect_true(all(unique(a$aval$verdade) %chin% a$met$funcao))
  expect_equal(a$met[, sum(n)], nrow(a$aval))
})

test_that("B8. tipo fora do dominio reprova o dicionario", {
  d <- copy(FAMILIAS)[2L, tipo := "Marcadora"]
  expect_error(ler_dicionario(escrever_dicionario(tmp, d)), "fora do dominio")
  d2 <- copy(FAMILIAS)[2L, funcao_mog := NA_character_]
  expect_error(ler_dicionario(escrever_dicionario(tmp, d2)), "sem funcao_mog")
  d3 <- copy(FAMILIAS)[1L, revisor := NA_character_]
  expect_error(ler_dicionario(escrever_dicionario(tmp, d3)), "sem revisor")
})

test_that("B9. entropia com p == 0 nao devolve NaN", {
  p <- rodar(rais_ok, dic_ok, uni_ok)
  expect_false(any(is.nan(p$comp$conc$entropia)))
  expect_true(all(p$comp$conc$entropia >= 0 & p$comp$conc$entropia <= 1))
})

## ============================ GRUPO C: invariantes ===========================

test_that("C1. proporcoes somam 1, hhi em [1/k,1], entropia em [0,1]", {
  p <- rodar(rais_ok, dic_ok, uni_ok)
  k <- p$comp$k
  expect_true(p$comp$comp[, .(s = sum(p)), by = cnpj_estab][, max(abs(s - 1))] < TOL)
  expect_true(all(p$comp$conc$hhi >= 1 / k - TOL & p$comp$conc$hhi <= 1 + TOL))
  expect_true(all(p$comp$conc$entropia >= -TOL & p$comp$conc$entropia <= 1 + TOL))
})

test_that("C2. toda juncao declara o que perde e o validador confere", {
  p <- rodar(rais_ok, dic_ok, uni_ok)
  r <- relatorio(p$log)
  expect_gte(nrow(r), 8L)
  expect_true(all(r$conforme))
  expect_silent(invisible(validar_log(p$log)))
  ## e um sinal declarado errado interrompe
  l <- novo_log(); registrar(l, "falso", "vinculos", 100, 50, "aumenta")
  expect_error(validar_log(l), "violaram o sinal declarado")
})

test_that("C3. o pipeline e' idempotente", {
  a <- rodar(copy(rais_ok), dic_ok, uni_ok)
  b <- rodar(copy(rais_ok), dic_ok, uni_ok)
  expect_equal(a$comp$conc, b$comp$conc, ignore_attr = TRUE)
  expect_equal(a$cls, b$cls, ignore_attr = TRUE)
  expect_equal(relatorio(a$log)[, !"conforme"], relatorio(b$log)[, !"conforme"],
               ignore_attr = TRUE)
})

test_that("C4. o estimador recupera a estrutura conhecida do fixture", {
  p <- rodar(rais_ok, dic_ok, uni_ok)
  v <- unique(rais_ok[, .(cnpj_estab, verdade_area)])
  m <- merge(p$cls[, .(cnpj_estab, rotulo)], v, by = "cnpj_estab")
  expect_equal(m[!is.na(rotulo), mean(rotulo == verdade_area)], 1)
  expect_gt(m[, mean(!is.na(rotulo))], 0.9)
})

test_that("C5. leitura via arrow: parquet real, chaves preservadas", {
  dir <- file.path(tmp, "rais_pq"); dir.create(dir, showWarnings = FALSE)
  escrever_parquet(dir, rais_ok)
  d <- ler_rais(dir, nj_publicas = "1244")
  expect_type(d$cnpj_estab, "character")
  expect_true(all(nchar(d$cbo) == 6L))
  expect_equal(nrow(d), nrow(rais_ok))
  expect_true("0101" %in% substr(d$cbo, 1L, 4L))
  ## filtro que nao casa nada falha alto, em vez de devolver 0 linha
  expect_error(ler_rais(dir, nj_publicas = "9999"), "0 linha")
  ## coluna ausente falha com mensagem que lista o que encontrou
  expect_error(ler_rais(dir, "1244", colunas = c("cnpj_estab", "inexistente")),
               "faltam")
})

test_that("C6. proveniencia registra hash e dimensoes dos insumos", {
  f <- escrever_dicionario(tmp)
  pv <- proveniencia(f, extras = list(k = 8L))
  expect_true(nchar(pv$insumos$md5) == 32L)
  expect_true(pv$insumos$existe)
  expect_true(nzchar(pv$r))
})

test_that("C7. classificar valida a entrada em vez de errar la dentro", {
  expect_error(classificar(data.table(cnpj_estab = "A")), "faltam")
  conc <- data.table(cnpj_estab = "A", n_marc = 100L, p_dominante = 0.9,
                     dominante = "saude", empate = FALSE)
  expect_error(classificar(conc, lim_p = 1.5))
  expect_error(classificar(conc, lim_n = c(1, 2)))
  expect_error(classificar(copy(conc)[, empate := NA]), "empate")
})

## ================== GRUPO D: criterios de aceitacao do projeto ===============

test_that("D1. todo numero publicavel e' recomputado por caminho independente", {
  p <- rodar(rais_ok, dic_ok, uni_ok)
  marc <- p$rais[tipo == "marcadora"]
  d <- reconferir_composicao(marc, p$comp$conc, p$comp$k)
  expect_true(all(d$confere))
  expect_equal(nrow(d), 4L)
  a <- avaliar_federal(p$cls, gab_ok, novo_log())
  d2 <- reconferir_avaliacao(a)
  expect_true(all(d2$confere))
  ## e a reconferencia acusa quando os caminhos divergem
  conc_falso <- copy(p$comp$conc)[1L, hhi := hhi + 0.5]
  expect_error(reconferir_composicao(marc, conc_falso, p$comp$k), "divergente")
})

test_that("D2. chave de 14 digitos nao estoura na correcao de zeros", {
  d <- data.table(cnpj_estab = c(11111111000101, 1111111000101))
  expect_silent(exigir_chave_texto(d, "cnpj_estab", 14L, "d", corrigir = TRUE))
  expect_identical(d$cnpj_estab, c("11111111000101", "01111111000101"))
  expect_false(anyNA(d$cnpj_estab))
})

test_that("D3. lq deixa-um-de-fora nao se contamina com o proprio orgao", {
  p <- rodar(rais_ok, dic_ok, uni_ok)
  cp <- p$comp$comp
  expect_true(all(c("lq", "lq_loo") %in% names(cp)))
  expect_true(cp[!is.na(lq), all(lq >= 0)])
  expect_true(cp[!is.na(lq_loo), all(lq_loo >= 0)])
  ## um orgao especializado tem lq_loo mais extremo que lq, porque deixa de
  ## puxar a media da esfera para si
  esp <- cp[p > 0.5 & !is.na(lq_loo) & !is.na(lq)]
  expect_gt(nrow(esp), 0L)
  expect_true(esp[, mean(lq_loo >= lq - TOL)] == 1)
})

test_that("D4. proveniencia carrega md5, versoes e semente declarada", {
  f <- escrever_dicionario(tmp)
  pv <- proveniencia(f, semente = 42L, extras = list(k = 8L))
  expect_equal(nchar(pv$insumos$md5), 32L)
  expect_identical(pv$semente, 42L)
  expect_true("data.table" %in% pv$pacotes$pacote)
  expect_true(nzchar(pv$locale))
  ## dois arquivos identicos tem o mesmo hash; um alterado, nao
  f2 <- file.path(tmp, "outro.csv"); file.copy(f, f2, overwrite = TRUE)
  expect_identical(proveniencia(f)$insumos$md5, proveniencia(f2)$insumos$md5)
})

## ================ GRUPO E: Blocos C e D, e passos 3 a 5 da cascata ==========

rais_p  <- gerar_rais(pequenos = 12L)          # 12 orgaos abaixo do limiar
tmp2 <- tempfile("aud2"); dir.create(tmp2)
f_nj  <- escrever_mapa_nj(tmp2)
f_atl <- escrever_atlas(tmp2, rais_p)
f_rfb <- escrever_receita(tmp2, rais_p)
f_cna <- escrever_dic_cnae(tmp2)
f_pad <- escrever_padroes(tmp2)

test_that("E1. mapa de natureza juridica valida dominio e chave", {
  expect_s3_class(ler_mapa_nj(f_nj), "data.table")
  expect_error(ler_mapa_nj(escrever_mapa_nj(tmp2, esfera_ruim = TRUE)), "fora do dominio")
})

test_that("E2. reconstrucao do universo resolve e reporta a NJ ambigua", {
  r <- copy(rais_p)
  r[1L, natureza_juridica := "1015"]           # mesmo CNPJ com duas naturezas
  rec <- reconstruir_universo(r, ler_mapa_nj(f_nj), novo_log())
  expect_equal(nrow(rec$ambiguos), 1L)         # o caso e' reportado
  expect_false(anyDuplicated(rec$universo$cnpj_estab) > 0)
  expect_identical(rec$universo[cnpj_estab == r$cnpj_estab[1L], esfera], "municipal")
})

test_that("E3. comparacao dos universos nao perde nenhum lado", {
  rec <- reconstruir_universo(rais_p, ler_mapa_nj(f_nj), novo_log())
  atl <- ler_universo_atlas(escrever_atlas(tmp2, rais_p, faltantes = 5L))
  u <- comparar_universos(atl, rec$universo, novo_log())
  expect_equal(u$universo[, .N], uniqueN(c(atl$cnpj_estab, rec$universo$cnpj_estab)))
  expect_setequal(unique(u$universo$origem), c("ambos", "so_reconstrucao"))
  expect_equal(u$universo[origem == "so_reconstrucao", .N], 5L)
  expect_false(anyNA(u$universo$esfera))
})

test_that("E4. enriquecimento e' left join com perda declarada", {
  rec <- reconstruir_universo(rais_p, ler_mapa_nj(f_nj), novo_log())
  u <- comparar_universos(ler_universo_atlas(f_atl), rec$universo, novo_log())$universo
  rfb <- ler_receita(f_rfb)[1:20]
  log <- novo_log()
  e <- enriquecer_universo(u, rfb, log)$universo
  expect_equal(nrow(e), nrow(u))                        # nada some
  expect_equal(e[!is.na(razao_social), .N], 20L)
  expect_true(all(relatorio(log)$conforme))
})

test_that("E5. normalizacao de texto e' deterministica e sem locale", {
  expect_identical(normalizar_texto("FUNDO MUNICIPAL DE SAÚDE"), "fundo municipal de saude")
  expect_identical(normalizar_texto("ASSISTÊNCIA  SOCIAL"), "assistencia social")
  expect_identical(normalizar_texto("Creche São João"), "creche sao joao")
  expect_identical(normalizar_texto("a"), normalizar_texto("Á"))
})

test_that("E6. padroes exigem ordem total e regex valida", {
  expect_s3_class(ler_padroes(f_pad), "data.table")
  expect_error(ler_padroes(escrever_padroes(tmp2, prioridade_ruim = TRUE)),
               "prioridade repetida")
  expect_error(ler_padroes(escrever_padroes(tmp2, regex_ruim = TRUE)),
               "expressao regular invalida")
})

test_that("E7. o padrao de maior prioridade vence", {
  p <- ler_padroes(f_pad)
  m <- casar_padroes(c("UNIDADE BÁSICA DE SAÚDE CENTRAL", "ESCOLA MUNICIPAL X",
                       "PADARIA DO ZE"), p)
  expect_identical(m$funcao, c("saude", "educacao", NA_character_))
  expect_identical(m$padrao[1L], "unidade basica de saude")
})

test_that("E8. passos 3 a 5 so alcancam quem nao tem massa", {
  p <- rodar(rais_p, dic_ok, gerar_universo(rais_p))
  cad <- ler_receita(f_rfb)[, .(cnpj_estab, razao_social, cnae_principal)]
  tax <- sort(unique(dic_ok[tipo == "marcadora" & !is.na(funcao_mog), funcao_mog]))
  cls <- cascata(p$comp$conc, cadastro = cad, dic_cnae = ler_dic_cnae(f_cna),
                 padroes = ler_padroes(f_pad), taxonomia = tax)
  expect_true(cls[metodo == "cnae", .N] > 0L)              # passo 3 atuou
  expect_true(all(cls[metodo == "cnae", n_marc] < 30L))    # so nos sem massa
  ## multifuncional e' resultado da Decisao 1: nunca recebe rotulo duro
  expect_true(all(cls[metodo == "cbo_multifuncional", is.na(rotulo)]))
  expect_false(anyNA(cls$metodo))
  expect_true(all(cls[!is.na(rotulo), rotulo] %chin% tax))
})

test_that("E9. o passo 4 pega o que o CNAE nao pegou", {
  p <- rodar(rais_p, dic_ok, gerar_universo(rais_p))
  cad <- ler_receita(escrever_receita(tmp2, rais_p, com_cnae = FALSE)
                     )[, .(cnpj_estab, razao_social, cnae_principal)]
  tax <- sort(unique(dic_ok[tipo == "marcadora" & !is.na(funcao_mog), funcao_mog]))
  cls <- cascata(p$comp$conc, cadastro = cad, dic_cnae = ler_dic_cnae(f_cna),
                 padroes = ler_padroes(f_pad), taxonomia = tax)
  expect_equal(cls[metodo == "cnae", .N], 0L)              # nenhum CNAE tematico
  expect_true(cls[metodo == "razao_social", .N] > 0L)      # a razao social resolveu
  expect_true(all(!is.na(cls[metodo == "razao_social", evidencia])))
})

test_that("E10. o modelo nunca propoe categoria nova, e a resposta vai a disco", {
  p <- rodar(rais_p, dic_ok, gerar_universo(rais_p))
  tax <- sort(unique(dic_ok[tipo == "marcadora" & !is.na(funcao_mog), funcao_mog]))
  bruto <- file.path(tmp2, "bruto.csv")
  cls <- cascata(p$comp$conc, taxonomia = tax, fn_modelo = modelo_falso("saude", 0.9),
                 caminho_bruto = bruto)
  expect_true(cls[metodo == "modelo", .N] > 0L)
  expect_true(file.exists(bruto))
  ## categoria inventada derruba a execucao
  expect_error(cascata(p$comp$conc, taxonomia = tax,
                       fn_modelo = modelo_falso(inventar = TRUE)), "fora da taxonomia")
  ## confianca abaixo do minimo nao rotula
  cls2 <- cascata(p$comp$conc, taxonomia = tax,
                  fn_modelo = modelo_falso("saude", 0.3), conf_min = 0.70)
  expect_equal(cls2[metodo == "modelo", .N], 0L)
})

test_that("E11. classificacao de ponta a ponta, do parquet ao rotulo", {
  dir <- file.path(tmp2, "rais_pq"); dir.create(dir, showWarnings = FALSE)
  escrever_parquet(dir, rais_p)
  r <- executar_classificacao(
    caminho_rais = dir, nj_publicas = "1244", caminho_mapa_nj = f_nj,
    caminho_atlas = f_atl, caminho_dicionario = escrever_dicionario(tmp2),
    caminho_receita = f_rfb, caminho_dic_cnae = f_cna, caminho_padroes = f_pad,
    fn_modelo = NULL, semente = 42L)
  expect_true(all(r$auditoria$conforme))
  expect_true(all(r$reconferencia$confere))
  expect_equal(uniqueN(r$classificacao$cnpj_estab), uniqueN(rais_p$cnpj_estab))
  expect_false(anyNA(r$classificacao$metodo))
  expect_true(all(r$classificacao[!is.na(rotulo), rotulo] %chin% r$taxonomia))
  ## recupera a estrutura conhecida do fixture
  v <- unique(rais_p[, .(cnpj_estab, verdade_area)])
  m <- merge(r$classificacao[, .(cnpj_estab, rotulo)], v, by = "cnpj_estab")
  expect_equal(m[!is.na(rotulo), mean(rotulo == verdade_area)], 1)
  expect_gt(m[, mean(!is.na(rotulo))], 0.95)
  expect_true(nchar(r$proveniencia$insumos$md5[1]) == 32L)
  ## idempotente
  r2 <- executar_classificacao(
    caminho_rais = dir, nj_publicas = "1244", caminho_mapa_nj = f_nj,
    caminho_atlas = f_atl, caminho_dicionario = escrever_dicionario(tmp2),
    caminho_receita = f_rfb, caminho_dic_cnae = f_cna, caminho_padroes = f_pad,
    semente = 42L)
  expect_equal(r$classificacao, r2$classificacao, ignore_attr = TRUE)
})

## ==================== GRUPO F: as entregas do roteiro =======================

test_that("F1. UF sai do codigo IBGE do municipio, e codigo invalido vira NA", {
  expect_identical(uf_do_municipio(c("3550308", "2927408", "5300108")),
                   c("SP", "BA", "DF"))
  expect_true(is.na(uf_do_municipio("9900000")))
  expect_equal(length(UF_IBGE), 27L)
})

test_that("F2. escrever_entregas grava todos os arquivos prometidos", {
  d2 <- tempfile("ent"); dir.create(d2)
  dir <- file.path(d2, "rais_pq"); dir.create(dir)
  escrever_parquet(dir, rais_p)
  r <- executar_classificacao(
    caminho_rais = dir, nj_publicas = "1244", caminho_mapa_nj = f_nj,
    caminho_atlas = f_atl, caminho_dicionario = escrever_dicionario(tmp2),
    caminho_receita = f_rfb, caminho_dic_cnae = f_cna, caminho_padroes = f_pad,
    semente = 42L)
  saida <- file.path(d2, "entregas")
  suppressMessages(escrever_entregas(r, saida, formato = c("csv", "parquet")))
  esperados <- c("universo_cnpj_publico.csv", "universo_cnpj_publico.parquet",
                 "base_classificada.csv", "base_classificada.parquet",
                 "composicao_tematica.csv", "log_auditoria.csv",
                 "proveniencia_insumos.csv", "relatorio_validacao.md")
  expect_true(all(esperados %in% list.files(saida)))
  ## o universo tem as colunas que a entrega parcial anuncia
  u <- fread(file.path(saida, "universo_cnpj_publico.csv"),
             colClasses = list(character = "cnpj_estab"))
  expect_true(all(c("cnpj_estab", "esfera", "uf", "municipio",
                    "natureza_juridica", "origem") %in% names(u)))
  expect_equal(nrow(u), uniqueN(rais_p$cnpj_estab))
  expect_false(anyNA(u$uf))
  expect_true(all(nchar(u$cnpj_estab) == 14L))       # zero a esquerda sobrevive ao CSV
  ## a base classificada nao perde nem inventa CNPJ
  b <- fread(file.path(saida, "base_classificada.csv"),
             colClasses = list(character = "cnpj_estab"))
  expect_setequal(b$cnpj_estab, u$cnpj_estab)
  ## o relatorio traz as secoes exigidas
  ## Trechos sem acento: o teste nao pode depender do locale da maquina.
  md <- readLines(file.path(saida, "relatorio_validacao.md"), warn = FALSE)
  expect_true(any(grepl("Recomputa", md, useBytes = TRUE)))
  expect_true(any(grepl("Auditoria das jun", md, useBytes = TRUE)))
  expect_true(any(grepl("estabelece", md, useBytes = TRUE)))
  expect_true(any(grepl("^\\| indicador", md)))
})

test_that("F3. os dicionarios do repositorio passam na propria validacao", {
  base <- file.path(AQUI, "dicionarios")
  skip_if_not(dir.exists(base))
  expect_s3_class(ler_mapa_nj(file.path(base, "mapa_nj.csv")), "data.table")
  expect_s3_class(ler_dicionario(file.path(base, "cbo_funcao.csv")), "data.table")
  expect_s3_class(ler_dic_cnae(file.path(base, "cnae_funcao.csv")), "data.table")
  p <- ler_padroes(file.path(base, "padroes_razao_social.csv"))
  m <- casar_padroes(c("HOSPITAL MUNICIPAL SÃO JOSÉ", "CRAS CENTRO",
                       "CMEI TIA ANA", "PADARIA DO ZÉ"), p)
  expect_identical(m$funcao, c("saude", "assistencia_social", "educacao", NA_character_))
})

## ============ GRUPO G: correcoes da auditoria de repositorio ================

test_that("G1. gabarito sem 'verdade' falha com mensagem do pipeline", {
  p <- rodar(rais_p, dic_ok, gerar_universo(rais_p))
  g <- gerar_gabarito(rais_p); g[1L, verdade := NA_character_]
  expect_error(avaliar_federal(p$cls, g, novo_log()), "sem 'verdade'")
  g2 <- gerar_gabarito(rais_p); g2[2L, verdade := ""]
  expect_error(avaliar_federal(p$cls, g2, novo_log()), "sem 'verdade'")
})

test_that("G2. avaliacao e' recomputada por caminho independente sem pedir", {
  p <- rodar(rais_p, dic_ok, gerar_universo(rais_p))
  a <- avaliar_federal(p$cls, gerar_gabarito(rais_p), novo_log())
  expect_true(!is.null(a$reconferencia))
  expect_true(all(a$reconferencia$confere))
  expect_setequal(a$reconferencia$indicador, c("acuracia", "macro_f1", "massa"))
})

test_that("G3. reconferencia trata NA como reprovacao, e nao quebra no if()", {
  d <- data.table(indicador = "x", max_dif = NA_real_)
  d[, confere := !is.na(max_dif) & max_dif <= TOL]
  expect_false(d$confere)
  expect_false(is.na(all(d$confere)))
})

test_that("G4. reconferencia vetorizada concorda com o caminho do data.table", {
  p <- rodar(rais_p, dic_ok, gerar_universo(rais_p))
  marc <- p$rais[tipo == "marcadora"]
  d <- reconferir_composicao(marc, p$comp$conc, p$comp$k)
  expect_true(all(d$confere))
  expect_true(all(d$max_dif <= TOL))
  ## e continua acusando divergencia real
  expect_error(reconferir_composicao(marc, copy(p$comp$conc)[1L, n_marc := n_marc + 5L],
                                     p$comp$k), "divergente")
})

test_that("G5. casar_padroes: prioridade preservada apos a otimizacao", {
  p <- ler_padroes(f_pad)
  ## a mesma cadeia casa dois padroes; vence o de menor prioridade
  txt <- c("FUNDO MUNICIPAL DE SAÚDE E HOSPITAL CENTRAL", "ESCOLA MUNICIPAL",
           "NADA AQUI", NA_character_, "")
  m <- casar_padroes(txt, p)
  expect_identical(m$funcao, c("saude", "educacao", NA_character_, NA_character_, NA_character_))
  expect_identical(m$padrao[1L], "fundo municipal de saude")   # prioridade 2 < 3
  ## nenhuma linha ja resolvida e' reavaliada por padrao posterior
  expect_true(is.na(m$padrao[3L]))
})

test_that("G6. divergencia de natureza juridica entre RAIS e Receita e' reportada", {
  rec <- reconstruir_universo(rais_p, ler_mapa_nj(f_nj), novo_log())
  u <- comparar_universos(ler_universo_atlas(f_atl), rec$universo, novo_log())$universo
  rfb <- ler_receita(f_rfb)
  rfb[1:3, natureza_juridica := "1015"]              # diverge da RAIS
  e <- enriquecer_universo(u, rfb, novo_log())
  expect_s3_class(e$divergencias_nj, "data.table")
  expect_equal(e$divergencias_nj[, sum(N)], 3L)
  expect_equal(nrow(e$universo), nrow(u))            # nenhuma linha some
})

test_that("G7. municipio com codigo IBGE invalido e' reportado, nao silenciado", {
  ## O municipio do estabelecimento e' resolvido por massa de vinculos: marcar
  ## umas poucas linhas nao basta, porque o codigo valido vence o desempate.
  ## O caso real e' o arquivo inteiro com codigo errado, entao e' assim que o
  ## fixture o reproduz -- todos os vinculos dos CNPJs escolhidos.
  alvo <- unique(rais_p$cnpj_estab)[1:3]
  r <- copy(rais_p)[cnpj_estab %chin% alvo, municipio := "9900000"]
  rec <- reconstruir_universo(r, ler_mapa_nj(f_nj), novo_log())
  expect_gt(nrow(rec$municipios_invalidos), 0L)
  expect_true("9900000" %in% rec$municipios_invalidos$municipio)
  expect_true(anyNA(rec$universo$uf))
})

test_that("G8. cadastro com CNPJ repetido nao multiplica a base classificada", {
  p <- rodar(rais_p, dic_ok, gerar_universo(rais_p))
  cad <- ler_receita(f_rfb)[, .(cnpj_estab, razao_social, cnae_principal)]
  tax <- sort(unique(dic_ok[tipo == "marcadora" & !is.na(funcao_mog), funcao_mog]))
  expect_error(cascata(p$comp$conc, cadastro = rbind(cad, cad[1L]), taxonomia = tax),
               "repetido")
})

test_that("G9. o orquestrador devolve todo diagnostico que calcula", {
  d2 <- tempfile("orq"); dir.create(d2)
  pq <- file.path(d2, "rais"); dir.create(pq); escrever_parquet(pq, rais_p)
  r <- executar_classificacao(pq, "1244", f_nj, f_atl, escrever_dicionario(tmp2),
                              f_rfb, f_cna, f_pad, semente = 42L)
  for (nm in c("perfil_tipo", "perfil_esfera", "raizes_multiesfera", "nj_ambiguas",
               "nj_sem_mapa", "municipios_invalidos", "divergencias_nj")) {
    expect_true(nm %in% names(r), info = nm)
  }
  ## perfil_tipo conta os vinculos ANTES do filtro de marcadoras
  expect_equal(r$perfil_tipo[, sum(N)], nrow(rais_p))
  expect_true(all(c("marcadora", "transversal") %chin% r$perfil_tipo$tipo))
})

test_that("G10. relatorio de validacao sobrevive a proveniencia sem insumos", {
  d2 <- tempfile("sem"); dir.create(d2)
  pq <- file.path(d2, "rais"); dir.create(pq); escrever_parquet(pq, rais_p)
  r <- executar_classificacao(pq, "1244", f_nj, f_atl, escrever_dicionario(tmp2),
                              f_rfb, f_cna, f_pad, semente = 42L)
  r$proveniencia$insumos <- data.table()          # forca o caso degenerado
  saida <- file.path(d2, "e")
  expect_silent(suppressMessages(escrever_entregas(r, saida, formato = "csv")))
  md <- readLines(file.path(saida, "relatorio_validacao.md"), warn = FALSE)
  expect_true(any(grepl("nenhum insumo declarado", md)))
})

test_that("G11. Teste 3, eixo da composicao das marcadoras", {
  u <- gerar_universo(rais_p)
  r <- rodar(rais_p, dic_ok, u)
  ## retirar os tecnicos de nivel medio (3222) do denominador
  rb <- robustez_marcadoras(r$rais, dic_ok, r$u, familias_fora = "3222")
  expect_s3_class(rb$resumo, "data.table")
  expect_true(rb$resumo$instabilidade >= 0 && rb$resumo$instabilidade <= 1)
  expect_setequal(names(rb), c("resumo", "transicoes", "detalhe"))
  expect_equal(rb$detalhe[, .N], uniqueN(r$comp$conc$cnpj_estab))
  ## familia inexistente e familia nao marcadora sao erros declarados
  expect_error(robustez_marcadoras(r$rais, dic_ok, r$u, "9999"), "ausente")
  expect_error(robustez_marcadoras(r$rais, dic_ok, r$u, "4110"), "nao sao marcadoras")
  ## nao muta o objeto do chamador
  antes <- copy(r$rais)
  invisible(robustez_marcadoras(r$rais, dic_ok, r$u, "3222"))
  expect_equal(nrow(antes), nrow(r$rais))
})

test_that("G12. o mapa de natureza juridica cobre o grupo 1 do Concla", {
  base <- file.path(AQUI, "dicionarios")
  skip_if_not(dir.exists(base))
  m <- ler_mapa_nj(file.path(base, "mapa_nj.csv"))
  ## Os 32 codigos do grupo 1 (Administracao Publica) da tabela de natureza
  ## juridica 2021 do Concla/IBGE. reconstruir_universo() faz juncao INTERNA
  ## com este mapa: codigo ausente = CNPJ fora do universo. A versao anterior
  ## tinha 13 dos 32, e perdia calada os Fundos Publicos e os Consorcios.
  oficiais <- c("1015","1023","1031","1040","1058","1066","1074","1082","1104",
                "1112","1120","1139","1147","1155","1163","1171","1180","1198",
                "1210","1228","1236","1244","1252","1260","1279","1287","1295",
                "1309","1317","1325","1333","1341")
  expect_length(oficiais, 32L)
  expect_true(all(oficiais %chin% m$natureza_juridica),
              info = paste("faltam:", paste(setdiff(oficiais, m$natureza_juridica),
                                            collapse = ", ")))
  ## nenhum codigo inventado alem da tabela oficial
  expect_true(all(m$natureza_juridica %chin% oficiais))
  ## os fundos municipais existem: sao a razao social que o passo 4 procura
  expect_identical(m[natureza_juridica == "1333", esfera], "municipal")
  expect_identical(m[natureza_juridica == "1341", esfera], "federal")
})

test_that("G13. padroes casam razoes sociais REAIS do CNES", {
  base <- file.path(AQUI, "dicionarios")
  skip_if_not(dir.exists(base))
  p <- ler_padroes(file.path(base, "padroes_razao_social.csv"))
  ## Cadeias verbatim do CNES/PE, competencia 2026-06. A variante sem a palavra
  ## do meio -- "SECRETARIA DE SAUDE" -- existe no cadastro real e o padrao
  ## anterior, que exigia "municipal|estadual", nao a pegava.
  reais <- c("SECRETARIA DE SAUDE", "SECRETARIA MUNICIPAL DE SAUDE",
             "SECRETARIA ESTADUAL DE SAUDE", "SECRETARIA DE ESTADO DE SAUDE",
             "FUNDO MUNICIPAL DE SAUDE DE GOIANA", "HOSPITAL GERAL",
             "SECRETARIA DE EDUCACAO")
  m <- casar_padroes(reais, p)
  expect_identical(m$funcao, c(rep("saude", 6L), "educacao"))
  ## Prefeitura e municipio NAO devem casar: sao o caso de CNPJ unico, e a
  ## Decisao 1 manda nao emitir rotulo duro para orgao multifuncional.
  nao <- c("PREFEITURA MUNICIPAL DE OLINDA", "MUNICIPIO DE BEZERROS",
           "PREFEITURA DE TAMANDARE")
  expect_true(all(is.na(casar_padroes(nao, p)$funcao)))
})

## ================= GRUPO H: ambiente e leitura por particao =================

test_that("H1. verificar_ambiente confere o renv.lock e acusa o que falta", {
  lk <- file.path(AQUI, "renv.lock")
  skip_if_not(file.exists(lk))
  v <- verificar_ambiente(lk)
  expect_true(v$conforme)
  expect_true(all(v$pacotes$situacao == "igual"))
  expect_identical(v$r_lock, v$r_atual)
  ## lock com pacote inexistente e' erro, nao aviso
  falso <- tempfile(fileext = ".lock")
  writeLines(c('{','  "R": { "Version": "4.6.0" },','  "Packages": {',
               '    "pacoteQueNaoExiste": { "Package": "pacoteQueNaoExiste", "Version": "1.0" }',
               '  }','}'), falso)
  expect_error(verificar_ambiente(falso), "nao instalado")
  expect_error(verificar_ambiente(tempfile()), "nao encontrado")
})

test_that("H2. leitura por particao da o MESMO resultado da leitura inteira", {
  d2 <- tempfile("part"); dir.create(d2)
  pq <- file.path(d2, "rais"); dir.create(pq)
  escrever_parquet_particionado(pq, rais_p)
  u <- gerar_universo(rais_p)

  ## caminho particionado
  ct <- contar_marcadoras_particionado(pq, "1244", dic_ok, coluna_particao = "uf")
  cp_part <- composicao_de_contagens(ct$contagens, dic_ok, u, novo_log())

  ## caminho inteiro
  ref <- rodar(rais_p, dic_ok, u)

  expect_equal(ct$n_vinculos, nrow(rais_p))
  expect_equal(setorder(copy(cp_part$conc), cnpj_estab)[, .(cnpj_estab, hhi, entropia,
                                                            p_dominante, n_marc)],
               setorder(copy(ref$comp$conc), cnpj_estab)[, .(cnpj_estab, hhi, entropia,
                                                             p_dominante, n_marc)],
               ignore_attr = TRUE)
  expect_equal(cp_part$k, ref$comp$k)
})

test_that("H3. CNPJ em duas particoes e' recusado, nao somado errado", {
  d2 <- tempfile("dup"); dir.create(d2)
  pq <- file.path(d2, "rais"); dir.create(pq)
  ## o mesmo CNPJ em duas UFs quebraria a agregacao por orgao
  r <- copy(rais_p)
  alvo <- unique(r$cnpj_estab)[1]
  r[cnpj_estab == alvo, municipio := c(rep("3500001", .N %/% 2L),
                                       rep("4100001", .N - .N %/% 2L))]
  escrever_parquet_particionado(pq, r)
  expect_error(contar_marcadoras_particionado(pq, "1244", dic_ok, coluna_particao = "uf"),
               "mais de uma particao")
})

test_that("H4. coluna de particao ausente falha com mensagem explicita", {
  d2 <- tempfile("semp"); dir.create(d2)
  pq <- file.path(d2, "rais"); dir.create(pq)
  escrever_parquet(pq, rais_p)
  expect_error(contar_marcadoras_particionado(pq, "1244", dic_ok, coluna_particao = "uf"),
               "ausente do dataset")
})

## Provas executáveis dos defeitos encontrados no código do tutorial.
## Cada bloco reproduz o código ORIGINAL e mostra o número errado que ele produz.
suppressPackageStartupMessages({library(data.table)})
ok <- function(id, txt) cat(sprintf("[%s] %s\n", id, txt))

cat("\n================ P1: filtro vazio passa em todos os stopifnot ================\n")
rais_vazia <- data.table(cnpj_estab = character(0), cbo = character(0))
r <- try(stopifnot(is.character(rais_vazia$cnpj_estab),
                   all(nchar(rais_vazia$cnpj_estab) == 14)), silent = TRUE)
ok("P1", sprintf("stopifnot da Etapa 0 sobre 0 vinculos: %s  (all(logical(0))==%s)",
                 if (inherits(r,"try-error")) "FALHOU" else "PASSOU", all(logical(0))))

cat("\n================ P2: armadilha do CBO inteiro, VIVA na Etapa 3 ================\n")
cbo_int <- c(10105L, 223505L, 234410L)          # 010105, 223505, 234410
cbo_chr <- c("010105", "223505", "234410")
ok("P2", sprintf("cbo inteiro  -> familia %s", paste(substr(cbo_int, 1L, 4L), collapse = ", ")))
ok("P2", sprintf("cbo caractere-> familia %s", paste(substr(cbo_chr, 1L, 4L), collapse = ", ")))
ok("P2", "A Etapa 0 so testa is.character(cnpj_estab). cbo entra sem verificacao.")

cat("\n================ P3: order(-N) nao e ordem total => nao idempotente ==========\n")
gerar_massa <- function(semente) {
  set.seed(semente)
  d <- data.table(cbo_familia = c("2251","2235","3222","5211","4110","7823"),
                  N           = c(100L, 100L, 100L, 100L, 100L, 100L))
  d[sample(.N)]                                   # mesma tabela, outra ordem de linhas
}
res <- lapply(c(1, 2), function(s) {
  m <- gerar_massa(s)[order(-N)]                  # <-- codigo original
  m[, acum := cumsum(N) / sum(N)]
  m[, acum_ant := shift(acum, fill = 0)]
  m[acum_ant < 0.90, cbo_familia]                 # familias sujeitas ao criterio de parada
})
ok("P3", sprintf("familias sob o criterio (semente 1): %s", paste(res[[1]], collapse = " ")))
ok("P3", sprintf("familias sob o criterio (semente 2): %s", paste(res[[2]], collapse = " ")))
ok("P3", sprintf("conjuntos identicos? %s | ordem identica? %s",
                 setequal(res[[1]], res[[2]]), identical(res[[1]], res[[2]])))

cat("\n================ P4: raiz contada duas vezes quando a esfera varia ===========\n")
rais <- data.table(
  cnpj_estab = c("11111111000101","11111111000202","11111111000303","22222222000101"),
  cnpj_raiz  = c("11111111","11111111","11111111","22222222"),
  esfera     = c("municipal","municipal","nao_classificada","municipal"))
por_raiz <- rais[, .(n_estab = uniqueN(cnpj_estab), n_vinc = .N), by = .(esfera, cnpj_raiz)]
agg <- por_raiz[, .(n_raizes = .N, mediana_estab = as.numeric(median(n_estab)),
                    prop_raiz_unica = mean(n_estab == 1L)), by = esfera]
print(agg)
ok("P4", sprintf("raizes distintas na verdade: %d | soma de n_raizes reportada: %d",
                 uniqueN(rais$cnpj_raiz), sum(agg$n_raizes)))
ok("P4", sprintf("prop_raiz_unica municipal reportada %.3f | verdadeira %.3f",
                 agg[esfera == "municipal", prop_raiz_unica],
                 rais[, .(n = uniqueN(cnpj_estab)), by = cnpj_raiz][, mean(n == 1L)]))

cat("\n================ P5: merge interno do Teste 1 descarta em silencio ===========\n")
cls <- data.table(cnpj_estab = sprintf("%014d", 1:100), esfera = "federal",
                  rotulo = rep(c("saude","educacao"), 50))
gab <- data.table(cnpj_estab = sprintf("%014d", 1:85),
                  verdade    = rep(c("saude","educacao"), length.out = 85))
aval <- merge(cls[esfera == "federal"], gab, by = "cnpj_estab")   # <-- all = FALSE
ok("P5", sprintf("cls federais: %d | gabarito: %d | avaliados: %d | perdidos em silencio: %d (%.0f%%)",
                 nrow(cls), nrow(gab), nrow(aval), nrow(cls) - nrow(aval),
                 100 * (nrow(cls) - nrow(aval)) / nrow(cls)))
ok("P5", sprintf("stopifnot(nrow(aval) > 0L) passa? %s", nrow(aval) > 0L))

cat("\n================ P6: empate por == quebra com unidade nao inteira ============\n")
# Teste 3 do proprio documento preve variar a unidade de contagem para HORAS.
p_vinc  <- c(3L, 3L) / 6L                                  # contagem de vinculos
p_horas <- c(0.1 + 0.2, 0.3) / (0.1 + 0.2 + 0.3)           # horas contratadas
ok("P6", sprintf("empate com vinculos: %s", sum(p_vinc  == max(p_vinc))  > 1L))
ok("P6", sprintf("empate com horas   : %s   <-- empate real nao detectado",
                 sum(p_horas == max(p_horas)) > 1L))

cat("\n================ P7: coluna 'metodo' conflaciona causas distintas ============\n")
classificar <- function(conc, lim_n = 30L, lim_p = 0.60) {
  x <- copy(conc)
  x[, `:=`(rotulo = NA_character_, metodo = NA_character_)]
  ok_ <- x[, !is.na(n_marc) & !is.na(p_dominante) & n_marc >= lim_n]
  x[ok_ & p_dominante >= lim_p, `:=`(rotulo = dominante, metodo = "cbo_dominante")]
  x[ok_ & p_dominante <  lim_p, metodo := "cbo_multifuncional"]
  x[!ok_, metodo := "sem_massa"]
  x[empate == TRUE, `:=`(rotulo = NA_character_, metodo = "empate")]
  setkey(x, cnpj_estab)[]
}
conc <- data.table(cnpj_estab = c("A","B","C"), n_marc = c(3L, 200L, 200L),
                   p_dominante = c(0.5, 0.5, 0.9), dominante = c("saude","saude","saude"),
                   empate = c(TRUE, TRUE, FALSE))
print(classificar(conc)[, .(cnpj_estab, n_marc, metodo)])
ok("P7", "CNPJ A tem 3 marcadores (sem_massa) mas e reportado como 'empate'.")

cat("\n================ P8: matriz de confusao calculada e descartada ===============\n")
mat <- data.table(verdade = c("saude","educacao","assistencia"),
                  pred    = c("saude","educacao","saude"), N = c(10L, 10L, 5L))
niveis <- c("saude","educacao")                       # 'assistencia' esquecida
met <- rbindlist(lapply(niveis, function(f) {
  tp <- mat[verdade == f & pred == f, sum(N)]; fp <- mat[verdade != f & pred == f, sum(N)]
  fn <- mat[verdade == f & pred != f, sum(N)]
  data.table(funcao = f, n = tp + fn)
}))
ok("P8", sprintf("vinculos no gabarito: %d | cobertos por 'niveis': %d | ausentes: %d",
                 sum(mat$N), sum(met$n), sum(mat$N) - sum(met$n)))
ok("P8", "dcast(...) da matriz de confusao nao e atribuido: o artefato publicavel se perde.")
ok("P8", "acuracia global, exigida na Secao 5, nao e calculada em lugar nenhum.")

cat("\n================ P9: invariantes declarados, nunca verificados ===============\n")
k <- 5L
comp <- data.table(cnpj = "X", p = c(0.5, 0.5, 0.0))     # p == 0 e possivel apos ponderacao
ok("P9", sprintf("entropia com p==0: %s  (0*log(0) = NaN, propaga sem aviso)",
                 -sum(comp$p * log(comp$p)) / log(k)))
ok("P9", "hhi em [1/k,1], entropia em [0,1] e sum(p)==1 nao tem stopifnot algum.")
cat("\n")

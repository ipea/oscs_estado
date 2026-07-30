## Executa a suite de regressao. Rode a partir da pasta do pacote:
##   Rscript executar_testes.R
`%||%` <- function(a, b) if (is.null(a)) b else a
suppressMessages(library(testthat))

r <- as.data.frame(test_file("testes_regressao.R", reporter = "silent"))
cat(sprintf("\nTESTES: %d | ASSERCOES: %d | FALHAS: %d | ERROS: %d\n",
            nrow(r), sum(r$passed) + sum(r$failed), sum(r$failed), sum(r$error)))
if (sum(r$failed) + sum(r$error) > 0) {
  print(r[r$failed > 0 | r$error, c("test", "failed", "error")])
  quit(status = 1L)
}

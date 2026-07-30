## Demonstra a classificacao setorial de ponta a ponta, sobre dados sinteticos
## de estrutura conhecida. Rode:  Rscript exemplo_execucao.R
##
## Para rodar nos dados reais, troque os caminhos abaixo pelos seus arquivos.
## O mapa de natureza juridica e os dicionarios NAO vem prontos de proposito:
## conferir no Concla e revisar a mao, como o roteiro manda.

source("pipeline_blocos.R")
source("fixtures.R")

dir <- tempfile("exemplo"); dir.create(dir)
rais <- gerar_rais(n_orgaos = 60L, pequenos = 15L, semente = 42L)
pq <- file.path(dir, "rais"); dir.create(pq); escrever_parquet(pq, rais)

r <- executar_classificacao(
  caminho_rais       = pq,
  nj_publicas        = "1244",
  caminho_mapa_nj    = escrever_mapa_nj(dir),
  caminho_atlas      = escrever_atlas(dir, rais),
  caminho_dicionario = escrever_dicionario(dir),
  caminho_receita    = escrever_receita(dir, rais),
  caminho_dic_cnae   = escrever_dic_cnae(dir),
  caminho_padroes    = escrever_padroes(dir),
  fn_modelo          = NULL,        # passo 5 desligado; injete sua funcao aqui
  semente            = 42L)

cat("\n=== 1. Universo: divergencia entre o Atlas e a reconstrucao ===\n")
print(r$divergencias_universo)

cat("\n=== 2. Granularidade por esfera (Bloco B) ===\n")
print(r$diagnostico$resumo)

cat("\n=== 3. Classificacao por metodo da cascata (Bloco G) ===\n")
print(r$classificacao[, .(n = .N, rotulados = sum(!is.na(rotulo))), keyby = metodo])

cat("\n=== 4. Composicao tematica dos rotulados ===\n")
print(r$classificacao[!is.na(rotulo), .N, keyby = rotulo])

cat("\n=== 4b. Diagnosticos que o pipeline calcula e agora devolve ===\n")
cat("perfil por tipo de CBO (antes do filtro de marcadoras):\n"); print(r$perfil_tipo)
cat("raizes com estabelecimentos em mais de uma esfera:", nrow(r$raizes_multiesfera), "\n")
cat("naturezas juridicas ausentes do mapa:", nrow(r$nj_sem_mapa), "\n")
cat("municipios com codigo IBGE nao reconhecido:", nrow(r$municipios_invalidos), "\n")
cat("divergencias de natureza juridica entre RAIS e Receita:",
    if (nrow(r$divergencias_nj)) r$divergencias_nj[, sum(N)] else 0L, "\n")

cat("\n=== 5. Recomputacao por caminho independente (Bloco H) ===\n")
print(r$reconferencia)

cat("\n=== 6. Log de auditoria: toda juncao declara o que perde ===\n")
print(r$auditoria[, .(passo, unidade, antes, depois, sinal_declarado, conforme)])

cat("\n=== 7. Proveniencia ===\n")
print(r$proveniencia$insumos[, .(arquivo = basename(arquivo), bytes, md5)])
cat("semente:", r$proveniencia$semente, "| R:", r$proveniencia$r, "\n")

## Conferencia contra a verdade conhecida do fixture.
v <- unique(rais[, .(cnpj_estab, verdade_area)])
m <- merge(r$classificacao[, .(cnpj_estab, rotulo, metodo)], v, by = "cnpj_estab")
cat(sprintf("\n=== 8. Contra a estrutura que gerou os dados ===\ncobertura %.3f | acuracia dos rotulados %.3f\n",
            m[, mean(!is.na(rotulo))], m[!is.na(rotulo), mean(rotulo == verdade_area)]))
print(m[!is.na(rotulo), .(n = .N, acuracia = mean(rotulo == verdade_area)), keyby = metodo])

## As entregas que o roteiro promete, gravadas em disco.
cat("\n=== 9. Entregas ===\n")
arq <- escrever_entregas(r, file.path(dir, "entregas"), formato = c("csv", "parquet"))
print(data.table(arquivo = basename(arq), bytes = file.size(arq)))
cat("\nAs entregas estao em:", file.path(dir, "entregas"), "\n")

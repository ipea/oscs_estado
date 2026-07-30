## =============================================================================
## Classificacao tematica de orgaos publicos -- Blocos A a H, cascata completa e Testes 1 a 3.
## Versao auditada. Comentarios sem acento por consistencia com o original.
##
## Regra geral do arquivo: nenhuma funcao le ou escreve variavel global; toda
## juncao declara o que perde; todo invariante e' condicao de parada.
##
## CONTRATO DE MUTACAO. anexar_esfera(), cobertura_dicionario() e composicao()
## alteram 'rais' POR REFERENCIA, de proposito: a RAIS tem dezenas de milhoes
## de linhas e copia-la a cada etapa dobraria o pico de memoria. Quem precisar
## do objeto intacto passa copy(rais). Todas as demais funcoes sao puras --
## classificar() e robustez_limiares() copiam a entrada antes de mexer.
## =============================================================================

suppressPackageStartupMessages(library(data.table))
## dplyr NAO e' anexado: dplyr::first/last/between mascaram os homonimos de
## data.table. Os verbos sobre Dataset do arrow sao chamados com dplyr:: .

TOL <- 1e-9

## ---- 0. Auditoria, esquema e proveniencia -----------------------------------

novo_log <- function() {
  e <- new.env(parent = emptyenv())
  e$itens <- list()
  e
}

## Cada registro declara a unidade contada e o sinal esperado da variacao.
registrar <- function(log, passo, unidade, antes, depois,
                      sinal = c("igual", "reduz", "aumenta", "qualquer")) {
  sinal <- match.arg(sinal)
  antes <- as.numeric(antes); depois <- as.numeric(depois)
  obs <- if (isTRUE(all.equal(antes, depois))) "igual" else
         if (depois < antes) "reduz" else "aumenta"
  log$itens[[length(log$itens) + 1L]] <- data.table(
    passo = passo, unidade = unidade, antes = antes, depois = depois,
    delta = depois - antes,
    prop = if (antes > 0) (depois - antes) / antes else NA_real_,
    sinal_declarado = sinal, sinal_observado = obs,
    ## "reduz" e' nao crescente e "aumenta" e' nao decrescente: um filtro que
    ## legitimamente nao remove nada nao pode derrubar o pipeline.
    conforme = switch(sinal,
                      igual    = obs == "igual",
                      reduz    = depois <= antes,
                      aumenta  = depois >= antes,
                      qualquer = TRUE))
  invisible(log)
}

relatorio <- function(log) {
  if (!length(log$itens)) return(data.table())
  rbindlist(log$itens)
}

## Validador final: percorre o log e interrompe se algum passo violou o que
## declarou. Roda no fim, mas cada passo tambem pode ser conferido na hora.
validar_log <- function(log) {
  r <- relatorio(log)
  if (nrow(r) && !all(r$conforme)) {
    m <- r[conforme == FALSE]
    stop(sprintf("[AUDITORIA] %d passo(s) violaram o sinal declarado:\n%s",
                 nrow(m), paste(sprintf("  - %s: declarou '%s', observou '%s' (%s: %s -> %s)",
                                        m$passo, m$sinal_declarado, m$sinal_observado,
                                        m$unidade, m$antes, m$depois), collapse = "\n")),
         call. = FALSE)
  }
  invisible(r)
}

exigir_colunas <- function(d, cols, obj) {
  falta <- setdiff(cols, names(d))
  if (length(falta)) {
    stop(sprintf("[ESQUEMA] %s: faltam %s.\n  Encontradas: %s",
                 obj, paste(falta, collapse = ", "),
                 paste(names(d), collapse = ", ")), call. = FALSE)
  }
  invisible(TRUE)
}

exigir_nao_vazio <- function(d, obj) {
  ## Um filtro que devolve zero linha faz all(), stopifnot() e cobertura
  ## passarem por vacuidade. E' o modo de falha mais caro do pipeline.
  if (!nrow(d)) {
    stop(sprintf("[VAZIO] %s tem 0 linha. Confira o filtro, o caminho e o tipo das chaves.",
                 obj), call. = FALSE)
  }
  invisible(TRUE)
}

## Chave com zero a esquerda: falha alto e diz como consertar. Com
## corrigir = TRUE, completa com zeros e registra a correcao na auditoria.
exigir_chave_texto <- function(d, col, largura, obj, corrigir = FALSE, log = NULL) {
  v <- d[[col]]
  if (!is.character(v)) {
    if (!corrigir) {
      stop(sprintf(paste0("[TIPO] %s$%s e' %s, nao character.\n",
                          "  Chave com zero a esquerda lida como numero perde o zero:\n",
                          "  a familia de CBO 0101 vira 1010 em substr(). Leia com\n",
                          "  colClasses/schema como texto, ou passe corrigir = TRUE."),
                   obj, col, class(v)[1L]), call. = FALSE)
    }
    ## as.integer estoura em 14 digitos (> 2^31) e devolve NA: o CNPJ inteiro
    ## sairia como NA justamente na coluna que se quer consertar.
    v <- formatC(as.numeric(v), width = largura, flag = "0", format = "f", digits = 0)
    set(d, j = col, value = v)
    if (!is.null(log)) registrar(log, sprintf("%s$%s: zeros restaurados", obj, col),
                                 "valores", length(v), length(v), "igual")
  }
  mau <- which(is.na(v) | nchar(v) != largura)
  if (length(mau)) {
    stop(sprintf("[TIPO] %s$%s: %d de %d valores nao tem %d caracteres. Exemplos: %s",
                 obj, col, length(mau), length(v), largura,
                 paste(utils::head(v[mau], 5L), collapse = ", ")), call. = FALSE)
  }
  invisible(TRUE)
}

exigir_chave_unica <- function(d, col, obj) {
  dup <- d[[col]][duplicated(d[[col]])]
  if (length(dup)) {
    stop(sprintf("[CHAVE] %s$%s tem %d valor(es) repetido(s); a juncao multiplicaria linhas. Exemplos: %s",
                 obj, col, length(unique(dup)),
                 paste(utils::head(unique(dup), 5L), collapse = ", ")), call. = FALSE)
  }
  invisible(TRUE)
}

proveniencia <- function(arquivos = character(), semente = NA_integer_, extras = list()) {
  h <- if (length(arquivos)) {
    data.table(arquivo = arquivos,
               existe = file.exists(arquivos),
               bytes = file.size(arquivos),
               md5 = vapply(arquivos, function(f)
                 if (file.exists(f)) unname(tools::md5sum(f)) else NA_character_,
                 character(1L)))
  } else data.table()
  ## Versao de TODO pacote carregado, nao so a do data.table: um resultado que
  ## muda com a versao do arrow tem de ser rastreavel ate ela.
  ns <- loadedNamespaces()
  pk <- data.table(pacote = sort(ns),
                   versao = vapply(sort(ns),
                                   function(p) as.character(utils::packageVersion(p)),
                                   character(1L)))
  list(insumos = h, extras = extras, r = R.version.string,
       plataforma = R.version$platform, pacotes = pk,
       semente = semente, threads_data_table = getDTthreads(),
       locale = Sys.getlocale("LC_COLLATE"),
       hora = format(Sys.time(), tz = "UTC", usetz = TRUE))
}

## ---- Bloco B. Diagnostico de granularidade ----------------------------------

ler_rais <- function(caminho, nj_publicas,
                     colunas = c("cnpj_estab", "cbo", "natureza_juridica", "municipio"),
                     corrigir_chaves = FALSE, log = novo_log()) {
  ds <- arrow::open_dataset(caminho)
  falta <- setdiff(colunas, names(ds))
  if (length(falta)) {
    stop(sprintf("[ESQUEMA] %s: faltam %s.\n  Encontradas: %s",
                 caminho, paste(falta, collapse = ", "),
                 paste(names(ds), collapse = ", ")), call. = FALSE)
  }
  d <- ds |>
    dplyr::filter(natureza_juridica %in% nj_publicas) |>
    dplyr::select(dplyr::all_of(colunas)) |>
    dplyr::collect()
  setDT(d)                                   # setDT: sem a copia de as.data.table
  exigir_nao_vazio(d, sprintf("RAIS publica em %s", caminho))
  ## As DUAS chaves com zero a esquerda sao verificadas. O texto anterior so conferia
  ## cnpj_estab, e cbo entrava sem tipo -- a armadilha 0101 -> 1010 continuava viva.
  exigir_chave_texto(d, "cnpj_estab", 14L, "rais", corrigir_chaves, log)
  exigir_chave_texto(d, "cbo", 6L, "rais", corrigir_chaves, log)
  ## municipio e' o estrato do M1 (CNPJ unico contra multi-CNPJ) e tambem tem
  ## zero a esquerda: o codigo IBGE 3500000 lido como numero ainda cabe em
  ## integer, mas os do Norte perdem o alinhamento na juncao com CNES/INEP.
  if ("municipio" %in% colunas) {
    exigir_chave_texto(d, "municipio", 7L, "rais", corrigir_chaves, log)
  }
  registrar(log, "blocoB: leitura da RAIS publica", "vinculos", nrow(d), nrow(d), "igual")
  d[]
}

anexar_esfera <- function(rais, universo, log) {
  exigir_colunas(universo, c("cnpj_estab", "esfera"), "universo")
  u <- unique(universo[, .(cnpj_estab, esfera)])
  ## unique() sobre as duas colunas: se um CNPJ aparece com duas esferas, as
  ## duas linhas sobrevivem e a checagem de chave abaixo acusa.
  exigir_chave_unica(u, "cnpj_estab", "universo")
  n0 <- nrow(rais)
  rais[, cnpj_raiz := substr(cnpj_estab, 1L, 8L)]
  rais[u, on = "cnpj_estab", esfera := i.esfera]
  sem <- rais[is.na(esfera), .N]
  rais[is.na(esfera), esfera := "nao_classificada"]     # categoria, nunca descarte
  registrar(log, "blocoB: juncao com o universo", "vinculos", n0, nrow(rais), "igual")
  registrar(log, "blocoB: vinculos sem esfera no universo", "vinculos", n0, n0 - sem, "reduz")
  list(rais = rais[], n_sem_esfera = sem, u = u)
}

diagnostico_granularidade <- function(rais, log) {
  exigir_colunas(rais, c("cnpj_estab", "cnpj_raiz", "esfera"), "rais")
  ## A esfera e' atributo do ESTABELECIMENTO. Agrupar por (esfera, raiz) parte
  ## a raiz heterogenea em duas e conta a mesma raiz duas vezes; a mediana de
  ## estabelecimentos por raiz cai e prop_raiz_unica sobe. Conta-se por raiz
  ## primeiro; a esfera e' atribuida a raiz depois, por massa de vinculos.
  por_raiz <- rais[, .(n_estab = uniqueN(cnpj_estab), n_vinc = .N), by = cnpj_raiz]
  esf <- rais[, .N, by = .(cnpj_raiz, esfera)
              ][order(cnpj_raiz, -N, esfera)][, .SD[1L], by = cnpj_raiz]
  por_raiz[esf, on = "cnpj_raiz", esfera := i.esfera]
  stopifnot(!anyNA(por_raiz$esfera))
  multi <- rais[, .(n_esferas = uniqueN(esfera)), by = cnpj_raiz][n_esferas > 1L]
  resumo <- por_raiz[, .(n_raizes = .N,
                         mediana_estab = as.numeric(median(n_estab)),
                         prop_raiz_unica = mean(n_estab == 1L),
                         n_vinc = sum(n_vinc)), keyby = esfera]
  ## Conservacao: a soma das raizes por esfera tem de dar o total de raizes.
  ## E' este registro que pega a dupla contagem.
  registrar(log, "blocoB: raizes conservadas", "raizes",
            uniqueN(rais$cnpj_raiz), sum(resumo$n_raizes), "igual")
  registrar(log, "blocoB: vinculos conservados", "vinculos",
            nrow(rais), sum(resumo$n_vinc), "igual")
  list(resumo = resumo[], por_raiz = por_raiz[], raizes_multiesfera = multi[])
}

## ---- Bloco C. Universo de CNPJs publicos ------------------------------------

ESFERAS <- c("federal", "estadual", "municipal", "outra")

## Mapa de natureza juridica para esfera. NAO vem embutido de proposito: a
## tabela de naturezas juridicas muda entre versoes, e chutar um codigo aqui
## produziria uma esfera errada em silencio. O arquivo tem duas colunas,
## natureza_juridica (4 digitos, texto) e esfera. Conferir no Concla antes de
## rodar, como o proprio roteiro manda.
ler_mapa_nj <- function(caminho) {
  m <- fread(caminho, encoding = "UTF-8",
             colClasses = list(character = c("natureza_juridica", "esfera")))
  exigir_colunas(m, c("natureza_juridica", "esfera"), "mapa_nj")
  exigir_nao_vazio(m, "mapa_nj")
  exigir_chave_texto(m, "natureza_juridica", 4L, "mapa_nj")
  exigir_chave_unica(m, "natureza_juridica", "mapa_nj")
  fora <- setdiff(unique(m$esfera), ESFERAS)
  if (length(fora)) {
    stop(sprintf("[MAPA_NJ] esfera fora do dominio {%s}: %s",
                 paste(ESFERAS, collapse = ", "), paste(fora, collapse = ", ")),
         call. = FALSE)
  }
  m[]
}

## Lista do Atlas do Estado Brasileiro. So precisa do CNPJ; o que mais vier e'
## ignorado de forma declarada.
ler_universo_atlas <- function(caminho, coluna = "cnpj_estab") {
  a <- fread(caminho, encoding = "UTF-8", colClasses = list(character = coluna))
  exigir_colunas(a, coluna, "atlas")
  exigir_nao_vazio(a, "atlas")
  setnames(a, coluna, "cnpj_estab")
  exigir_chave_texto(a, "cnpj_estab", 14L, "atlas")
  unique(a[, .(cnpj_estab)])[]
}

## Reconstrucao independente, a partir das naturezas juridicas publicas da
## propria RAIS. Um estabelecimento com duas naturezas juridicas no mesmo ano e'
## inconsistencia do registro: resolvida pela de maior massa de vinculos, com o
## caso reportado em vez de escondido.
reconstruir_universo <- function(rais, mapa_nj, log) {
  exigir_colunas(rais, c("cnpj_estab", "natureza_juridica"), "rais")
  tem_mun <- "municipio" %chin% names(rais)
  cont <- if (tem_mun) rais[, .N, by = .(cnpj_estab, natureza_juridica, municipio)]
          else         rais[, .N, by = .(cnpj_estab, natureza_juridica)]
  ambiguos <- cont[, .(n = uniqueN(natureza_juridica)), by = cnpj_estab][n > 1L]
  nj <- cont[order(cnpj_estab, -N, natureza_juridica)][, .SD[1L], by = cnpj_estab]
  ## merge() e nao nj[mapa_nj]: com i como simbolo unico, data.table procura o
  ## nome no escopo do CHAMADOR e nao enxerga o parametro da funcao.
  cols <- c("cnpj_estab", "natureza_juridica", if (tem_mun) "municipio")
  u <- merge(nj[, ..cols], mapa_nj, by = "natureza_juridica")
  u <- u[, c(cols, "esfera"), with = FALSE]
  mun_invalidos <- data.table()
  if (tem_mun) {
    u[, uf := uf_do_municipio(municipio)]
    ## UF em NA significa codigo IBGE que nao existe. Silencioso, isso viraria
    ## uma coluna de UF vazia na entrega; declarado, aponta o arquivo errado.
    mun_invalidos <- u[is.na(uf), .N, keyby = municipio]
    registrar(log, "blocoC: municipios com UF reconhecida", "cnpj",
              nrow(u), u[!is.na(uf), .N], "reduz")
  }
  registrar(log, "blocoC: estabelecimentos na RAIS", "cnpj",
            uniqueN(rais$cnpj_estab), nrow(u), "reduz")
  exigir_nao_vazio(u, "universo reconstruido")
  exigir_chave_unica(u, "cnpj_estab", "universo reconstruido")
  list(universo = u[], ambiguos = ambiguos[], municipios_invalidos = mun_invalidos,
       nj_sem_mapa = nj[!natureza_juridica %chin% mapa_nj$natureza_juridica,
                        .N, keyby = natureza_juridica])
}

## As divergencias entre as duas listas sao informacao, nao ruido: elas marcam
## onde a definicao de orgao publico e' ambigua. Nenhum lado e' descartado.
comparar_universos <- function(atlas, reconstruido, log) {
  a <- copy(atlas)[, no_atlas := TRUE]
  r <- copy(reconstruido)[, no_reconstrucao := TRUE]
  u <- merge(a, r, by = "cnpj_estab", all = TRUE)
  u[is.na(no_atlas), no_atlas := FALSE]
  u[is.na(no_reconstrucao), no_reconstrucao := FALSE]
  u[, origem := fcase(no_atlas & no_reconstrucao, "ambos",
                      no_atlas,                   "so_atlas",
                      default =                   "so_reconstrucao")]
  ## CNPJ so do Atlas nao tem esfera derivada: vira categoria, nao sai da base.
  u[is.na(esfera), esfera := "nao_classificada"]
  u[, c("no_atlas", "no_reconstrucao") := NULL]
  registrar(log, "blocoC: uniao dos dois universos", "cnpj",
            nrow(a), nrow(u), "aumenta")
  registrar(log, "blocoC: presentes nas duas listas", "cnpj",
            nrow(u), u[origem == "ambos", .N], "reduz")
  exigir_chave_unica(u, "cnpj_estab", "universo")
  list(universo = u[], resumo = u[, .N, keyby = .(origem, esfera)])
}

## ---- Bloco D. Enriquecimento com a base de CNPJ da Receita Federal ----------

COLS_RFB <- c("cnpj_estab", "razao_social", "nome_fantasia", "cnae_principal",
              "cnae_secundarios", "natureza_juridica", "situacao_cadastral")

ler_receita <- function(caminho, colunas = COLS_RFB) {
  chr <- intersect(c("cnpj_estab", "cnae_principal", "cnae_secundarios",
                     "natureza_juridica", "situacao_cadastral"), colunas)
  d <- fread(caminho, encoding = "UTF-8", na.strings = c("NA", ""),
             colClasses = stats::setNames(list(chr), "character"))
  exigir_colunas(d, colunas, "receita")
  exigir_nao_vazio(d, "receita")
  exigir_chave_texto(d, "cnpj_estab", 14L, "receita")
  ## CNAE de 7 digitos, tambem com zero a esquerda em algumas divisoes.
  if ("cnae_principal" %in% colunas) {
    exigir_chave_texto(d, "cnae_principal", 7L, "receita")
  }
  exigir_chave_unica(d, "cnpj_estab", "receita")
  d[, ..colunas][]
}

## Left join: o CNPJ sem cadastro na Receita continua na base, com as colunas
## em NA e a perda declarada. A cobertura entra no relatorio porque o passo 3
## da cascata depende dela.
enriquecer_universo <- function(universo, rfb, log) {
  n0 <- nrow(universo)
  u <- merge(universo, rfb, by = "cnpj_estab", all.x = TRUE, suffixes = c("", "_rfb"))
  registrar(log, "blocoD: juncao com a Receita", "cnpj", n0, nrow(u), "igual")
  registrar(log, "blocoD: com cadastro na Receita", "cnpj",
            nrow(u), u[!is.na(razao_social), .N], "reduz")
  exigir_chave_unica(u, "cnpj_estab", "universo enriquecido")
  ## A natureza juridica chega por duas vias: a da RAIS, que definiu a esfera no
  ## Bloco C, e a do cadastro da Receita. Divergir entre elas nao e' ruido -- e'
  ## exatamente onde a definicao de orgao publico e' ambigua, o que o roteiro
  ## manda documentar. Reportada, nunca resolvida em silencio.
  divergencias_nj <- data.table()
  if (all(c("natureza_juridica", "natureza_juridica_rfb") %chin% names(u))) {
    divergencias_nj <- u[!is.na(natureza_juridica_rfb) &
                           natureza_juridica != natureza_juridica_rfb,
                         .N, keyby = .(natureza_juridica, natureza_juridica_rfb)]
    registrar(log, "blocoD: natureza juridica concordante entre RAIS e Receita", "cnpj",
              u[!is.na(natureza_juridica_rfb), .N],
              u[!is.na(natureza_juridica_rfb) &
                  natureza_juridica == natureza_juridica_rfb, .N], "reduz")
  }
  list(universo = u[], divergencias_nj = divergencias_nj)
}

## ---- Bloco E. Dicionario de CBO para funcao de governo ----------------------

TIPOS_CBO <- c("marcadora", "transversal", "indefinida")

ler_dicionario <- function(caminho) {
  ## encoding explicito: "educacao" lido em latin1 e "educacao" lido em UTF-8
  ## sao chaves diferentes, e o F1 da funcao cai a zero sem nenhuma mensagem.
  dic <- fread(caminho, encoding = "UTF-8", na.strings = c("NA", ""),
               colClasses = list(character = "cbo_familia"))
  exigir_colunas(dic, c("cbo_familia", "descricao", "funcao_mog", "tipo",
                        "revisor", "data"), "dicionario")
  for (cc in c("funcao_mog", "tipo", "revisor")) {
    if (!is.character(dic[[cc]])) set(dic, j = cc, value = as.character(dic[[cc]]))
  }
  exigir_nao_vazio(dic, "dicionario")
  exigir_chave_texto(dic, "cbo_familia", 4L, "dic")
  exigir_chave_unica(dic, "cbo_familia", "dic")
  ## Dominio fechado: "Marcadora" ou "marcadoras" sairia calado do numerador.
  fora <- setdiff(unique(dic$tipo), TIPOS_CBO)
  if (length(fora)) {
    stop(sprintf("[DICIONARIO] tipo fora do dominio {%s}: %s",
                 paste(TIPOS_CBO, collapse = ", "), paste(fora, collapse = ", ")),
         call. = FALSE)
  }
  ## Marcadora exige funcao; transversal e indefinida exigem funcao ausente.
  m <- dic[tipo == "marcadora" & is.na(funcao_mog), cbo_familia]
  if (length(m)) stop(sprintf("[DICIONARIO] %d familia(s) marcadora(s) sem funcao_mog: %s",
                              length(m), paste(utils::head(m, 5L), collapse = ", ")), call. = FALSE)
  t2 <- dic[tipo != "marcadora" & !is.na(funcao_mog), cbo_familia]
  if (length(t2)) stop(sprintf("[DICIONARIO] %d familia(s) nao marcadora(s) com funcao_mog: %s",
                               length(t2), paste(utils::head(t2, 5L), collapse = ", ")), call. = FALSE)
  ## Proveniencia da revisao manual: exigida pelo Bloco E.
  s <- dic[is.na(revisor) | !nzchar(revisor) | is.na(data), cbo_familia]
  if (length(s)) stop(sprintf("[DICIONARIO] %d familia(s) sem revisor ou data: %s",
                              length(s), paste(utils::head(s, 5L), collapse = ", ")), call. = FALSE)
  dic[]
}

cobertura_dicionario <- function(rais, dic, limiar = 0.90, log = novo_log()) {
  exigir_colunas(rais, "cbo", "rais")
  rais[, cbo_familia := substr(cbo, 1L, 4L)]
  ## substr("") devolve "" e nao NA: sem nzchar, a familia vazia entra na massa.
  massa <- rais[!is.na(cbo_familia) & nzchar(cbo_familia), .N, by = cbo_familia
                ][order(-N, cbo_familia)]   # desempate por chave: ordem total
  exigir_nao_vazio(massa, "massa de familias de CBO")
  massa[, acum := cumsum(N) / sum(N)]
  massa[, acum_ant := shift(acum, fill = 0)]    # inclui a familia que cruza o limiar
  ## Anti-join: massa[!dic]. massa[dic] devolveria as linhas do dicionario e o
  ## criterio de parada passaria com qualquer dicionario, inclusive vazio.
  faltantes <- massa[!dic, on = "cbo_familia"][acum_ant < limiar]
  registrar(log, "blocoE: familias na RAIS", "familias", nrow(massa), nrow(massa), "igual")
  registrar(log, "blocoE: familias cobertas pelo dicionario", "familias",
            nrow(massa), nrow(massa[dic, on = "cbo_familia", nomatch = NULL]), "qualquer")
  if (nrow(faltantes)) {
    stop(sprintf(paste0("[BLOCO E] %d familia(s) sem classificacao dentro dos %.0f%% da massa.\n",
                        "  Maiores pendencias: %s"),
                 nrow(faltantes), 100 * limiar,
                 paste(sprintf("%s (n=%d)", faltantes$cbo_familia[1:min(5L, nrow(faltantes))],
                               faltantes$N[1:min(5L, nrow(faltantes))]), collapse = ", ")),
         call. = FALSE)
  }
  list(massa = massa[], faltantes = faltantes[])
}

## ---- Bloco F. Vetor de composicao -------------------------------------------

composicao <- function(rais, dic, u, log, tol = TOL) {
  exigir_colunas(rais, c("cnpj_estab", "cbo_familia"), "rais")
  rais[dic, on = "cbo_familia", `:=`(tipo = i.tipo, funcao_mog = i.funcao_mog)]
  rais[is.na(tipo), tipo := "indefinida"]
  ## O original calculava .N por tipo e jogava fora. Aqui vira artefato.
  perfil_tipo <- rais[, .N, keyby = tipo]
  n0 <- nrow(rais)
  marc <- rais[tipo == "marcadora"]
  exigir_nao_vazio(marc, "vinculos marcadores")
  registrar(log, "blocoF: filtro de marcadoras", "vinculos", n0, nrow(marc), "reduz")

  comp <- marc[, .N, by = .(cnpj_estab, funcao_mog)]
  comp[, n_marc := sum(N), by = cnpj_estab]
  comp[, p := N / n_marc]
  registrar(log, "blocoF: vinculos marcadores conservados", "vinculos",
            nrow(marc), sum(comp$N), "igual")

  ## Left join: CNPJ fora do universo vira categoria, nao desaparece.
  n1 <- nrow(comp)
  comp <- merge(comp, u, by = "cnpj_estab", all.x = TRUE)
  registrar(log, "blocoF: juncao com o universo", "pares cnpj-funcao", n1, nrow(comp), "igual")
  comp[is.na(esfera), esfera := "nao_classificada"]

  perfil_esfera <- comp[, .(N_f = sum(N)), by = .(esfera, funcao_mog)]
  perfil_esfera[, p_bar := N_f / sum(N_f), by = esfera]
  n2 <- nrow(comp)
  comp <- merge(comp, perfil_esfera[, .(esfera, funcao_mog, N_f, p_bar)],
                by = c("esfera", "funcao_mog"), all.x = TRUE)
  registrar(log, "blocoF: juncao com o perfil da esfera", "pares cnpj-funcao",
            n2, nrow(comp), "igual")
  comp[, lq := fifelse(is.na(p_bar) | p_bar <= 0, NA_real_, p / p_bar)]
  ## O quociente locacional classico poe o proprio orgao no denominador. Um
  ## orgao que sozinho domina a esfera -- um ministerio, uma capital -- puxa a
  ## media para si e tem o lq atenuado rumo a 1, que e' o valor "sem
  ## especializacao". Versao deixa-um-de-fora, sem essa contaminacao.
  comp[, T_esf := sum(N), by = esfera]
  comp[, p_bar_loo := fifelse(T_esf - n_marc > 0, (N_f - N) / (T_esf - n_marc), NA_real_)]
  comp[, lq_loo := fifelse(is.na(p_bar_loo) | p_bar_loo <= 0, NA_real_, p / p_bar_loo)]
  comp[, c("T_esf") := NULL]

  ## Desempate deterministico: which.max seguia a ordem das linhas, que o
  ## merge muda. copy(): setorder mutaria o objeto do chamador.
  k <- uniqueN(dic[tipo == "marcadora" & !is.na(funcao_mog), funcao_mog])
  if (k < 1L) stop("[BLOCO F] dicionario sem nenhuma funcao marcadora.", call. = FALSE)
  comp <- setorder(copy(comp), cnpj_estab, -p, funcao_mog)

  conc <- comp[, {
    ## p == 0 nao ocorre com contagem de vinculos, mas ocorre com peso (horas).
    pp <- p[p > 0]
    .(hhi         = sum(p^2),
      entropia    = if (k < 2L) NA_real_ else -sum(pp * log(pp)) / log(k),
      dominante   = funcao_mog[1L],
      p_dominante = p[1L],
      ## Igualdade exata de ponto flutuante quebra assim que a unidade de
      ## contagem deixa de ser inteira -- e o Teste 3 preve trocar vinculos
      ## por horas contratadas. Comparacao com tolerancia.
      empate      = sum(p >= max(p) - tol) > 1L,
      n_marc      = n_marc[1L],
      esfera      = esfera[1L])
  }, by = cnpj_estab]

  verificar_invariantes_composicao(comp, conc, k, tol)
  list(comp = comp[], conc = conc[], k = k, perfil_tipo = perfil_tipo[],
       perfil_esfera = perfil_esfera[])
}

## Invariantes como condicao de parada, nunca como aviso.
verificar_invariantes_composicao <- function(comp, conc, k, tol = TOL) {
  s <- comp[, .(s = sum(p)), by = cnpj_estab]
  if (s[, max(abs(s - 1))] > tol) {
    stop(sprintf("[INVARIANTE] proporcoes nao somam 1 em %d orgao(s); pior desvio %.3g",
                 s[abs(s - 1) > tol, .N], s[, max(abs(s - 1))]), call. = FALSE)
  }
  if (conc[, any(is.na(hhi) | hhi < 1 / k - tol | hhi > 1 + tol)]) {
    stop(sprintf("[INVARIANTE] hhi fora de [1/k, 1] = [%.4f, 1] em %d orgao(s)",
                 1 / k, conc[is.na(hhi) | hhi < 1 / k - tol | hhi > 1 + tol, .N]), call. = FALSE)
  }
  if (k >= 2L && conc[, any(is.na(entropia) | entropia < -tol | entropia > 1 + tol)]) {
    stop(sprintf("[INVARIANTE] entropia normalizada fora de [0, 1] em %d orgao(s)",
                 conc[is.na(entropia) | entropia < -tol | entropia > 1 + tol, .N]), call. = FALSE)
  }
  if (conc[, any(is.na(p_dominante) | p_dominante <= 0 | p_dominante > 1 + tol)]) {
    stop("[INVARIANTE] p_dominante fora de (0, 1].", call. = FALSE)
  }
  if (comp[!is.na(lq), any(lq < 0)]) stop("[INVARIANTE] lq negativo.", call. = FALSE)
  if (anyDuplicated(conc$cnpj_estab)) stop("[INVARIANTE] conc com CNPJ repetido.", call. = FALSE)
  invisible(TRUE)
}

## ---- Bloco G. Cascata de decisao --------------------------------------------

## Funcao, e nao script solto: o Teste 3 precisa reexecuta-la com outros limiares.
classificar <- function(conc, lim_n = 30L, lim_p = 0.60) {
  exigir_colunas(conc, c("cnpj_estab", "n_marc", "p_dominante", "dominante", "empate"),
                 "conc")
  stopifnot(is.numeric(lim_n), length(lim_n) == 1L, !is.na(lim_n), lim_n >= 0,
            is.numeric(lim_p), length(lim_p) == 1L, !is.na(lim_p),
            lim_p >= 0, lim_p <= 1)
  if (anyNA(conc$empate)) stop("[BLOCO G] 'empate' com NA: o Bloco F nao o produz.", call. = FALSE)
  x <- copy(conc)
  ## fcase avalia em ordem estrita e devolve categorias mutuamente exclusivas.
  ## No original, x[empate == TRUE, ] sobrescrevia "sem_massa", e um orgao com
  ## 3 marcadores saia rotulado como "empate": a acuracia por metodo, exigida
  ## no Teste 2, ficava impossivel de ler.
  x[, metodo := fcase(
    is.na(n_marc) | is.na(p_dominante), "sem_informacao",
    n_marc < lim_n,                     "sem_massa",
    p_dominante < lim_p,                "cbo_multifuncional",
    empate,                             "empate",
    default =                           "cbo_dominante")]
  x[, rotulo := fifelse(metodo == "cbo_dominante", dominante, NA_character_)]
  stopifnot(!anyNA(x$metodo))
  setkeyv(x, "cnpj_estab")               # o Teste 3 compara por CNPJ, nao por posicao
  x[]
}

## ---- Teste 1. Validacao de construto no nivel federal -----------------------

avaliar_federal <- function(cls, gabarito, log, esfera_alvo = "federal",
                            perda_max = 0.05) {
  exigir_colunas(cls, c("cnpj_estab", "esfera", "rotulo", "metodo"), "cls")
  exigir_colunas(gabarito, c("cnpj_estab", "verdade"), "gabarito")
  exigir_chave_unica(gabarito, "cnpj_estab", "gabarito")
  ## 'verdade' com NA propaga para mean(verdade == pred) e derrubava adiante com
  ## "sum(mat$N) == nrow(aval) is not TRUE", mensagem que nao diz onde esta o
  ## problema. Um gabarito incompleto e' erro de construcao do gabarito.
  na_g <- gabarito[is.na(verdade) | !nzchar(verdade), cnpj_estab]
  if (length(na_g)) {
    stop(sprintf("[TESTE1] %d linha(s) do gabarito sem 'verdade': %s.\n  Classifique ou retire do gabarito; nao deixe em branco.",
                 length(na_g), paste(utils::head(na_g, 5L), collapse = ", ")), call. = FALSE)
  }
  fed <- cls[esfera == esfera_alvo]
  exigir_nao_vazio(fed, sprintf("cls[esfera == '%s']", esfera_alvo))

  ## merge interno descarta os dois lados sem dizer nada -- e sao justamente os
  ## casos dificeis que faltam no gabarito, o que enviesa a acuracia para cima.
  ## Juncao completa, perda declarada e limite de perda como condicao de parada.
  fed <- copy(fed)[, no_pipeline := TRUE]
  gab <- copy(gabarito)[, no_gabarito := TRUE]
  todos <- merge(fed, gab, by = "cnpj_estab", all = TRUE)
  todos[is.na(no_pipeline), no_pipeline := FALSE]
  todos[is.na(no_gabarito), no_gabarito := FALSE]
  so_pipeline <- todos[no_pipeline & !no_gabarito, .N]
  so_gabarito <- todos[!no_pipeline & no_gabarito, .N]
  aval <- todos[no_pipeline & no_gabarito]
  registrar(log, "teste1: federais avaliaveis", "cnpj", nrow(fed), nrow(aval), "reduz")
  registrar(log, "teste1: no gabarito e fora do pipeline", "cnpj",
            nrow(gab), nrow(gab) - so_gabarito, "reduz")
  perda <- so_pipeline / nrow(fed)
  if (perda > perda_max) {
    stop(sprintf(paste0("[TESTE1] %.1f%% dos CNPJs federais (%d de %d) nao tem gabarito ",
                        "(limite %.1f%%).\n  A acuracia sobre a intersecao seria otimista. ",
                        "Complete o gabarito ou eleve perda_max de forma declarada."),
                 100 * perda, so_pipeline, nrow(fed), 100 * perda_max), call. = FALSE)
  }
  exigir_nao_vazio(aval, "intersecao entre pipeline e gabarito")

  ## Nao rotulado e' resultado, nao ausencia: entra como categoria propria.
  aval[, pred := fifelse(is.na(rotulo), "nao_classificado", rotulo)]
  cobertura <- aval[, mean(!is.na(rotulo))]
  ## niveis derivado dos dados: uma classe esquecida numa constante saia das
  ## metricas em silencio, e o macro-F1 media sobre um universo incompleto.
  niveis <- sort(unique(c(aval$verdade, aval$pred)))
  niveis_funcao <- setdiff(niveis, "nao_classificado")

  ## Matriz quadrada sobre os mesmos niveis nas duas margens, e ATRIBUIDA:
  ## ela e' o artefato publicado que corrige as medidas de rede.
  mat <- CJ(verdade = niveis, pred = niveis)
  mat[aval[, .N, by = .(verdade, pred)], on = .(verdade, pred), N := i.N]
  mat[is.na(N), N := 0L]
  stopifnot(sum(mat$N) == nrow(aval))          # conservacao de massa
  confusao <- dcast(mat, verdade ~ pred, value.var = "N", fill = 0L)

  ## Metricas calculadas aqui: caret devolve byClass como VETOR quando ha duas
  ## classes, e cm$byClass[, c(...)] falha com 'incorrect number of dimensions'.
  met <- rbindlist(lapply(niveis_funcao, function(f) {
    tp <- mat[verdade == f & pred == f, sum(N)]
    fp <- mat[verdade != f & pred == f, sum(N)]
    fn <- mat[verdade == f & pred != f, sum(N)]
    pr <- if (tp + fp > 0) tp / (tp + fp) else NA_real_
    rc <- if (tp + fn > 0) tp / (tp + fn) else NA_real_
    f1 <- if (isTRUE(pr + rc > 0)) 2 * pr * rc / (pr + rc) else
          if (is.na(pr) && is.na(rc)) NA_real_ else 0
    data.table(funcao = f, n = tp + fn, tp = tp, fp = fp, fn = fn,
               precisao = pr, revocacao = rc, f1 = f1)
  }))
  setorder(met, -n, funcao)
  ## Acuracia global, exigida na Secao 5 e ausente do original.
  acuracia <- aval[, mean(verdade == pred)]
  ## Sem na.rm silencioso: as classes sem suporte sao contadas e reportadas.
  sem_suporte <- met[is.na(f1), .N]
  macro_f1 <- if (nrow(met) > sem_suporte) met[!is.na(f1), mean(f1)] else NA_real_
  f1_ponderado <- if (met[, sum(n)] > 0) met[!is.na(f1), sum(f1 * n) / sum(n)] else NA_real_

  out <- list(aval = aval[], met = met[], confusao = confusao[], mat = mat[],
              acuracia = acuracia, macro_f1 = macro_f1, f1_ponderado = f1_ponderado,
              cobertura = cobertura, classes_sem_suporte = sem_suporte,
              perda_sem_gabarito = perda, so_gabarito = so_gabarito,
              acuracia_por_metodo = aval[, .(n = .N, acuracia = mean(verdade == pred)),
                                         keyby = metodo])
  ## O criterio de aceitacao exige que TODO numero publicavel seja recomputado
  ## por caminho independente. Acuracia e macro-F1 sao publicaveis, e a
  ## reconferencia so acontecia se alguem se lembrasse de chamar a funcao a mao.
  ## Agora e' parte do contrato: se os dois caminhos divergirem, nao ha retorno.
  out$reconferencia <- reconferir_avaliacao(out)
  out
}

## ---- Teste 3. Robustez -------------------------------------------------------

robustez_limiares <- function(conc, lim_n = c(15, 30, 50), lim_p = c(0.50, 0.60, 0.70),
                              lim_n_ref = 30L, lim_p_ref = 0.60) {
  grade <- CJ(lim_n = as.numeric(lim_n), lim_p = as.numeric(lim_p))
  ref <- classificar(conc, lim_n_ref, lim_p_ref)[, .(cnpj_estab, ref = rotulo)]
  res <- rbindlist(lapply(seq_len(nrow(grade)), function(i) {
    r <- classificar(conc, grade$lim_n[i], grade$lim_p[i])[, .(cnpj_estab, novo = rotulo)]
    ## Comparar por CHAVE, nunca por posicao, e contar as transicoes de/para NA.
    ## Com na.rm = TRUE sobre um vetor posicional o indicador daria 1,000 sempre:
    ## o limiar decide SE o rotulo sai, nao QUAL sai.
    j <- merge(ref, r, by = "cnpj_estab", all = TRUE)
    stopifnot(nrow(j) == nrow(ref))
    j[, situacao := fcase(is.na(ref) & is.na(novo),  "ambos sem rotulo",
                          is.na(ref) & !is.na(novo), "ganhou",
                          !is.na(ref) & is.na(novo), "perdeu",
                          ref == novo,               "identico",
                          default =                  "trocou")]
    mudou <- c("ganhou", "perdeu", "trocou")
    data.table(lim_n = grade$lim_n[i], lim_p = grade$lim_p[i],
               cobertura = j[, mean(!is.na(novo))],
               instabilidade = j[, mean(situacao %chin% mudou)],
               ganhou = j[situacao == "ganhou", .N],
               perdeu = j[situacao == "perdeu", .N],
               trocou = j[situacao == "trocou", .N],
               identico = j[situacao == "identico", .N])
  }))
  ## Autoverificacao gratuita: no proprio ponto de referencia a instabilidade
  ## tem de ser exatamente zero. Se nao for, a comparacao esta por posicao.
  pr <- res[lim_n == as.numeric(lim_n_ref) & lim_p == as.numeric(lim_p_ref)]
  if (nrow(pr) == 1L && pr$instabilidade != 0) {
    stop(sprintf("[TESTE3] instabilidade %.4f no ponto de referencia; deveria ser 0.",
                 pr$instabilidade), call. = FALSE)
  }
  setorder(res, lim_n, lim_p)
  res[]
}

## ---- Recomputacao por caminho independente ----------------------------------
## Criterio de aceitacao do projeto: nenhum numero publicavel pode depender de
## um unico trajeto de calculo. As funcoes abaixo refazem os indicadores em R
## base -- split/tapply, outro motor -- e confrontam com a saida do data.table.

reconferir_composicao <- function(marc, conc, k, tol = TOL) {
  ## Caminho independente: table() e algebra de matrizes em R base, sem passar
  ## por comp, por merge nem pelo agrupamento do data.table.
  ##
  ## A versao anterior percorria os CNPJs num lapply e montava um data.table por
  ## orgao. Media 1,0 s para 8 mil CNPJs, o que extrapola para cerca de 75 s em
  ## 600 mil -- mais do que o pipeline inteiro, para uma etapa que so confere.
  ## Aqui a aritmetica e' vetorizada sobre a matriz; o motor continua sendo o R
  ## base, entao a independencia do caminho esta preservada.
  tb <- table(marc$cnpj_estab, marc$funcao_mog)
  n_marc <- rowSums(tb)
  if (any(n_marc == 0)) stop("[RECONFERENCIA] orgao sem vinculo marcador.", call. = FALSE)
  p <- tb / n_marc
  ## 0*log(0) = NaN: os zeros nao contribuem para a entropia e sao zerados.
  plogp <- p * log(p); plogp[!is.finite(plogp)] <- 0
  alt <- data.table(
    cnpj_estab  = rownames(tb),
    hhi         = rowSums(p^2),
    entropia    = if (k < 2L) NA_real_ else -rowSums(plogp) / log(k),
    ## do.call(pmax) e' vetorizado; apply(p, 1, max) seria um laco por linha.
    p_dominante = do.call(pmax, as.data.frame(unclass(p))),
    n_marc      = as.numeric(n_marc))
  cmp <- merge(conc[, .(cnpj_estab, hhi, entropia, p_dominante, n_marc)],
               alt, by = "cnpj_estab", suffixes = c("", "_alt"))
  if (nrow(cmp) != nrow(conc)) {
    stop(sprintf("[RECONFERENCIA] %d orgaos em conc, %d no caminho alternativo.",
                 nrow(conc), nrow(cmp)), call. = FALSE)
  }
  d <- data.table(
    indicador = c("hhi", "entropia", "p_dominante", "n_marc"),
    max_dif = c(cmp[, max(abs(hhi - hhi_alt))],
                if (k < 2L) 0 else cmp[, max(abs(entropia - entropia_alt))],
                cmp[, max(abs(p_dominante - p_dominante_alt))],
                cmp[, max(abs(n_marc - n_marc_alt))]))
  ## NA em max_dif nao pode virar "confere = NA": all(NA) e' NA e o if() abaixo
  ## quebraria com "missing value where TRUE/FALSE needed", mensagem do R e nao
  ## do pipeline. Indicador que nao pode ser comparado e' indicador que reprova.
  d[, confere := !is.na(max_dif) & max_dif <= tol]
  if (!all(d$confere)) {
    stop(sprintf("[RECONFERENCIA] indicador divergente entre caminhos:\n%s",
                 paste(sprintf("  - %s: dif. maxima %.3g", d$indicador[!d$confere],
                               d$max_dif[!d$confere]), collapse = "\n")), call. = FALSE)
  }
  d[]
}

reconferir_avaliacao <- function(a, tol = TOL) {
  ## A acuracia sai de mean(verdade == pred); aqui vem do traco da matriz de
  ## confusao. O macro-F1 sai da tabela por funcao; aqui, das margens.
  m <- dcast(a$mat, verdade ~ pred, value.var = "N", fill = 0L)
  cls <- setdiff(names(m), "verdade")
  M <- as.matrix(m[, ..cls]); rownames(M) <- m$verdade
  comuns <- intersect(rownames(M), colnames(M))
  ac_alt <- sum(diag(M[comuns, comuns, drop = FALSE])) / sum(M)
  f1_alt <- vapply(a$met$funcao, function(f) {
    tp <- if (f %in% rownames(M) && f %in% colnames(M)) M[f, f] else 0
    lin <- if (f %in% rownames(M)) sum(M[f, ]) else 0
    col <- if (f %in% colnames(M)) sum(M[, f]) else 0
    if (lin + col > 0) 2 * tp / (lin + col) else NA_real_
  }, numeric(1L))
  d <- data.table(
    indicador = c("acuracia", "macro_f1", "massa"),
    max_dif = c(abs(a$acuracia - ac_alt),
                abs(a$macro_f1 - mean(f1_alt[!is.na(f1_alt)])),
                abs(sum(a$mat$N) - nrow(a$aval))))
  ## NA em max_dif nao pode virar "confere = NA": all(NA) e' NA e o if() abaixo
  ## quebraria com "missing value where TRUE/FALSE needed", mensagem do R e nao
  ## do pipeline. Indicador que nao pode ser comparado e' indicador que reprova.
  d[, confere := !is.na(max_dif) & max_dif <= tol]
  if (!all(d$confere)) {
    stop(sprintf("[RECONFERENCIA] avaliacao divergente:\n%s",
                 paste(sprintf("  - %s: dif. %.3g", d$indicador[!d$confere],
                               d$max_dif[!d$confere]), collapse = "\n")), call. = FALSE)
  }
  d[]
}

## ---- Bloco G2. Passos 3 a 5 da cascata --------------------------------------

## Normalizacao deterministica, sem depender de locale nem de iconv: a mesma
## entrada devolve a mesma saida em qualquer maquina. iconv com //TRANSLIT muda
## de resultado entre plataformas, e o passo 4 nao pode depender disso.
remover_acentos <- function(x) {
  ## Escapes \u e nao literais acentuados: com literais, o resultado passa a
  ## depender da codificacao com que o arquivo foi lido, e chartr chega a falhar
  ## com "'old' is longer than 'new'". Maiusculas entram antes de tolower(),
  ## que em locale nao-UTF-8 nao rebaixa caractere acentuado.
  de <- paste0("\u00e1\u00e0\u00e2\u00e3\u00e4\u00e9\u00e8\u00ea\u00eb",
               "\u00ed\u00ec\u00ee\u00ef\u00f3\u00f2\u00f4\u00f5\u00f6",
               "\u00fa\u00f9\u00fb\u00fc\u00e7\u00f1\u00fd\u00ff",
               "\u00c1\u00c0\u00c2\u00c3\u00c4\u00c9\u00c8\u00ca\u00cb",
               "\u00cd\u00cc\u00ce\u00cf\u00d3\u00d2\u00d4\u00d5\u00d6",
               "\u00da\u00d9\u00db\u00dc\u00c7\u00d1\u00dd")
  para <- paste0("aaaaaeeeeiiiiooooouuuucnyy", "AAAAAEEEEIIIIOOOOOUUUUCNY")
  stopifnot(nchar(de) == nchar(para))
  x <- tolower(chartr(de, para, as.character(x)))
  x
}

## O TEXTO alvo perde tambem a pontuacao; o PADRAO, nao. Passar o padrao por
## esta limpeza apagaria os metacaracteres -- "|", ".", "*" -- e transformaria
## toda expressao regular em literal, sem que nada acusasse.
normalizar_texto <- function(x) {
  x <- remover_acentos(x)
  x <- gsub("[^a-z0-9 ]", " ", x)
  trimws(gsub("[[:space:]]+", " ", x))
}

## Passo 3. Dicionario de CNAE. So entram as classes tematicas especificas:
## a divisao de administracao publica reune saude, educacao e assistencia em
## poucas classes e nao discrimina nada, entao fica de fora por construcao.
ler_dic_cnae <- function(caminho) {
  d <- fread(caminho, encoding = "UTF-8", na.strings = c("NA", ""),
             colClasses = list(character = c("cnae", "funcao_mog")))
  exigir_colunas(d, c("cnae", "funcao_mog", "revisor", "data"), "dic_cnae")
  exigir_nao_vazio(d, "dic_cnae")
  exigir_chave_texto(d, "cnae", 7L, "dic_cnae")
  exigir_chave_unica(d, "cnae", "dic_cnae")
  if (anyNA(d$funcao_mog)) {
    stop("[DIC_CNAE] ha CNAE sem funcao_mog: uma classe sem funcao nao classifica nada.",
         call. = FALSE)
  }
  d[]
}

## Passo 4. Padroes na razao social. A coluna prioridade resolve a sobreposicao
## de padroes de forma declarada: "hospital" e "hospital veterinario" casam a
## mesma cadeia, e sem ordem explicita o resultado dependeria da ordem do CSV.
ler_padroes <- function(caminho) {
  p <- fread(caminho, encoding = "UTF-8", na.strings = c("NA", ""),
             colClasses = list(character = c("padrao", "funcao_mog")))
  exigir_colunas(p, c("padrao", "funcao_mog", "prioridade", "revisor", "data"),
                 "padroes")
  exigir_nao_vazio(p, "padroes")
  if (anyNA(p$funcao_mog) || anyNA(p$prioridade)) {
    stop("[PADROES] ha padrao sem funcao_mog ou sem prioridade.", call. = FALSE)
  }
  ## Um padrao com chave de repeticao -- "{0,3}" -- contem virgula, e num CSV
  ## separado por virgula ele e' partido ao meio se o campo nao vier entre
  ## aspas. O resto da linha desloca as colunas e 'padrao' vira NA. Achado em
  ## dado real: nzchar(NA) devolve TRUE, entao a guarda de padrao vazio, mais
  ## abaixo, nao pegava este caso.
  if (anyNA(p$padrao)) {
    stop(sprintf(paste0("[PADROES] %d padrao(oes) em NA. Causa tipica: o padrao contem ",
                        "virgula (por exemplo '{0,3}') e o campo nao esta entre aspas no CSV."),
                 sum(is.na(p$padrao))), call. = FALSE)
  }
  if (ncol(p) > 5L) {
    stop(sprintf(paste0("[PADROES] o arquivo tem %d colunas e deveria ter 5. ",
                        "Campo com virgula sem aspas desloca as colunas."), ncol(p)),
         call. = FALSE)
  }
  if (anyDuplicated(p$prioridade)) {
    stop(sprintf("[PADROES] prioridade repetida: %s. A ordem tem de ser total.",
                 paste(unique(p$prioridade[duplicated(p$prioridade)]), collapse = ", ")),
         call. = FALSE)
  }
  ## O padrao ja e' gravado normalizado, para casar com a razao social normalizada.
  p[, padrao_norm := remover_acentos(padrao)]   # so acento e caixa
  mau <- p[!nzchar(padrao_norm), padrao]
  if (length(mau)) {
    stop(sprintf("[PADROES] %d padrao(oes) ficam vazios apos normalizacao: %s",
                 length(mau), paste(utils::head(mau, 5L), collapse = ", ")), call. = FALSE)
  }
  ## Regex invalida tem de falhar aqui, e nao no meio da cascata.
  for (i in seq_len(nrow(p))) {
    ok <- tryCatch({ grepl(p$padrao_norm[i], "teste", perl = TRUE); TRUE },
                   error = function(e) FALSE)
    if (!ok) stop(sprintf("[PADROES] expressao regular invalida: %s", p$padrao[i]),
                  call. = FALSE)
  }
  setorder(p, prioridade)[]
}

## Aplica os padroes em ordem de prioridade; o primeiro que casar vence.
casar_padroes <- function(texto, padroes) {
  tn <- normalizar_texto(texto)
  out <- rep(NA_character_, length(tn))
  qual <- rep(NA_character_, length(tn))
  ## grepl so sobre os ainda livres. A versao anterior varria o vetor inteiro a
  ## cada padrao: com 600 mil razoes sociais e 50 padroes, sao 30 milhoes de
  ## avaliacoes de regex, a maioria sobre linhas ja resolvidas.
  livre <- which(!is.na(tn) & nzchar(tn))
  for (i in seq_len(nrow(padroes))) {
    if (!length(livre)) break
    casou <- grepl(padroes$padrao_norm[i], tn[livre], perl = TRUE)
    if (any(casou)) {
      idx <- livre[casou]
      out[idx]  <- padroes$funcao_mog[i]
      qual[idx] <- padroes$padrao[i]
      livre <- livre[!casou]
    }
  }
  list(funcao = out, padrao = qual)
}

## Passo 5. Modelo de linguagem, sobre o residuo. fn_modelo e' injetada: sem
## ela o passo e' pulado de forma declarada, e a suite roda sem chamar API
## nenhuma. A saida do modelo e' DADO, nunca instrucao: e' validada contra a
## taxonomia fechada e qualquer categoria inventada derruba a execucao.
classificar_modelo <- function(alvo, fn_modelo, taxonomia, caminho_bruto = NULL) {
  if (is.null(fn_modelo) || !nrow(alvo)) {
    return(data.table(cnpj_estab = character(0), rotulo_llm = character(0),
                      confianca = numeric(0)))
  }
  res <- fn_modelo(alvo)
  exigir_colunas(res, c("cnpj_estab", "rotulo", "confianca", "resposta_bruta"),
                 "saida do modelo")
  if (!setequal(res$cnpj_estab, alvo$cnpj_estab)) {
    stop(sprintf("[PASSO5] o modelo devolveu %d CNPJs para %d enviados.",
                 uniqueN(res$cnpj_estab), nrow(alvo)), call. = FALSE)
  }
  exigir_chave_unica(res, "cnpj_estab", "saida do modelo")
  permitido <- c(taxonomia, "indeterminado")
  fora <- setdiff(unique(res$rotulo[!is.na(res$rotulo)]), permitido)
  if (length(fora)) {
    stop(sprintf(paste0("[PASSO5] o modelo propos categoria fora da taxonomia: %s.\n",
                        "  A taxonomia e' fechada; o prompt deve oferecer 'indeterminado'."),
                 paste(utils::head(fora, 5L), collapse = ", ")), call. = FALSE)
  }
  if (!is.numeric(res$confianca) || any(res$confianca < 0 | res$confianca > 1, na.rm = TRUE)) {
    stop("[PASSO5] confianca fora de [0, 1].", call. = FALSE)
  }
  ## Resposta bruta gravada em disco, como o roteiro exige.
  if (!is.null(caminho_bruto)) {
    fwrite(res[, .(cnpj_estab, resposta_bruta)], caminho_bruto)
  }
  res[rotulo == "indeterminado", rotulo := NA_character_]
  res[, .(cnpj_estab, rotulo_llm = rotulo, confianca)]
}

## A cascata completa, nos seis passos do roteiro, em ordem estrita.
## Os passos 3 a 5 so alcancam quem nao tem massa: "multifuncional" e' RESULTADO
## da Decisao 1, e nao ausencia de resposta -- forcar um rotulo duro ali
## desfaria a decisao que o documento tomou.
cascata <- function(conc, cadastro = NULL, dic_cnae = NULL, padroes = NULL,
                    fn_modelo = NULL, taxonomia, lim_n = 30L, lim_p = 0.60,
                    conf_min = 0.70, caminho_bruto = NULL, log = novo_log()) {
  stopifnot(is.character(taxonomia), length(taxonomia) > 0L)
  x <- classificar(conc, lim_n, lim_p)              # passos 1 e 2
  x[, `:=`(origem_rotulo = fifelse(metodo == "cbo_dominante", "cbo", NA_character_),
           evidencia = NA_character_, confianca = NA_real_)]
  registrar(log, "cascata: passo 1, composicao dominante", "cnpj",
            nrow(x), x[metodo == "cbo_dominante", .N], "reduz")

  ## which() e nao vetor logico: o projeto ja perdeu um dia com "robustez
  ## comparada por posicao". Um vetor logico casado por posicao dentro de x[...]
  ## fica errado em silencio se alguem inserir um setorder no meio da cascata;
  ## um vetor de indices obtido e usado no mesmo passo nao tem esse risco, e a
  ## intencao fica legivel.
  elegivel <- function(d) d[, which(metodo %chin% c("sem_massa", "sem_informacao") &
                                      is.na(rotulo))]

  if (!is.null(cadastro)) {
    exigir_colunas(cadastro, "cnpj_estab", "cadastro")
    ## cascata() e' API publica: um cadastro com CNPJ repetido multiplicaria as
    ## linhas da base classificada, e o orgao apareceria duas vezes na entrega.
    exigir_chave_unica(cadastro, "cnpj_estab", "cadastro")
    n_antes <- nrow(x)
    x <- merge(x, cadastro, by = "cnpj_estab", all.x = TRUE)
    if (nrow(x) != n_antes) {
      stop(sprintf("[CASCATA] a juncao com o cadastro mudou %d para %d linhas.",
                   n_antes, nrow(x)), call. = FALSE)
    }
    setkeyv(x, "cnpj_estab")
  }

  ## Passo 3. CNAE principal de classe tematica especifica.
  if (!is.null(dic_cnae) && "cnae_principal" %in% names(x)) {
    x[dic_cnae, on = c(cnae_principal = "cnae"), funcao_cnae := i.funcao_mog]
    alvo <- intersect(elegivel(x), which(!is.na(x$funcao_cnae)))
    if (length(alvo)) {
      x[alvo, `:=`(rotulo = funcao_cnae, metodo = "cnae", origem_rotulo = "cnae",
                   evidencia = cnae_principal)]
    }
    registrar(log, "cascata: passo 3, CNAE", "cnpj", nrow(x), length(alvo), "reduz")
    x[, funcao_cnae := NULL]
  }

  ## Passo 4. Padrao textual na razao social.
  if (!is.null(padroes) && "razao_social" %in% names(x)) {
    idx <- elegivel(x)
    if (length(idx)) {
      m <- casar_padroes(x$razao_social[idx], padroes)
      hit <- idx[!is.na(m$funcao)]
      set(x, hit, "rotulo", m$funcao[!is.na(m$funcao)])
      set(x, hit, "metodo", "razao_social")
      set(x, hit, "origem_rotulo", "razao_social")
      set(x, hit, "evidencia", m$padrao[!is.na(m$funcao)])
      registrar(log, "cascata: passo 4, razao social", "cnpj", nrow(x), length(hit), "reduz")
    }
  }

  ## Passo 5. Modelo de linguagem sobre o residuo.
  alvo <- x[elegivel(x)]
  if (!is.null(fn_modelo) && nrow(alvo)) {
    r <- classificar_modelo(alvo, fn_modelo, taxonomia, caminho_bruto)
    x[r, on = "cnpj_estab", `:=`(rotulo_llm = i.rotulo_llm, conf_llm = i.confianca)]
    aceito <- intersect(elegivel(x),
                        which(!is.na(x$rotulo_llm) & !is.na(x$conf_llm) &
                                x$conf_llm >= conf_min))
    if (length(aceito)) {
      x[aceito, `:=`(rotulo = rotulo_llm, metodo = "modelo", origem_rotulo = "modelo",
                     confianca = conf_llm)]
    }
    registrar(log, "cascata: passo 5, modelo", "cnpj", nrow(x), length(aceito), "reduz")
    x[, c("rotulo_llm", "conf_llm") := NULL]
  }

  ## Passo 6. Resto.
  resto <- elegivel(x)
  if (length(resto)) x[resto, metodo := "indeterminado"]

  ## Invariantes de saida: rotulo dentro da taxonomia e metodo sempre presente.
  fora <- setdiff(unique(x$rotulo[!is.na(x$rotulo)]), taxonomia)
  if (length(fora)) {
    stop(sprintf("[CASCATA] rotulo fora da taxonomia: %s",
                 paste(utils::head(fora, 5L), collapse = ", ")), call. = FALSE)
  }
  if (anyNA(x$metodo)) stop("[CASCATA] linha sem metodo.", call. = FALSE)
  if (x[!is.na(rotulo) & metodo %chin% c("sem_massa", "sem_informacao",
                                         "cbo_multifuncional", "empate",
                                         "indeterminado"), .N] > 0L) {
    stop("[CASCATA] rotulo emitido por metodo que nao rotula.", call. = FALSE)
  }
  registrar(log, "cascata: rotulados ao final", "cnpj", nrow(x), x[!is.na(rotulo), .N], "reduz")
  setkeyv(x, "cnpj_estab")
  x[]
}

## ---- Orquestracao: a classificacao setorial de ponta a ponta ----------------

## Roda os Blocos B a G na ordem, com auditoria e proveniencia. Todo caminho de
## arquivo e' argumento; a funcao nao le variavel global nenhuma.
executar_classificacao <- function(caminho_rais, nj_publicas, caminho_mapa_nj,
                                   caminho_atlas, caminho_dicionario,
                                   caminho_receita = NULL, caminho_dic_cnae = NULL,
                                   caminho_padroes = NULL, fn_modelo = NULL,
                                   lim_n = 30L, lim_p = 0.60, limiar_cobertura = 0.90,
                                   corrigir_chaves = FALSE, caminho_bruto = NULL,
                                   semente = 42L) {
  log <- novo_log()
  set.seed(semente)

  ## Bloco B, primeira parte: leitura e tipagem.
  rais <- ler_rais(caminho_rais, nj_publicas, corrigir_chaves = corrigir_chaves, log = log)

  ## Bloco C: universo, pelas duas vias, com as divergencias reportadas.
  mapa_nj <- ler_mapa_nj(caminho_mapa_nj)
  rec <- reconstruir_universo(rais, mapa_nj, log)
  atlas <- ler_universo_atlas(caminho_atlas)
  uni <- comparar_universos(atlas, rec$universo, log)
  universo <- uni$universo

  ## Bloco D: enriquecimento, se houver arquivo da Receita.
  cadastro <- NULL; enr <- NULL
  if (!is.null(caminho_receita)) {
    enr <- enriquecer_universo(universo, ler_receita(caminho_receita), log)
    universo <- enr$universo
    cadastro <- universo[, intersect(c("cnpj_estab", "razao_social", "cnae_principal"),
                                     names(universo)), with = FALSE]
  }

  ## Bloco B, segunda parte: esfera e granularidade.
  ae <- anexar_esfera(rais, universo, log)
  diag <- diagnostico_granularidade(ae$rais, log)

  ## Bloco E: dicionario e cobertura.
  dic <- ler_dicionario(caminho_dicionario)
  cob <- cobertura_dicionario(ae$rais, dic, limiar_cobertura, log)

  ## Bloco F: composicao.
  cp <- composicao(ae$rais, dic, ae$u, log)
  taxonomia <- sort(unique(dic[tipo == "marcadora" & !is.na(funcao_mog), funcao_mog]))

  ## Bloco G: cascata completa.
  cls <- cascata(cp$conc, cadastro = cadastro,
                 dic_cnae = if (!is.null(caminho_dic_cnae)) ler_dic_cnae(caminho_dic_cnae),
                 padroes  = if (!is.null(caminho_padroes))  ler_padroes(caminho_padroes),
                 fn_modelo = fn_modelo, taxonomia = taxonomia,
                 lim_n = lim_n, lim_p = lim_p, caminho_bruto = caminho_bruto, log = log)

  ## Bloco H: recomputacao por caminho independente.
  rec_comp <- reconferir_composicao(ae$rais[tipo == "marcadora"], cp$conc, cp$k)

  validar_log(log)
  ## Todo diagnostico calculado e' devolvido. A versao anterior computava
  ## perfil_tipo, perfil_esfera, raizes_multiesfera, ambiguos e nj_sem_mapa e
  ## descartava os cinco no retorno -- a mesma falha que o roteiro condena
  ## quando diz "registrar antes de filtrar" e "as divergencias sao informacao".
  list(universo = universo, diagnostico = diag, cobertura = cob,
       composicao = cp$comp, concentracao = cp$conc, classificacao = cls,
       taxonomia = taxonomia, reconferencia = rec_comp,
       divergencias_universo = uni$resumo,
       perfil_tipo = cp$perfil_tipo, perfil_esfera = cp$perfil_esfera,
       raizes_multiesfera = diag$raizes_multiesfera,
       nj_ambiguas = rec$ambiguos, nj_sem_mapa = rec$nj_sem_mapa,
       municipios_invalidos = rec$municipios_invalidos,
       divergencias_nj = if (!is.null(enr)) enr$divergencias_nj else data.table(),
       auditoria = relatorio(log),
       proveniencia = proveniencia(
         Filter(Negate(is.null), c(caminho_mapa_nj, caminho_atlas, caminho_dicionario,
                                   caminho_receita, caminho_dic_cnae, caminho_padroes)),
         semente = semente, extras = list(k = cp$k, lim_n = lim_n, lim_p = lim_p)))
}

## ---- Entregas: os arquivos que o roteiro promete ----------------------------

## Codigo de UF a partir do codigo IBGE de municipio (7 digitos; os 2 primeiros
## sao a UF). Tabela estavel desde 1988, com a criacao do Tocantins.
UF_IBGE <- c("11" = "RO", "12" = "AC", "13" = "AM", "14" = "RR", "15" = "PA",
             "16" = "AP", "17" = "TO", "21" = "MA", "22" = "PI", "23" = "CE",
             "24" = "RN", "25" = "PB", "26" = "PE", "27" = "AL", "28" = "SE",
             "29" = "BA", "31" = "MG", "32" = "ES", "33" = "RJ", "35" = "SP",
             "41" = "PR", "42" = "SC", "43" = "RS", "50" = "MS", "51" = "MT",
             "52" = "GO", "53" = "DF")

uf_do_municipio <- function(municipio) {
  x <- unname(UF_IBGE[substr(as.character(municipio), 1L, 2L)])
  ## Codigo desconhecido vira NA declarado, e nao UF errada.
  x
}

## Grava as entregas da Secao 1. Cada arquivo sai com o nome que o roteiro
## anuncia; nenhum e' inventado a partir de nada.
escrever_entregas <- function(r, dir_saida, formato = c("csv", "parquet")) {
  formato <- match.arg(formato, several.ok = TRUE)
  dir.create(dir_saida, showWarnings = FALSE, recursive = TRUE)
  cam <- function(f) file.path(dir_saida, f)
  gravar <- function(d, base) {
    if ("csv" %chin% formato) fwrite(d, cam(paste0(base, ".csv")))
    if ("parquet" %chin% formato) arrow::write_parquet(d, cam(paste0(base, ".parquet")))
  }

  ## 1. Universo de CNPJs publicos, com a origem de cada registro.
  cols <- intersect(c("cnpj_estab", "esfera", "uf", "municipio",
                      "natureza_juridica", "origem"), names(r$universo))
  uni <- r$universo[, ..cols]
  setorder(uni, cnpj_estab)
  gravar(uni, "universo_cnpj_publico")

  ## 2. Base classificada: uma linha por CNPJ.
  cb <- intersect(c("cnpj_estab", "esfera", "uf", "municipio", "rotulo", "metodo",
                    "origem_rotulo", "evidencia", "confianca", "dominante",
                    "p_dominante", "n_marc", "hhi", "entropia", "empate"),
                  names(r$classificacao))
  base_cls <- copy(r$classificacao)[, ..cb]
  if (all(c("uf", "municipio") %chin% names(r$universo))) {
    base_cls[r$universo, on = "cnpj_estab", `:=`(uf = i.uf, municipio = i.municipio)]
  }
  setorder(base_cls, cnpj_estab)
  gravar(base_cls, "base_classificada")

  ## 3. Vetor de composicao: uma linha por CNPJ e funcao.
  cc <- intersect(c("cnpj_estab", "esfera", "funcao_mog", "N", "n_marc", "p",
                    "p_bar", "lq", "lq_loo"), names(r$composicao))
  comp <- r$composicao[, ..cc]
  setorder(comp, cnpj_estab, -p, funcao_mog)
  gravar(comp, "composicao_tematica")

  ## 4. Log de auditoria e proveniencia: sem eles a base nao e' publicavel.
  ## fwrite sobre tabela sem colunas grava um arquivo vazio E avisa. Arquivo
  ## vazio na entrega e' pior que um que declara a ausencia: quem o receber nao
  ## distingue "nao havia insumo" de "a gravacao falhou".
  gravar_csv <- function(d, nome, vazio) {
    if (!nrow(d) || !length(names(d))) d <- vazio
    fwrite(d, cam(nome))
  }
  pv <- r$proveniencia
  gravar_csv(r$auditoria, "log_auditoria.csv",
             data.table(passo = "(nenhum passo auditado)"))
  gravar_csv(pv$insumos, "proveniencia_insumos.csv",
             data.table(arquivo = "(nenhum insumo declarado)"))
  gravar_csv(pv$pacotes, "proveniencia_pacotes.csv",
             data.table(pacote = "(nenhum pacote registrado)"))

  ## 5. Relatorio de validacao, em Markdown com tabelas.
  md <- c(
    "# Relatório de validação", "",
    sprintf("Gerado em %s. Semente %s. %s.", pv$hora, pv$semente, pv$r), "",
    "## Cobertura da classificação", "",
    "| método | n | rotulados |", "|---|---|---|",
    r$classificacao[, sprintf("| %s | %d | %d |", metodo, .N, sum(!is.na(rotulo))),
                    keyby = metodo]$V1, "",
    "## Composição temática dos rotulados", "",
    "| função | n |", "|---|---|",
    r$classificacao[!is.na(rotulo), sprintf("| %s | %d |", rotulo, .N), keyby = rotulo]$V1, "",
    "## Recomputação por caminho independente", "",
    "| indicador | diferença máxima | confere |", "|---|---|---|",
    r$reconferencia[, sprintf("| %s | %.3g | %s |", indicador, max_dif, confere)], "",
    "## Auditoria das junções", "",
    "| passo | unidade | antes | depois | sinal declarado | conforme |",
    "|---|---|---|---|---|---|",
    ## Sem separador de milhar: prettyNum avisa quando big.mark colide com o
    ## decimal.mark do locale, e um aviso dentro da escrita de uma entrega e'
    ## ruido que mascara avisos de verdade. Contagem inteira dispensa separador.
    r$auditoria[, sprintf("| %s | %s | %s | %s | %s | %s |", passo, unidade,
                          format(antes, scientific = FALSE, trim = TRUE),
                          format(depois, scientific = FALSE, trim = TRUE),
                          sinal_declarado, conforme)], "",
    "## Proveniência dos insumos", "",
    "| arquivo | bytes | md5 |", "|---|---|---|",
    ## insumos vazio e' possivel quando escrever_entregas() recebe um resultado
    ## montado a mao; sem a guarda, basename(arquivo) erra por coluna ausente.
    if (nrow(pv$insumos)) {
      pv$insumos[, sprintf("| %s | %s | %s |", basename(arquivo), bytes, md5)]
    } else "| (nenhum insumo declarado) | | |", "",
    "## O que este relatório NÃO estabelece", "",
    "A verificação usou a estrutura dos próprios dados de entrada. Desempenho",
    "contra a realidade só o padrão-ouro do Teste 2 estabelece, e a matriz de",
    "confusão que ele produz tem de acompanhar esta base.")
  ## Conexao BINARIA + enc2utf8 + useBytes: garante bytes UTF-8 em disco em
  ## qualquer locale. Com file(encoding = "UTF-8") sobre string ja marcada como
  ## UTF-8, R converte duas vezes e TRUNCA a linha no primeiro acento -- o
  ## relatorio sai mutilado sem que nada acuse.
  con <- file(cam("relatorio_validacao.md"), open = "wb")
  writeLines(enc2utf8(md), con, useBytes = TRUE)
  close(con)

  entregues <- list.files(dir_saida)
  message(sprintf("[ENTREGAS] %d arquivos em %s: %s",
                  length(entregues), dir_saida, paste(entregues, collapse = ", ")))
  invisible(normalizePath(file.path(dir_saida, entregues)))
}

## ---- Teste 3, segundo eixo: composicao das marcadoras -----------------------

## O Teste 3 do roteiro varia CINCO escolhas: nivel da CBO, composicao das
## marcadoras, unidade de contagem, recorte temporal e limiares. Apenas os
## limiares estavam implementados (robustez_limiares). Dos outros quatro, so a
## composicao das marcadoras e' viavel com o contrato de dados atual:
##
##   nivel da CBO       exige um dicionario de 6 digitos, que nao existe;
##   unidade de contagem exige a coluna de horas contratadas na leitura;
##   recorte temporal    exige as datas de admissao e desligamento.
##
## Nenhum dos tres e' "difícil": os tres exigem um insumo que o pipeline hoje
## nao le. Declarar isso e' melhor do que simular a variacao sobre dados que
## nao a suportam.
##
## Reexecuta a composicao sem um conjunto declarado de familias marcadoras --
## tipicamente os tecnicos de nivel medio -- e mede quanto o rotulo se mexe.
## Recebe copias: nao toca no objeto do chamador.
robustez_marcadoras <- function(rais, dic, u, familias_fora,
                                lim_n = 30L, lim_p = 0.60) {
  stopifnot(is.character(familias_fora), length(familias_fora) > 0L)
  fora <- setdiff(familias_fora, dic$cbo_familia)
  if (length(fora)) {
    stop(sprintf("[ROBUSTEZ] familia(s) ausente(s) do dicionario: %s",
                 paste(utils::head(fora, 5L), collapse = ", ")), call. = FALSE)
  }
  nao_marc <- dic[cbo_familia %chin% familias_fora & tipo != "marcadora", cbo_familia]
  if (length(nao_marc)) {
    stop(sprintf("[ROBUSTEZ] familia(s) que nao sao marcadoras: %s. Retirar do denominador o que nunca esteve nele nao mede nada.",
                 paste(utils::head(nao_marc, 5L), collapse = ", ")), call. = FALSE)
  }
  ref <- classificar(composicao(copy(rais), dic, u, novo_log())$conc, lim_n, lim_p)
  dic_alt <- copy(dic)[cbo_familia %chin% familias_fora,
                       `:=`(tipo = "indefinida", funcao_mog = NA_character_)]
  alt <- classificar(composicao(copy(rais), dic_alt, u, novo_log())$conc, lim_n, lim_p)
  j <- merge(ref[, .(cnpj_estab, ref = rotulo)],
             alt[, .(cnpj_estab, novo = rotulo)], by = "cnpj_estab", all = TRUE)
  j[, situacao := fcase(is.na(ref) & is.na(novo),  "ambos sem rotulo",
                        is.na(ref) & !is.na(novo), "ganhou",
                        !is.na(ref) & is.na(novo), "perdeu",
                        ref == novo,               "identico",
                        default =                  "trocou")]
  mudou <- c("ganhou", "perdeu", "trocou")
  list(resumo = data.table(familias_retiradas = length(familias_fora),
                           cobertura_ref = ref[, mean(!is.na(rotulo))],
                           cobertura_alt = alt[, mean(!is.na(rotulo))],
                           instabilidade = j[, mean(situacao %chin% mudou)]),
       transicoes = j[, .N, keyby = situacao], detalhe = j[])
}

## ---- Ambiente: conferir o que esta rodando contra o renv.lock ---------------

## O renv.lock declara as versoes com que o pipeline foi verificado. Sem conferir,
## um resultado que mudou porque o arrow mudou de versao seria atribuido ao
## metodo. Le o lock sem depender do pacote renv: e' um JSON simples, e exigir
## renv instalado so para conferir versoes inverteria o proposito.
ler_lock <- function(caminho = "renv.lock") {
  if (!file.exists(caminho)) {
    stop(sprintf("[AMBIENTE] renv.lock nao encontrado em '%s'.", caminho), call. = FALSE)
  }
  linhas <- readLines(caminho, warn = FALSE)
  txt <- paste(linhas, collapse = "\n")
  pac <- regmatches(txt, gregexpr('"Package"\\s*:\\s*"[^"]+"', txt))[[1]]
  ver <- regmatches(txt, gregexpr('"Version"\\s*:\\s*"[^"]+"', txt))[[1]]
  extrai <- function(x) sub('^[^:]+:\\s*"', "", sub('"$', "", x))
  r_ver <- regmatches(txt, regexpr('"R"\\s*:\\s*\\{[^}]*?"Version"\\s*:\\s*"[^"]+"', txt))
  r_ver <- if (length(r_ver)) sub('.*"Version"\\s*:\\s*"', "", sub('"$', "", r_ver)) else NA_character_
  ## A versao do R aparece antes dos pacotes e entra em 'ver'; retirada pela
  ## contagem, nao pelo nome, porque o bloco "R" nao tem "Package".
  if (length(ver) > length(pac)) ver <- utils::tail(ver, length(pac))
  if (!length(pac)) stop("[AMBIENTE] renv.lock sem pacotes declarados.", call. = FALSE)
  list(r = r_ver,
       pacotes = data.table(pacote = extrai(pac), versao_lock = extrai(ver)))
}

## Compara o lock com o que esta carregado. Pacote declarado e ausente e' erro:
## o pipeline nao roda sem ele. Versao diferente e' divergencia declarada --
## interrompe so com estrito = TRUE, porque uma diferenca de patch nem sempre
## justifica parar, mas nunca pode passar despercebida.
verificar_ambiente <- function(caminho = "renv.lock", estrito = FALSE, log = NULL) {
  lk <- ler_lock(caminho)
  inst <- vapply(lk$pacotes$pacote, function(p)
    tryCatch(as.character(utils::packageVersion(p)), error = function(e) NA_character_),
    character(1L))
  cmp <- copy(lk$pacotes)[, versao_atual := unname(inst)]
  cmp[, situacao := fcase(is.na(versao_atual),            "ausente",
                          versao_atual == versao_lock,    "igual",
                          default =                       "divergente")]
  r_atual <- paste(R.version$major, R.version$minor, sep = ".")
  ausentes <- cmp[situacao == "ausente"]
  if (nrow(ausentes)) {
    stop(sprintf("[AMBIENTE] pacote(s) do renv.lock nao instalado(s): %s",
                 paste(ausentes$pacote, collapse = ", ")), call. = FALSE)
  }
  divs <- cmp[situacao == "divergente"]
  r_diverge <- !is.na(lk$r) && lk$r != r_atual
  if (!is.null(log)) {
    registrar(log, "ambiente: pacotes conforme o renv.lock", "pacotes",
              nrow(cmp), cmp[situacao == "igual", .N], "reduz")
  }
  if ((nrow(divs) || r_diverge) && estrito) {
    stop(sprintf("[AMBIENTE] %d divergencia(s) contra o renv.lock:\n%s%s",
                 nrow(divs) + r_diverge,
                 if (r_diverge) sprintf("  - R: lock %s, atual %s\n", lk$r, r_atual) else "",
                 paste(sprintf("  - %s: lock %s, atual %s", divs$pacote,
                               divs$versao_lock, divs$versao_atual), collapse = "\n")),
         call. = FALSE)
  }
  list(pacotes = cmp[], r_lock = lk$r, r_atual = r_atual,
       divergencias = divs[], conforme = nrow(divs) == 0L && !r_diverge)
}

## ---- Leitura por particao: limitar o pico de memoria -------------------------
##
## A arquitetura da Secao 7 manda "ler a RAIS por particao de UF ou ano". O
## caminho de executar_classificacao() traz tudo para a memoria de uma vez --
## medido, cerca de 2,5 GB em 10,5 milhoes de vinculos, compativel com os 2,3 GB
## que o documento reporta. Onde a maquina nao comporta isso, este caminho
## processa uma particao por vez e guarda so as contagens, que sao pequenas.
##
## SEGURANCA METODOLOGICA. Particionar por UF e' seguro porque um
## estabelecimento nao atravessa UF: a agregacao por CNPJ nunca fica partida
## entre particoes, e as contagens somam. Particionar por ANO nao seria seguro
## para este calculo, porque o mesmo CNPJ aparece em varios anos e a composicao
## e' anual por definicao. A funcao verifica a premissa em vez de confiar nela.

contar_marcadoras_particionado <- function(caminho_rais, nj_publicas, dic,
                                           coluna_particao, particoes = NULL,
                                           colunas = c("cnpj_estab", "cbo",
                                                       "natureza_juridica", "municipio"),
                                           corrigir_chaves = FALSE, log = novo_log()) {
  ds <- arrow::open_dataset(caminho_rais)
  if (!coluna_particao %chin% names(ds)) {
    stop(sprintf("[PARTICAO] coluna '%s' ausente do dataset.\n  Encontradas: %s",
                 coluna_particao, paste(names(ds), collapse = ", ")), call. = FALSE)
  }
  if (is.null(particoes)) {
    particoes <- sort(unique(dplyr::collect(dplyr::distinct(
      dplyr::select(ds, dplyr::all_of(coluna_particao))))[[1]]))
  }
  if (!length(particoes)) stop("[PARTICAO] nenhuma particao a processar.", call. = FALSE)

  visto <- character(0); acum <- list(); n_total <- 0L
  for (pt in particoes) {
    d <- ds |>
      dplyr::filter(.data[[coluna_particao]] == pt,
                    natureza_juridica %in% nj_publicas) |>
      dplyr::select(dplyr::all_of(colunas)) |>
      dplyr::collect()
    setDT(d)
    if (!nrow(d)) { registrar(log, sprintf("particao %s: vazia", pt), "vinculos", 0, 0, "igual"); next }
    exigir_chave_texto(d, "cnpj_estab", 14L, sprintf("rais[%s]", pt), corrigir_chaves, NULL)
    exigir_chave_texto(d, "cbo", 6L, sprintf("rais[%s]", pt), corrigir_chaves, NULL)
    n_total <- n_total + nrow(d)
    ## Um CNPJ em duas particoes quebraria a soma das contagens.
    novos <- unique(d$cnpj_estab)
    repetidos <- intersect(novos, visto)
    if (length(repetidos)) {
      stop(sprintf(paste0("[PARTICAO] %d CNPJ(s) aparecem em mais de uma particao de '%s': %s.\n",
                          "  A agregacao por CNPJ ficaria partida. Particione por UF, nao por ano."),
                   length(repetidos), coluna_particao,
                   paste(utils::head(repetidos, 3L), collapse = ", ")), call. = FALSE)
    }
    visto <- c(visto, novos)
    d[, cbo_familia := substr(cbo, 1L, 4L)]
    d[dic, on = "cbo_familia", `:=`(tipo = i.tipo, funcao_mog = i.funcao_mog)]
    ct <- d[tipo == "marcadora", .N, by = .(cnpj_estab, funcao_mog)]
    acum[[length(acum) + 1L]] <- ct
    registrar(log, sprintf("particao %s: vinculos lidos", pt), "vinculos",
              nrow(d), nrow(d), "igual")
    rm(d); invisible(gc(verbose = FALSE))     # devolve a particao antes da proxima
  }
  cont <- rbindlist(acum)
  exigir_nao_vazio(cont, "contagens marcadoras")
  registrar(log, "particionado: vinculos lidos ao todo", "vinculos", n_total, n_total, "igual")
  registrar(log, "particionado: vinculos marcadores", "vinculos", n_total, sum(cont$N), "reduz")
  list(contagens = cont[], n_vinculos = n_total, n_particoes = length(particoes))
}

## Deriva comp e conc a partir das contagens, sem precisar da RAIS inteira.
## Reaproveita os invariantes do Bloco F: o calculo e' o mesmo, muda so a origem.
composicao_de_contagens <- function(cont, dic, u, log, tol = TOL) {
  comp <- copy(cont)
  comp[, n_marc := sum(N), by = cnpj_estab]
  comp[, p := N / n_marc]
  n1 <- nrow(comp)
  comp <- merge(comp, u, by = "cnpj_estab", all.x = TRUE)
  registrar(log, "particionado: juncao com o universo", "pares cnpj-funcao", n1, nrow(comp), "igual")
  comp[is.na(esfera), esfera := "nao_classificada"]
  perfil_esfera <- comp[, .(N_f = sum(N)), by = .(esfera, funcao_mog)]
  perfil_esfera[, p_bar := N_f / sum(N_f), by = esfera]
  comp <- merge(comp, perfil_esfera[, .(esfera, funcao_mog, N_f, p_bar)],
                by = c("esfera", "funcao_mog"), all.x = TRUE)
  comp[, lq := fifelse(is.na(p_bar) | p_bar <= 0, NA_real_, p / p_bar)]
  comp[, T_esf := sum(N), by = esfera]
  comp[, p_bar_loo := fifelse(T_esf - n_marc > 0, (N_f - N) / (T_esf - n_marc), NA_real_)]
  comp[, lq_loo := fifelse(is.na(p_bar_loo) | p_bar_loo <= 0, NA_real_, p / p_bar_loo)]
  comp[, T_esf := NULL]
  k <- uniqueN(dic[tipo == "marcadora" & !is.na(funcao_mog), funcao_mog])
  if (k < 1L) stop("[PARTICAO] dicionario sem nenhuma funcao marcadora.", call. = FALSE)
  comp <- setorder(copy(comp), cnpj_estab, -p, funcao_mog)
  conc <- comp[, {
    pp <- p[p > 0]
    .(hhi = sum(p^2),
      entropia = if (k < 2L) NA_real_ else -sum(pp * log(pp)) / log(k),
      dominante = funcao_mog[1L], p_dominante = p[1L],
      empate = sum(p >= max(p) - tol) > 1L,
      n_marc = n_marc[1L], esfera = esfera[1L])
  }, by = cnpj_estab]
  verificar_invariantes_composicao(comp, conc, k, tol)
  list(comp = comp[], conc = conc[], k = k, perfil_esfera = perfil_esfera[])
}

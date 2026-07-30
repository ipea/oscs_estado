# Código auditado — blocos para inserção no tutorial

Documento gerado a partir de `pipeline_auditado.R`. Contém **apenas o código** e a posição de cada bloco no `.docx`.

Os blocos **B a G substituem** o código atual do documento. Os blocos **A e H são novos**.

Ordem de inserção no arquivo: A → B → C → D → E → F → G → H.

## Mapa de posições

| Bloco | Onde | Ação |
|---|---|---|
| **A** | Seção 4. Roteiro de implementação | Inserir (novo) |
| **B** | Seção 4 › Etapa 0 | Substituir o código existente |
| **C** | Seção 4 › Etapa 3 | Substituir o código existente |
| **D** | Seção 4 › Etapa 4 | Substituir o código existente |
| **E** | Seção 4 › Etapa 5 | Substituir o código existente |
| **F** | Seção 5 › Teste 1 | Substituir o código existente |
| **G** | Seção 5 › Teste 3 | Substituir o código existente |
| **H** | Seção 7. Implementação de referência › Verificação executada | Inserir (novo) |

---

## Bloco A — Preâmbulo e utilitários de auditoria

**Local:** Seção 4. Roteiro de implementação

**Inserir depois do parágrafo:**

> O ambiente é R com data.table e arrow, pelo volume da RAIS. Os nomes de coluna nos trechos de código são provisórios: confira nos arquivos reais antes de rodar.

**Nada a apagar** — bloco novo.

**Antes do parágrafo:**

> Etapa 0. Diagnóstico de granularidade  ← (título de nível 2)

```r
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
```

---

## Bloco B — Etapa 0 — diagnóstico de granularidade

**Local:** Seção 4 › Etapa 0

**Inserir depois do parágrafo:**

> O que fazer? Contar, entre os CNPJs públicos, quantos estabelecimentos existem por raiz e verificar como isso varia por esfera e por porte do município.

**Apagar o bloco de código atual**, que começa em:

```r
library(data.table); library(arrow); library(dplyr)
```

e termina em:

```r
             n_vinc = sum(n_vinc)), by = esfera]
```

**Antes do parágrafo:**

> O que reportar. A mediana de estabelecimentos por raiz e a proporção de raízes com estabelecimento único, por esfera.

```r
## ---- Etapa 0. Diagnostico de granularidade ----------------------------------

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
  ## As DUAS chaves com zero a esquerda sao verificadas. O original so conferia
  ## cnpj_estab, e cbo entrava sem tipo -- a armadilha 0101 -> 1010 continuava viva.
  exigir_chave_texto(d, "cnpj_estab", 14L, "rais", corrigir_chaves, log)
  exigir_chave_texto(d, "cbo", 6L, "rais", corrigir_chaves, log)
  ## municipio e' o estrato do M1 (CNPJ unico contra multi-CNPJ) e tambem tem
  ## zero a esquerda: o codigo IBGE 3500000 lido como numero ainda cabe em
  ## integer, mas os do Norte perdem o alinhamento na juncao com CNES/INEP.
  if ("municipio" %in% colunas) {
    exigir_chave_texto(d, "municipio", 7L, "rais", corrigir_chaves, log)
  }
  registrar(log, "etapa0: leitura da RAIS publica", "vinculos", nrow(d), nrow(d), "igual")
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
  registrar(log, "etapa0: juncao com o universo", "vinculos", n0, nrow(rais), "igual")
  registrar(log, "etapa0: vinculos sem esfera no universo", "vinculos", n0, n0 - sem, "reduz")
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
  registrar(log, "etapa0: raizes conservadas", "raizes",
            uniqueN(rais$cnpj_raiz), sum(resumo$n_raizes), "igual")
  registrar(log, "etapa0: vinculos conservados", "vinculos",
            nrow(rais), sum(resumo$n_vinc), "igual")
  list(resumo = resumo[], por_raiz = por_raiz[], raizes_multiesfera = multi[])
}
```

---

## Bloco C — Etapa 3 — dicionário de CBO

**Local:** Seção 4 › Etapa 3

**Inserir depois do parágrafo:**

> Registrar, em cada linha, quem revisou e a data.  ← (último item da lista)

**Apagar o bloco de código atual**, que começa em:

```r
# dicionarios/cbo_funcao.csv
```

e termina em:

```r
stopifnot(nrow(faltantes) == 0L)   # criterio de parada da Etapa 3
```

**Antes do parágrafo:**

> Critério de parada. O dicionário está pronto quando nenhuma família sem classificação sobra…

```r
## ---- Etapa 3. Dicionario de CBO para funcao de governo ----------------------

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
  ## Proveniencia da revisao manual: exigida pela Etapa 3.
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
  registrar(log, "etapa3: familias na RAIS", "familias", nrow(massa), nrow(massa), "igual")
  registrar(log, "etapa3: familias cobertas pelo dicionario", "familias",
            nrow(massa), nrow(massa[dic, on = "cbo_familia", nomatch = NULL]), "qualquer")
  if (nrow(faltantes)) {
    stop(sprintf(paste0("[ETAPA3] %d familia(s) sem classificacao dentro dos %.0f%% da massa.\n",
                        "  Maiores pendencias: %s"),
                 nrow(faltantes), 100 * limiar,
                 paste(sprintf("%s (n=%d)", faltantes$cbo_familia[1:min(5L, nrow(faltantes))],
                               faltantes$N[1:min(5L, nrow(faltantes))]), collapse = ", ")),
         call. = FALSE)
  }
  list(massa = massa[], faltantes = faltantes[])
}
```

---

## Bloco D — Etapa 4 — vetor de composição

**Local:** Seção 4 › Etapa 4

**Inserir depois do parágrafo:**

> Para cada CNPJ e cada função, a proporção de vínculos marcadores daquela função no total de vínculos marcadores do órgão. Em seguida, os indicadores derivados.

**Apagar o bloco de código atual**, que começa em:

```r
# cbo_familia ja foi criada na Etapa 3, sobre o mesmo objeto
```

e termina em:

```r
             by = cnpj_estab]
```

**Antes do parágrafo:**

> Teste de sanidade imediato. Antes de seguir, verificar 20 órgãos conhecidos…

```r
## ---- Etapa 4. Vetor de composicao -------------------------------------------

composicao <- function(rais, dic, u, log, tol = TOL) {
  exigir_colunas(rais, c("cnpj_estab", "cbo_familia"), "rais")
  rais[dic, on = "cbo_familia", `:=`(tipo = i.tipo, funcao_mog = i.funcao_mog)]
  rais[is.na(tipo), tipo := "indefinida"]
  ## O original calculava .N por tipo e jogava fora. Aqui vira artefato.
  perfil_tipo <- rais[, .N, keyby = tipo]
  n0 <- nrow(rais)
  marc <- rais[tipo == "marcadora"]
  exigir_nao_vazio(marc, "vinculos marcadores")
  registrar(log, "etapa4: filtro de marcadoras", "vinculos", n0, nrow(marc), "reduz")

  comp <- marc[, .N, by = .(cnpj_estab, funcao_mog)]
  comp[, n_marc := sum(N), by = cnpj_estab]
  comp[, p := N / n_marc]
  registrar(log, "etapa4: vinculos marcadores conservados", "vinculos",
            nrow(marc), sum(comp$N), "igual")

  ## Left join: CNPJ fora do universo vira categoria, nao desaparece.
  n1 <- nrow(comp)
  comp <- merge(comp, u, by = "cnpj_estab", all.x = TRUE)
  registrar(log, "etapa4: juncao com o universo", "pares cnpj-funcao", n1, nrow(comp), "igual")
  comp[is.na(esfera), esfera := "nao_classificada"]

  perfil_esfera <- comp[, .(N_f = sum(N)), by = .(esfera, funcao_mog)]
  perfil_esfera[, p_bar := N_f / sum(N_f), by = esfera]
  n2 <- nrow(comp)
  comp <- merge(comp, perfil_esfera[, .(esfera, funcao_mog, N_f, p_bar)],
                by = c("esfera", "funcao_mog"), all.x = TRUE)
  registrar(log, "etapa4: juncao com o perfil da esfera", "pares cnpj-funcao",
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
  if (k < 1L) stop("[ETAPA4] dicionario sem nenhuma funcao marcadora.", call. = FALSE)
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
```

---

## Bloco E — Etapa 5 — cascata de decisão

**Local:** Seção 4 › Etapa 5

**Inserir depois do parágrafo:**

> Sobre o passo 5. Prompt com taxonomia fechada, opção explícita de indeterminado, temperatura zero, resposta bruta gravada em disco. O modelo jamais propõe uma categoria nova.

**Apagar o bloco de código atual**, que começa em:

```r
# funcao, e nao script solto: o Teste 3 precisa reexecuta-la com outros limiares
```

e termina em:

```r
# passos 3 a 5 aplicados sobre is.na(rotulo), na ordem
```

**Antes do parágrafo:**

> 5. Como testar  ← (título de nível 1)

```r
## ---- Etapa 5. Cascata de decisao --------------------------------------------

## Funcao, e nao script solto: o Teste 3 precisa reexecuta-la com outros limiares.
classificar <- function(conc, lim_n = 30L, lim_p = 0.60) {
  exigir_colunas(conc, c("cnpj_estab", "n_marc", "p_dominante", "dominante", "empate"),
                 "conc")
  stopifnot(is.numeric(lim_n), length(lim_n) == 1L, !is.na(lim_n), lim_n >= 0,
            is.numeric(lim_p), length(lim_p) == 1L, !is.na(lim_p),
            lim_p >= 0, lim_p <= 1)
  if (anyNA(conc$empate)) stop("[ETAPA5] 'empate' com NA: a Etapa 4 nao o produz.", call. = FALSE)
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
```

---

## Bloco F — Teste 1 — validação de construto no nível federal

**Local:** Seção 5 › Teste 1

**Inserir depois do parágrafo:**

> Repetir até estabilizar. Documentar as revisões feitas.  ← (último item da lista)

**Apagar o bloco de código atual**, que começa em:

```r
aval <- merge(cls[esfera == "federal"], gabarito_federal, by = "cnpj_estab")
```

e termina em:

```r
dcast(mat, verdade ~ pred, value.var = "N", fill = 0L)   # matriz de confusao
```

**Antes do parágrafo:**

> Ponto de partida: o arquivo aux_siape_mgi_cargos_ipea_totais_orgaos…

```r
## ---- Teste 1. Validacao de construto no nivel federal -----------------------

avaliar_federal <- function(cls, gabarito, log, esfera_alvo = "federal",
                            perda_max = 0.05) {
  exigir_colunas(cls, c("cnpj_estab", "esfera", "rotulo", "metodo"), "cls")
  exigir_colunas(gabarito, c("cnpj_estab", "verdade"), "gabarito")
  exigir_chave_unica(gabarito, "cnpj_estab", "gabarito")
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

  list(aval = aval[], met = met[], confusao = confusao[], mat = mat[],
       acuracia = acuracia, macro_f1 = macro_f1, f1_ponderado = f1_ponderado,
       cobertura = cobertura, classes_sem_suporte = sem_suporte,
       perda_sem_gabarito = perda, so_gabarito = so_gabarito,
       acuracia_por_metodo = aval[, .(n = .N, acuracia = mean(verdade == pred)),
                                  keyby = metodo])
}
```

---

## Bloco G — Teste 3 — robustez

**Local:** Seção 5 › Teste 3

**Inserir depois do parágrafo:**

> Número mínimo de marcadores em 15, 30 e 50; proporção dominante em 0,50, 0,60 e 0,70  ← (última célula da tabela)

**Apagar o bloco de código atual**, que começa em:

```r
grade <- CJ(lim_n = c(15, 30, 50), lim_p = c(0.50, 0.60, 0.70))
```

e termina em:

```r
}))
```

**Antes do parágrafo:**

> 6. O problema do CNPJ único  ← (título de nível 1)

```r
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
```

---

## Bloco H — Recomputação por caminho independente

**Local:** Seção 7. Implementação de referência › Verificação executada

**Inserir depois do parágrafo:**

> Sobre o teto: acurácia sem teto engana. Um classificador em 0,43, quando o máximo alcançável é 0,46, está no limite do que a informação permite. A folga está em conseguir mais informação, não em trocar de método.

**Nada a apagar** — bloco novo.

**Antes do parágrafo:**

> Ordem de verificação contra os dados reais  ← (título de nível 2)

```r
## ---- Recomputacao por caminho independente ----------------------------------
## Criterio de aceitacao do projeto: nenhum numero publicavel pode depender de
## um unico trajeto de calculo. As funcoes abaixo refazem os indicadores em R
## base -- split/tapply, outro motor -- e confrontam com a saida do data.table.

reconferir_composicao <- function(marc, conc, k, tol = TOL) {
  ## Caminho independente: table() sobre os vinculos marcadores, sem passar
  ## por comp, por merge nem por setorder.
  tb <- table(marc$cnpj_estab, marc$funcao_mog)
  alt <- rbindlist(lapply(rownames(tb), function(cn) {
    n <- as.numeric(tb[cn, ]); n <- n[n > 0]
    p <- n / sum(n)
    data.table(cnpj_estab = cn, hhi = sum(p^2),
               entropia = if (k < 2L) NA_real_ else -sum(p * log(p)) / log(k),
               p_dominante = max(p), n_marc = sum(n))
  }))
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
  d[, confere := max_dif <= tol]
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
  d[, confere := max_dif <= tol]
  if (!all(d$confere)) {
    stop(sprintf("[RECONFERENCIA] avaliacao divergente:\n%s",
                 paste(sprintf("  - %s: dif. %.3g", d$indicador[!d$confere],
                               d$max_dif[!d$confere]), collapse = "\n")), call. = FALSE)
  }
  d[]
}
```

---


# Classificação Temática de Órgãos Públicos — código

Pipeline da **classificação setorial dos CNPJs públicos**, do parquet da RAIS ao
rótulo. Auditado e coberto por testes.

**Não inclui** a atribuição individual por vínculo (Seção 6 do tutorial, o M1
com raking) — veja "O que ainda falta".

## Como rodar

```
Rscript exemplo_execucao.R     # demonstração completa, dados sintéticos
Rscript executar_testes.R      # 43 testes, 153 asserções, 0 falhas
Rscript provas_rodada1.R       # reproduz os 9 defeitos do código original
```

Requer R ≥ 4.2 com `data.table`, `arrow` e `testthat`.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `pipeline_blocos.R` | 38 funções: Blocos A–H, cascata completa, Testes 1 e 3, entregas |
| `exemplo_execucao.R` | Execução de ponta a ponta comentada |
| `fixtures.R` | Dados sintéticos de estrutura conhecida |
| `testes_regressao.R` | 43 testes, 153 asserções |
| `executar_testes.R` | Roda a suíte |
| `provas_rodada1.R` | Demonstra, em execução, os defeitos do código original |
| `dicionarios/` | Os quatro dicionários de entrada, com esquema válido e revisor a preencher |
| `renv.lock` | Versões de R e dos pacotes |
| `APENDICE_SCRIPTS.md` | O que faz cada script e quando rodá-lo |
| `RELATORIO_AUDITORIA.md` | Achados, critérios e as rodadas de iteração |
| `CODIGO_PARA_O_DOCX.md` | Posição de cada bloco no `.docx` |

## Ponto de entrada

`executar_classificacao()` roda os Blocos B a H na ordem, com auditoria e
proveniência. Todo caminho de arquivo é argumento; nenhuma função lê variável
global.

```r
r <- executar_classificacao(
  caminho_rais       = "dados/rais_2018/",
  nj_publicas        = c("1244", "1031"),
  caminho_mapa_nj    = "dicionarios/mapa_nj.csv",
  caminho_atlas      = "dados/universo_atlas.csv",
  caminho_dicionario = "dicionarios/cbo_funcao.csv",
  caminho_receita    = "dados/receita_cnpj.csv",
  caminho_dic_cnae   = "dicionarios/cnae_funcao.csv",
  caminho_padroes    = "dicionarios/padroes_razao_social.csv",
  fn_modelo          = NULL)      # passo 5: injete sua função
```

Devolve `universo`, `diagnostico`, `cobertura`, `composicao`, `concentracao`,
`classificacao`, `taxonomia`, `reconferencia`, `divergencias_universo`,
`auditoria` e `proveniencia`.

## O que está implementado

| Bloco | Funções |
|---|---|
| **A** utilitários | `novo_log`, `registrar`, `relatorio`, `validar_log`, `exigir_colunas`, `exigir_nao_vazio`, `exigir_chave_texto`, `exigir_chave_unica`, `proveniencia` |
| **B** granularidade | `ler_rais`, `anexar_esfera`, `diagnostico_granularidade` |
| **C** universo | `ler_mapa_nj`, `ler_universo_atlas`, `reconstruir_universo`, `comparar_universos` |
| **D** Receita Federal | `ler_receita`, `enriquecer_universo` |
| **E** dicionário de CBO | `ler_dicionario`, `cobertura_dicionario` |
| **F** composição | `composicao`, `verificar_invariantes_composicao` |
| **G** cascata, 6 passos | `classificar`, `remover_acentos`, `normalizar_texto`, `ler_dic_cnae`, `ler_padroes`, `casar_padroes`, `classificar_modelo`, `cascata` |
| **H** recomputação | `reconferir_composicao`, `reconferir_avaliacao` |
| entregas | `uf_do_municipio`, `escrever_entregas` |
| **Teste 1** | `avaliar_federal` |
| **Teste 3** | `robustez_limiares` |
| orquestração | `executar_classificacao` |

### Sobre o passo 5, o modelo de linguagem

`fn_modelo` é **injetada**: sem ela o passo é pulado de forma declarada, e a
suíte roda sem chamar API nenhuma. A função recebe os CNPJs do resíduo e deve
devolver `cnpj_estab`, `rotulo`, `confianca` e `resposta_bruta`.

A saída do modelo é tratada como **dado, nunca como instrução**: é validada
contra a taxonomia fechada, e qualquer categoria inventada derruba a execução.
Rótulo abaixo de `conf_min` não é aceito. A resposta bruta vai a disco.

## Os quatro dicionários em `dicionarios/`

Estão preenchidos com um **conjunto inicial mínimo, que passa na validação mas
não é suficiente para produção**. A coluna `revisor` traz `PREENCHER` em toda
linha, de propósito: é o marcador de que a revisão manual ainda não aconteceu.

| Arquivo | Colunas | O que fazer |
|---|---|---|
| `mapa_nj.csv` | `natureza_juridica` (4 díg.), `esfera` | Conferir a lista vigente no Concla |
| `cbo_funcao.csv` | `cbo_familia` (4 díg.), `descricao`, `funcao_mog`, `tipo`, `revisor`, `data` | Estender até cobrir 90% da massa (Bloco E) |
| `cnae_funcao.csv` | `cnae` (7 díg.), `funcao_mog`, `revisor`, `data` | Conferir no Concla e ampliar |
| `padroes_razao_social.csv` | `padrao`, `funcao_mog`, `prioridade`, `revisor`, `data` | Ampliar a partir dos casos reais |

Todos são validados na leitura: domínio fechado, chave única, largura da chave,
revisor e data obrigatórios, prioridade sem repetição, regex válida.

## As entregas

`escrever_entregas(r, "saida/")` grava o que a Seção 1 do tutorial promete:

| Arquivo | Conteúdo |
|---|---|
| `universo_cnpj_publico.csv` / `.parquet` | CNPJ, esfera, UF, município, natureza jurídica e origem (Atlas, reconstrução ou ambos) |
| `base_classificada.csv` / `.parquet` | Uma linha por CNPJ: rótulo, método, evidência, concentração |
| `composicao_tematica.csv` / `.parquet` | Uma linha por CNPJ e função: proporção e quociente locacional |
| `log_auditoria.csv` | O que cada junção perdeu, com o sinal declarado |
| `proveniencia_insumos.csv`, `proveniencia_pacotes.csv` | MD5 dos insumos e versões |
| `relatorio_validacao.md` | Cobertura, composição, recomputação e auditoria, em tabelas |

Os padrões são **expressões regulares**, já escritas sem acento e em minúsculas.
Só acento e caixa são normalizados no padrão; a pontuação não, porque removê-la
apagaria os metacaracteres e transformaria toda regex em literal.

## O que ainda falta

**1. Seção 6 — o M1 com raking.** Ajuste proporcional iterativo contra as
margens de CNES, Censo Escolar e Censo SUAS; calibração dos fatores de conversão
no estrato multi-CNPJ; posterior setorial por vínculo. O projeto registra esse
código como `pipeline_etapa0_m1.R` (754 linhas), que **não estava disponível
nesta máquina**: não foi auditado nem reescrito.

**2. Teste 2 — instrumentação do padrão-ouro.** Sorteio da amostra estratificada,
kappa de Cohen, estimação da matriz de confusão por método.

**3. M3 corrigido**, com a proibição da semente OSC coberta por teste.

**4. Correção das medidas de rede pela matriz de confusão.**

## Limites do que foi verificado

Os fixtures são sintéticos e **assumem nomes de coluna** para RAIS e Receita
Federal. A rotina de esquema falha com mensagem explícita quando o layout real
divergir — correto para a primeira execução, mas não substitui a conferência
dos arquivos verdadeiros.

A leitura via `arrow` foi exercitada contra um dataset parquet real (teste `C5`),
incluindo o caso do filtro que não casa nada e o da coluna ausente.

# Classificador Temático de Órgãos Públicos

Migração do pipeline R (`classifier-gov-agencies`) para Python, preservando a
metodologia, os invariantes e os defeitos corrigidos.

## Visão geral

O classificador atribui a cada CNPJ público uma função de governo (saúde,
educação, assistência social, segurança pública) a partir da composição
temática dos vínculos empregatícios da RAIS, complementada por CNAE, razão
social e — opcionalmente — um modelo de linguagem injetado.

A cascata de decisão sigue 6 passos em ordem estrita:

1. **Composição dominante** (CBO): se há função com `p >= lim_p` e
   `n_marc >= lim_n`, esta é a resposta.
2. *(incluído no passo 1)*: se p < lim_p mas não há empate, é
   `cbo_multifuncional`.
3. **CNAE**: classe temática específica para o resíduo sem massa CBO.
4. **Razão social**: padrões textuais sobre o resíduo.
5. **Modelo de linguagem** (injetado, opcional): sobre o resíduo restante.
6. **Indeterminado**: o resto.

## Estrutura (Blocos A–H)

| Bloco | Módulo | Função |
|-------|--------|--------|
| A | `auditoria.py` | Log estruturado de junções (sinal declarado vs observado) |
| A | `esquema.py` | Validadores de colunas, chaves, não-vazio |
| B | `rais.py` | Leitura da RAIS pública + adapter do `extrair_vinculos` |
| C | `universo.py` | Reconstrução do universo por NJ + união com Atlas |
| D | `receita.py` | Enriquecimento com cadastro RFB |
| E | `dicionario.py` | Dicionário CBO + cobertura por massa acumulada |
| F | `composicao.py` | Vetor de composição + invariantes (HHI, entropia, LQ) |
| G | `cascata.py` | Cascata de 6 passos + normalização de texto |
| H | `reconferencia.py` | Recomputação por caminho independente (numpy+dict) |
| — | `avaliacao.py` | Teste 1 (acurácia/macro-F1) e Teste 3 (estabilidade) |
| — | `pipeline.py` | Orquestração completa |
| — | `entregas.py` | Parquet + proveniência (MD5 + versões) |
| — | `ambiente.py` | Verificação de lock de pacotes |
| — | `particionado.py` | Leitura particionada (pyarrow.dataset) |

## Defeitos corrigidos (9)

Catalogados na auditoria do código R original:

| ID | Descrição | Correção |
|----|-----------|----------|
| N1 | Filtro vazio passa por vacuidade | `exigir_nao_vazio` derruba explicitamente |
| N2 | Desempate não-determinístico | `sort_values([-p, funcao_mog])` antes de `groupby.first()` |
| N3 | Dupla contagem por (esfera, raiz) | Conta por `cnpj_raiz` primeiro; esfera atribuída depois |
| N4 | Empate com igualdade exata | `p >= max(p) - tol` com `tol=1e-9` |
| N5 | Empate sobrescreve sem_massa | `numpy.select` em ordem estrita (mutex) |
| N6 | perfil_tipo descartado | Devolvido no resultado do Bloco F |
| N11 | LQ contaminado pelo próprio órgão | `lq_loo` (leave-one-out) no denominador |
| R1 | Chave CBO não-texto (0101→1010) | `exigir_chave_texto` valida as duas chaves |
| CNES/PE | Padrão com vírgula sem aspas | `engine='pyarrow'` detecta campos extras |

## Uso

### Pipeline completo

```python
from src.classificacao import rodar_pipeline

res = rodar_pipeline(
    rais_path="outputs/rais_publica.parquet",
    mapa_nj_path="src/classificacao/dicionarios/mapa_nj.csv",
    dic_cbo_path="src/classificacao/dicionarios/cbo_funcao.csv",
    dic_cnae_path="src/classificacao/dicionarios/cnae_funcao.csv",
    padroes_path="src/classificacao/dicionarios/padroes_razao_social.csv",
    destino="outputs/classificador/",
)
```

### Exemplo interativo

```bash
uv run python examples/exemplo_classificacao.py
```

## Testes

```bash
uv run pytest tests/classificacao/ -v
```

171 testes cobrem: auditoria, esquema, leitura de dicionários, composição,
cascata, reconferência, avaliação (Testes 1 e 3), entregas, ambiente,
particionado, integração do pipeline e reprodução dos 9 defeitos.

## Decisões de migração R→Python

| R | Python |
|---|--------|
| `data.table` | `pandas.DataFrame` |
| `arrow::open_dataset` | `pyarrow.dataset` |
| `fcase` | `numpy.select` |
| `fifelse` | `numpy.where` |
| `chartr` | `unicodedata.normalize('NFD')` |
| `grepl` | `re.search` |
| `renv.lock` | `uv.lock` + `pyproject.toml` |
| `testthat` | `pytest` + `pytest-subtests` |
| `table()` (R base) | `numpy` puro + `dict` (caminho independente) |

## Fora de escopo (igual ao R)

* Seção 6 (M1/raking)
* Teste 2
* M3
* 3 eixos do Teste 3

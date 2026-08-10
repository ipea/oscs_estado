"""Extração da base CNES para o Experimento 2 (vetor de composição setorial).

No Experimento 2, o CNES (Cadastro Nacional de Estabelecimentos de Saúde) é a
fonte oficial usada para contar **profissionais de saúde** por município.
Essa contagem calibra o "vetor de composição" atribuído a prefeituras de
municípios pequenos (que têm um único CNPJ para todas as secretarias): em vez
de rotular a prefeitura como "Administração", atribui-se a ela uma proporção
de Saúde proporcional ao número de profissionais de saúde do município
(relativamente a profissionais de educação e assistência social, que vêm do
Censo Escolar e do Censo SUAS).

O CNES é uma base mensal (12 competências por ano). Para evitar contagem
dupla de profissionais que aparecem em vários meses, extraímos o **snapshot
de dezembro** (competência `201812`), que é o recorte anual padrão do CNES e
representa a situação dos vínculos ao final do ano.

Fontes (schema `datasus`, host psql10-df):
- `cnes_estabelecimentos_st_2018`  ::  estabelecimentos de saúde (tabela ST)
- `cnes_profissionais_pf_2018`     ::  profissionais vinculados a estabelecimentos
- `tb_cbo2002_cnes_proposta_agregacao` :: agrega CBO em grande área / profissão

Variáveis selecionadas (apenas as relevantes ao experimento):

Estabelecimentos:
  - cnes            : chave do estabelecimento
  - codufmun        : município IBGE (6 dígitos) -- unidade de agregação
  - cpf_cnpj,
    cnpj_man        : CNPJ do estabelecimento / mantenedora (liga RAIS e OSCs)
  - nat_jur         : natureza jurídica (liga com dados/dicionarios/mapa_nj.csv)
  - tp_unid         : tipo de unidade (ex. 02=UPA, 04=SAMU, 22=Posto/UBS, 36=Consultório)
  - pf_pj           : 1=PF, 3=PJ
  - niv_dep         : nível de dependência (1=gov, 3=terceiro)
  - esfera_a        : esfera administrativa
  - tpgestao        : tipo de gestão
  - vinc_sus        : vínculo com o SUS

Profissionais (snapshot dez/2018):
  - cnes, codufmun  : chaves de ligação / agregação
  - cbo             : ocupação CBO 2002 (liga com dados/dicionarios/cbo_funcao.csv)
  - cbo_grande_area : agregação do CBO (de tb_cbo2002_cnes_proposta_agregacao)
  - prof_sus        : 1=SUS, 0=nao-SUS
  - vinculac        : tipo de vínculo (ex. 010101=CLT)

Saídas (em outputs/, gitignored):
  - cnes_estabelecimentos_2018_uf{uf}.csv          :: estabelecimentos (nível CNES)
  - cnes_profissionais_2018_uf{uf}.csv             :: profissionais (nível vínculo)
  - cnes_contagem_municipio_2018_uf{uf}.csv        :: contagem agregada por município
                                                       (n_prof_estab, n_profissionais,
                                                        n_cnes, n_medicos, ...)
Política de privacidade: o CNES contém CPF de profissionais. Esta extração NÃO
exporta CPF — apenas contagens agregadas e atributos do estabelecimento. Os
CSVs de profissionais mantêm apenas `cbo`/`cbo_grande_area`/`prof_sus`/`vinculac`
por vínculo (sem identificadores individuais).
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from pathlib import Path

import argparse

import pandas as pd

from src.data.db import query

_PROJETO_RAIZ = Path(__file__).resolve().parents[2]
OUTPUTS = _PROJETO_RAIZ / "outputs"
OUTPUTS_INSUMOS = OUTPUTS / "insumos"

# Paraná: código IBGE da UF = 41. No CNES, codufmun tem 6 dígitos; filtramos
# com prefixo '41'.
UF_PARANA = 41
COMPETENCIA_SNAPSHOT = "201812"  # dezembro/2018

# Estabelecimentos: snapshot de dezembro, Paraná.
SQL_ESTABELECIMENTOS = """
SELECT cnes,
       codufmun,
       cod_cep,
       cpf_cnpj,
       cnpj_man,
       nat_jur,
       tp_unid,
       pf_pj,
       niv_dep,
       esfera_a,
       tpgestao,
       vinc_sus
FROM datasus.cnes_estabelecimentos_st_{ano}
WHERE codufmun LIKE '{uf_prefixo}%'
  AND competen = '{competencia}'
"""

# Profissionais: snapshot de dezembro, Paraná, com junção à tabela de
# agregação CBO (grande área). Não selecionamos CPF/CNS/nome.
SQL_PROFISSIONAIS = """
SELECT p.cnes,
       p.codufmun,
       p.cbo,
       COALESCE(a.grande_area, '') AS cbo_grande_area,
       p.prof_sus,
       p.vinculac
FROM datasus.cnes_profissionais_pf_{ano} p
LEFT JOIN datasus.tb_cbo2002_cnes_proposta_agregacao a
       ON a.cbo = p.cbo
WHERE p.codufmun LIKE '{uf_prefixo}%'
  AND p.competen = '{competencia}'
"""

COLUNAS_CATEGORY_ESTAB = [
    "cnes", "codufmun", "cpf_cnpj", "cnpj_man",
    "nat_jur", "tp_unid", "pf_pj", "niv_dep",
    "esfera_a", "tpgestao", "vinc_sus",
]

COLUNAS_CATEGORY_PROF = [
    "cnes", "codufmun", "cbo", "cbo_grande_area",
    "prof_sus", "vinculac",
]


def _query_com_retry(sql: str, tentativas: int = 8, pausa: float = 5.0) -> pd.DataFrame:
    """Executa `query` com retentativas (o host psql10-df oscila intermitentemente)."""
    ultimo: Exception | None = None
    for t in range(1, tentativas + 1):
        try:
            return query(sql)
        except Exception as e:  # noqa: BLE001 — rede/DB instável
            ultimo = e
            print(f"  [tentativa {t}/{tentativas}] falhou: {type(e).__name__}: {e}")
            if t < tentativas:
                time.sleep(pausa)
    raise RuntimeError(f"Consulta falhou após {tentativas} tentativas") from ultimo


def _otimizar_dtypes(df: pd.DataFrame, cols_category: list[str]) -> pd.DataFrame:
    """Converte colunas de baixa cardinalidade para category."""
    for col in cols_category:
        if col in df.columns:
            df[col] = df[col].astype("category")
    return df


def extrair_estabelecimentos(
    ano: int = 2018,
    uf: int = UF_PARANA,
    competencia: str = COMPETENCIA_SNAPSHOT,
    usar_cache: bool = True,
) -> pd.DataFrame:
    """Extrai estabelecimentos de saúde (snapshot de uma competência).

    Args:
        ano: ano da tabela CNES (default 2018).
        uf: código IBGE da UF (default 41 = Paraná).
        competencia: competência no formato AAAAMM (default 201812).
        usar_cache: lê de parquet cacheado quando disponível.

    Returns:
        DataFrame de estabelecimentos (uma linha por CNES).
    """
    OUTPUTS_INSUMOS.mkdir(parents=True, exist_ok=True)
    cache = OUTPUTS_INSUMOS / f"cnes_estabelecimentos_{ano}_uf{uf}_{competencia}.parquet"

    if usar_cache and cache.exists():
        return _otimizar_dtypes(pd.read_parquet(cache), COLUNAS_CATEGORY_ESTAB)

    sql = SQL_ESTABELECIMENTOS.format(
        ano=ano, uf_prefixo=uf, competencia=competencia
    )
    df = _query_com_retry(sql)
    df = _otimizar_dtypes(df, COLUNAS_CATEGORY_ESTAB)
    df.to_parquet(cache, index=False)
    return df


def extrair_profissionais(
    ano: int = 2018,
    uf: int = UF_PARANA,
    competencia: str = COMPETENCIA_SNAPSHOT,
    usar_cache: bool = True,
) -> pd.DataFrame:
    """Extrai profissionais de saúde (snapshot de uma competência), sem CPF.

    Args:
        ano: ano da tabela CNES (default 2018).
        uf: código IBGE da UF (default 41 = Paraná).
        competencia: competência no formato AAAAMM (default 201812).
        usar_cache: lê de parquet cacheado quando disponível.

    Returns:
        DataFrame de profissionais (uma linha por vínculo CNES-CBO). Sem CPF.
    """
    OUTPUTS_INSUMOS.mkdir(parents=True, exist_ok=True)
    cache = OUTPUTS_INSUMOS / f"cnes_profissionais_{ano}_uf{uf}_{competencia}.parquet"

    if usar_cache and cache.exists():
        return _otimizar_dtypes(pd.read_parquet(cache), COLUNAS_CATEGORY_PROF)

    sql = SQL_PROFISSIONAIS.format(
        ano=ano, uf_prefixo=uf, competencia=competencia
    )
    df = _query_com_retry(sql)
    df = _otimizar_dtypes(df, COLUNAS_CATEGORY_PROF)
    df.to_parquet(cache, index=False)
    return df


def contagem_por_municipio(
    estabelecimentos: pd.DataFrame,
    profissionais: pd.DataFrame,
) -> pd.DataFrame:
    """Agrega contagens por município (IBGE 6 dígitos) para o vetor de composição.

    Produz, para cada município:
      - n_cnes             : número de estabelecimentos de saúde (CNES) ativos
      - n_cnes_sus         : CNES com vínculo SUS (vinc_sus='1')
      - n_profissionais    : total de vínculos de profissionais de saúde
      - n_prof_sus         : profissionais vinculados ao SUS (prof_sus='1')
      - n_medicos          : profissionais cujo CBO começa com 2231/2232/2233...
                             (família médica) -- aproximado para o vetor
      - n_prof_nivel_sup   : profissionais de nível superior (CBO 2xxxxx)

    Essas contagens alimentam a proporção de "Saúde" no vetor de composição
    das prefeituras, na calibração do Experimento 2.
    """
    est = estabelecimentos.copy()
    prof = profissionais.copy()

    est["codufmun"] = est["codufmun"].astype(str)
    prof["codufmun"] = prof["codufmun"].astype(str)
    est["vinc_sus"] = est["vinc_sus"].astype(str)
    prof["prof_sus"] = prof["prof_sus"].astype(str)
    prof["cbo"] = prof["cbo"].astype(str)

    g_est = (
        est.groupby("codufmun", observed=True)
        .agg(
            n_cnes=("cnes", "nunique"),
            n_cnes_sus=("vinc_sus", lambda s: (s == "1").sum()),
        )
        .reset_index()
    )

    prof["is_medico"] = prof["cbo"].str.startswith(("223", "225"))
    prof["is_nivel_sup"] = prof["cbo"].str.startswith("2")

    g_prof = (
        prof.groupby("codufmun", observed=True)
        .agg(
            n_profissionais=("cnes", "size"),
            n_prof_sus=("prof_sus", lambda s: (s == "1").sum()),
            n_medicos=("is_medico", "sum"),
            n_prof_nivel_sup=("is_nivel_sup", "sum"),
        )
        .reset_index()
    )

    df = g_est.merge(g_prof, on="codufmun", how="outer")
    contagem_cols = [
        "n_cnes", "n_cnes_sus", "n_profissionais",
        "n_prof_sus", "n_medicos", "n_prof_nivel_sup",
    ]
    df[contagem_cols] = df[contagem_cols].fillna(0).astype("int64")
    df["uf_ipea"] = df["codufmun"].str[:2].astype("int16")
    return df.sort_values("codufmun").reset_index(drop=True)


def salvar_csv(df: pd.DataFrame, nome: str) -> Path:
    """Salva um DataFrame em outputs/ com nome dado; retorna o caminho."""
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    caminho = OUTPUTS / nome
    df.to_csv(caminho, index=False, encoding="utf-8")
    return caminho


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ano", type=int, default=2018, help="Ano do CNES (default 2018).")
    parser.add_argument("--uf", type=int, default=UF_PARANA, help="Código IBGE da UF.")
    parser.add_argument(
        "--competencia",
        type=str,
        default=COMPETENCIA_SNAPSHOT,
        help="Competência AAAAMM (default 201812).",
    )
    parser.add_argument("--no-cache", action="store_true", help="Ignorar cache parquet.")
    parser.add_argument(
        "--so-contagem",
        action="store_true",
        help="Apenas agregar contagem municipal (pressupõe caches preenchidos).",
    )
    args = parser.parse_args()

    if not args.so_contagem:
        print(f"Extraindo ESTABELECIMENTOS CNES {args.ano} uf={args.uf} comp={args.competencia}...")
        est = extrair_estabelecimentos(
            ano=args.ano, uf=args.uf, competencia=args.competencia,
            usar_cache=not args.no_cache,
        )
        print(f"  estabelecimentos: {len(est):,}")
        out_est = salvar_csv(
            est,
            f"cnes_estabelecimentos_{args.ano}_uf{args.uf}_{args.competencia}.csv",
        )
        print(f"  CSV: {out_est}")

        print(f"Extraindo PROFISSIONAIS CNES {args.ano} uf={args.uf} comp={args.competencia}...")
        prof = extrair_profissionais(
            ano=args.ano, uf=args.uf, competencia=args.competencia,
            usar_cache=not args.no_cache,
        )
        print(f"  profissionais (vínculos): {len(prof):,}")
        out_prof = salvar_csv(
            prof,
            f"cnes_profissionais_{args.ano}_uf{args.uf}_{args.competencia}.csv",
        )
        print(f"  CSV: {out_prof}")
    else:
        print("Carregando caches para agregação municipal...")
        est = extrair_estabelecimentos(
            ano=args.ano, uf=args.uf, competencia=args.competencia, usar_cache=True
        )
        prof = extrair_profissionais(
            ano=args.ano, uf=args.uf, competencia=args.competencia, usar_cache=True
        )

    print("Agregando contagem por município...")
    cont = contagem_por_municipio(est, prof)
    print(f"  municípios: {len(cont):,}")
    out_cont = salvar_csv(
        cont,
        f"cnes_contagem_municipio_{args.ano}_uf{args.uf}_{args.competencia}.csv",
    )
    print(f"  CSV: {out_cont}")
    print("\nResumo:")
    print(cont.describe(include="all").to_string())

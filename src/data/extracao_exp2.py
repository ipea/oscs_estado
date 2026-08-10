"""Extração de vínculos da RAIS para o Experimento 2 (trânsito OSC <-> setor público).

O Experimento 2 mapeia a movimentação de profissionais entre OSCs e órgãos
públicos, identificando se cada pessoa transita dentro da mesma área de atuação
(saude->saude, homofilia) ou entre áreas distintas (saude->educacao).

Esta extração seleciona, para o Paraná (uf_ipea = 41), os vínculos cujo
empregador é classificado como `publico` ou `osc` (população relevante ao
trânsito OSC<->Estado), com os campos necessarios às etapas seguintes:

  * Identificação do trabalhador e do estabelecimento:
      - cpf (anonimizado no CSV final; bruto apenas no cache parquet gitignored)
      - id_estab, cnpj_raiz
  * Classificação setorial do estabelecimento (vetor de composição / MOG 42):
      - cbo2002          -> setor do trabalhador (dados/dicionarios/cbo_funcao.csv)
      - clas_cnae20      -> setor do estabelecimento (dados/dicionarios/cnae_funcao.csv)
      - razao_social     -> padroes de secretaria (dados/dicionarios/padroes_razao_social.csv)
      - natureza_juridica-> esfera (dados/dicionarios/mapa_nj.csv)
  * Localização (liga o estabelecimento a CNES/Censo Escolar/Censo SUAS):
      - uf_ipea, codemun
  * Caracterização do vínculo (rastrear trânsito no tempo):
      - ano, data_adm, data_deslig, tipo_vinculo, sit_vinculo, temp_empr, emp_31dez
  * Variáveis socioeconômicas:
      - rem_ipea, genero, raca_cor, grau_instr, idade
  * Rótulo do empregador (join, igual ao exp1):
      - tipo_empregador, esfera, poder, tipo_adm

A classificação publico/osc/outro_privado segue a mesma ordem de prioridade do
`extracao_exp1`: publico > osc > outro. Por padrão mantemos apenas `publico` e
`osc`; passe `tipos=("publico","osc","outro_privado")` para incluir o setor
privado não-OSC.

Política de privacidade (README): identificadores individuais não entram no
repositório. O cache em parquet (gitignored) mantem o CPF bruto para uso em
ambiente controlado; o CSV exportado anonimiza o CPF via SHA-256 estável, de
forma que o mesmo trabalhador recebe o mesmo identificador em todos os anos
(preservando o rastreamento de trânsito sem expor o CPF real).
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Iterable
from pathlib import Path

import argparse

import pandas as pd

from src.data.db import query

_PROJETO_RAIZ = Path(__file__).resolve().parents[2]
OUTPUTS = _PROJETO_RAIZ / "outputs"

# Paraná (código IBGE da UF). Confirmação: exp1 usa uf_ipea=53 para o DF.
UF_PARANA = 41

_TIPOS_VALIDOS = {"publico", "osc", "outro_privado"}

# Mesma lógica de classificação do exp1: publico > osc > outro.
#
# `razao_social` NÃO é lida da tabela de vínculos (vem vazia neste banco). É
# obtida de duas fontes, em prioridade (COALESCE):
#   1. rfb.tb_ipea_rfb_publicos (razao_social_tabelao / razao_social_entes) -- órgãos públicos
#   2. estabelecimentos.tb_estabelecimentos_{ano}.razao_social -- OSCs e demais
# A tabela de estabelecimentos tem várias linhas por cnpj_raiz (um por filial),
# mas a razao_social é a mesma para toda a raiz; por isso agregamos com MAX e
# deduplicamos por cnpj_raiz (evita multiplicar os vínculos no JOIN).
SQL_VINCULOS_EXP2 = """
WITH estab_class AS (
  SELECT e.id_estab,
         CASE
           WHEN r.cnpj_texto IS NOT NULL THEN 'publico'
           WHEN o.cnpj_completo IS NOT NULL THEN 'osc'
           ELSE 'outro_privado'
         END AS tipo_empregador,
         r.esfera, r.poder, r.tipo_adm,
         r.razao_social_tabelao, r.razao_social_entes
  FROM (SELECT DISTINCT id_estab FROM vinculos_v6.tb_vinculos_{ano}
        WHERE uf_ipea = {uf}) e
  LEFT JOIN rfb.tb_ipea_rfb_publicos r ON r.cnpj_texto = e.id_estab
  LEFT JOIN mapa_osc.tb_osc_2026 o ON o.cnpj_completo = e.id_estab
),
estab_nomes AS (
  SELECT e.cnpj_raiz, MAX(e.razao_social) AS razao_social
  FROM estabelecimentos.tb_estabelecimentos_{ano} e
  WHERE e.cnpj_raiz IS NOT NULL
    AND lpad(e.cnpj_raiz::text, 8, '0') IN (
        SELECT DISTINCT cnpj_raiz
        FROM vinculos_v6.tb_vinculos_{ano}
        WHERE uf_ipea = {uf} AND cnpj_raiz IS NOT NULL
    )
  GROUP BY 1
)
SELECT v.ano,
       v.cpf,
       v.id_estab,
       v.cnpj_raiz,
       v.codemun,
       v.uf_ipea,
       v.cbo2002,
       v.clas_cnae20,
       v.natureza_juridica,
       COALESCE(NULLIF(c.razao_social_tabelao, ''),
                NULLIF(c.razao_social_entes, ''),
                NULLIF(en.razao_social, '')) AS razao_social,
       v.rem_ipea,
       v.genero,
       v.raca_cor,
       v.grau_instr,
       v.idade,
       v.data_adm,
       v.data_deslig,
       v.tipo_vinculo,
       v.sit_vinculo,
       v.temp_empr,
       v.emp_31dez,
       c.tipo_empregador,
       c.esfera,
       c.poder,
       c.tipo_adm
FROM vinculos_v6.tb_vinculos_{ano} v
JOIN estab_class c ON c.id_estab = v.id_estab
LEFT JOIN estab_nomes en ON lpad(en.cnpj_raiz::text, 8, '0') = v.cnpj_raiz
WHERE v.uf_ipea = {uf}
  AND c.tipo_empregador IN ({tipos})
"""

COLUNAS_CATEGORY = [
    "id_estab",
    "cnpj_raiz",
    "cbo2002",
    "clas_cnae20",
    "tipo_empregador",
    "esfera",
    "poder",
    "tipo_adm",
]

COLUNAS_INT = [
    "codemun",
    "uf_ipea",
    "genero",
    "raca_cor",
    "grau_instr",
    "idade",
    "tipo_vinculo",
    "sit_vinculo",
    "natureza_juridica",
]


def _normalizar_anos(anos: int | Iterable[int]) -> tuple[int, ...]:
    """Aceita um int ou um iterável de anos e devolve uma tupla ordenada única."""
    if isinstance(anos, int):
        anos = (anos,)
    tup = tuple(sorted({int(a) for a in anos}))
    if not tup:
        raise ValueError("`anos` não pode ser vazio.")
    return tup


def _normalizar_tipos(tipos: tuple[str, ...]) -> str:
    """Valida os tipos de empregador e devolve a string para o IN (...) do SQL."""
    invalidos = set(tipos) - _TIPOS_VALIDOS
    if invalidos:
        raise ValueError(f"Tipos inválidos: {invalidos}. Válidos: {_TIPOS_VALIDOS}")
    return ", ".join(f"'{t}'" for t in tipos)


def _nome_cache(anos: tuple[int, ...], uf_ipea: int, tipos: tuple[str, ...]) -> Path:
    tag_anos = "_".join(str(a) for a in anos)
    tag_tipos = "-".join(tipos)
    return OUTPUTS / f"vinculos_exp2_anos{tag_anos}_uf{uf_ipea}_{tag_tipos}.parquet"


def _query_com_retry(sql: str, tentativas: int = 8, pausa: float = 5.0) -> pd.DataFrame:
    """Executa `query` com retentativas.

    O acesso ao banco (psql10-df) é instável: o TCP connect trava ~60s e então
    falha intermitentemente, voltando a funcionar pouco depois. Como `db.query`
    não define `connect_timeout`, cada falha custa ~60s; daí fazermos poucas
    retentativas com pausa curta — em geral a 1ª ou 2ª já conecta.
    """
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


def _extrair_ano(ano: int, uf_ipea: int, tipos: tuple[str, ...]) -> pd.DataFrame:
    sql = SQL_VINCULOS_EXP2.format(
        ano=ano, uf=uf_ipea, tipos=_normalizar_tipos(tipos)
    )
    return _query_com_retry(sql)


def extrair_vinculos_exp2(
    anos: int | Iterable[int] = 2018,
    uf_ipea: int = UF_PARANA,
    tipos: tuple[str, ...] = ("publico", "osc"),
    usar_cache: bool = True,
) -> pd.DataFrame:
    """Extrai vínculos da RAIS relevantes ao Experimento 2.

    Args:
        anos: ano (int) ou conjunto de anos da RAIS. Vários anos permitem
            rastrear o trânsito de uma mesma pessoa entre estabelecimentos
            ao longo do tempo.
        uf_ipea: código IBGE da UF (default 41 = Paraná).
        tipos: quais tipos de empregador manter. Default apenas `publico` e
            `osc` (população do trânsito OSC<->Estado). Inclua `outro_privado`
            para manter todo o setor privado não-OSC.
        usar_cache: lê de parquet cacheado (gitignored) quando disponível.

    Returns:
        DataFrame com CPF **bruto**, no formato otimizado. Use `salvar_csv`
        para produzir o artefato anonimizado.
    """
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    anos_t = _normalizar_anos(anos)
    cache = _nome_cache(anos_t, uf_ipea, tipos)
    if usar_cache and cache.exists():
        return _otimizar_dtypes(pd.read_parquet(cache))
    partes = [_extrair_ano(ano, uf_ipea, tipos) for ano in anos_t]
    df = pd.concat(partes, ignore_index=True) if len(partes) > 1 else partes[0]
    df = _otimizar_dtypes(df)
    df.to_parquet(cache, index=False)
    return df


def _otimizar_dtypes(df: pd.DataFrame) -> pd.DataFrame:
    """Converte colunas de baixa cardinalidade para category e numéricas para o menor tipo."""
    for col in COLUNAS_CATEGORY:
        if col in df.columns:
            df[col] = df[col].astype("category")
    for col in COLUNAS_INT:
        if col in df.columns and not pd.api.types.is_integer_dtype(df[col]):
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int32")
    if "rem_ipea" in df.columns and not pd.api.types.is_float_dtype(df["rem_ipea"]):
        df["rem_ipea"] = pd.to_numeric(df["rem_ipea"], errors="coerce")
    return df


def hash_cpf(cpf: str | float | None) -> str:
    """Hash determinístico (SHA-256, 16 hex) de um CPF.

    Mesma pessoa -> mesmo hash, preservando o rastreamento de trânsito entre
    anos/estabelecimentos sem expor o CPF real no artefato exportado.
    """
    if cpf is None or (isinstance(cpf, float) and pd.isna(cpf)) or str(cpf) == "":
        return ""
    return hashlib.sha256(str(cpf).strip().encode()).hexdigest()[:16]


def salvar_csv(
    df: pd.DataFrame,
    caminho: str | Path | None = None,
    anonimizar_cpf: bool = True,
) -> Path:
    """Salva o DataFrame em CSV (UTF-8).

    Args:
        df: DataFrame retornado por `extrair_vinculos_exp2`.
        caminho: caminho do CSV. Se None, deriva de outputs/ usando a coluna
            `ano` presente no DataFrame.
        anonimizar_cpf: se True (default), substitui `cpf` pelo hash estável,
            conforme política de privacidade do projeto.

    Returns:
        Caminho do CSV gravado.
    """
    if "cpf" in df.columns and anonimizar_cpf:
        df = df.copy()
        df["cpf"] = df["cpf"].map(hash_cpf)
    if caminho is None:
        OUTPUTS.mkdir(parents=True, exist_ok=True)
        anos = sorted(df["ano"].dropna().unique()) if "ano" in df.columns else []
        tag = "_".join(str(int(a)) for a in anos) if anos else "anos"
        caminho = OUTPUTS / f"vinculos_exp2_{tag}_uf{UF_PARANA}.csv"
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(caminho, index=False, encoding="utf-8")
    return caminho


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--anos",
        type=int,
        nargs="+",
        default=[2018],
        help="Ano(s) da RAIS (default 2018).",
    )
    parser.add_argument("--uf", type=int, default=UF_PARANA, help="Código IBGE da UF.")
    parser.add_argument(
        "--tipos",
        nargs="+",
        default=["publico", "osc"],
        choices=sorted(_TIPOS_VALIDOS),
        help="Tipos de empregador a manter.",
    )
    parser.add_argument("--no-cache", action="store_true", help="Ignorar cache parquet.")
    parser.add_argument(
        "--manter-cpf-bruto",
        action="store_true",
        help="NÃO anonimizar o CPF no CSV (usa apenas em ambiente controlado).",
    )
    args = parser.parse_args()
    print(f"Extraindo RAIS para uf_ipea={args.uf}, anos={args.anos}, tipos={args.tipos}...")
    df = extrair_vinculos_exp2(
        anos=args.anos,
        uf_ipea=args.uf,
        tipos=tuple(args.tipos),
        usar_cache=not args.no_cache,
    )
    print(f"Vínculos: {len(df):,}  | Colunas: {list(df.columns)}")
    out = salvar_csv(df, anonimizar_cpf=not args.manter_cpf_bruto)
    print(f"CSV salvo em: {out}")

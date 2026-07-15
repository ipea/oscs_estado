"""Extração dos vínculos da RAIS classificados por tipo de empregador.

Classificação (prioridade): publico > osc > outro_privado.
- publico : estabelecimento presente em rfb.tb_ipea_rfb_publicos
- osc     : estabelecimento presente em mapa_osc.tb_osc_2026
- outro   : demais (privado sem fins lucrativos não-OSC + privado)

Cache em parquet (gitignored) evita reexecutar a consulta (~3 min).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.data.db import query

_PROJETO_RAIZ = Path(__file__).resolve().parents[2]
OUTPUTS = _PROJETO_RAIZ / "outputs"

SQL_VINCULOS_CLASSIFICADOS = """
WITH estab_class AS (
  SELECT e.id_estab,
         CASE
           WHEN r.cnpj_texto IS NOT NULL THEN 'publico'
           WHEN o.cnpj_completo IS NOT NULL THEN 'osc'
           ELSE 'outro_privado'
         END AS tipo_empregador,
         r.esfera, r.poder, r.tipo_adm
  FROM (SELECT DISTINCT id_estab FROM vinculos_v6.tb_vinculos_{ano}
        WHERE uf_ipea = {uf}) e
  LEFT JOIN rfb.tb_ipea_rfb_publicos r ON r.cnpj_texto = e.id_estab
  LEFT JOIN mapa_osc.tb_osc_2026 o ON o.cnpj_completo = e.id_estab
)
SELECT v.cpf, v.id_estab, v.cbo2002, v.codemun, v.rem_ipea,
       v.genero, v.raca_cor, v.grau_instr, v.natureza_juridica,
       c.tipo_empregador, c.esfera, c.poder, c.tipo_adm
FROM vinculos_v6.tb_vinculos_{ano} v
JOIN estab_class c ON c.id_estab = v.id_estab
WHERE v.uf_ipea = {uf}
"""

COLUNAS_CATEGORY = [
    "id_estab", "cbo2002", "tipo_empregador",
    "esfera", "poder", "tipo_adm",
]


def extrair_vinculos(ano: int = 2018, uf_ipea: int = 53, usar_cache: bool = True) -> pd.DataFrame:
    """Extrai vínculos classificados por tipo de empregador para um ano e UF.

    Args:
        ano: ano da RAIS (tabela particionada vinculos_v6.tb_vinculos_{ano}).
        uf_ipea: código IBGE da UF (53 = DF).
        usar_cache: se True, lê de parquet cacheado quando disponível.

    Returns:
        DataFrame com vínculos rotulados (tipo_empregador, esfera, poder, ...).
    """
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    cache = OUTPUTS / f"vinculos_{ano}_uf{uf_ipea}.parquet"

    if usar_cache and cache.exists():
        df = pd.read_parquet(cache)
        return _otimizar_dtypes(df)

    sql = SQL_VINCULOS_CLASSIFICADOS.format(ano=ano, uf=uf_ipea)
    df = query(sql)
    df = _otimizar_dtypes(df)
    df.to_parquet(cache, index=False)
    return df


def _otimizar_dtypes(df: pd.DataFrame) -> pd.DataFrame:
    """Converte colunas de baixa cardinalidade para category e numéricas para o menor tipo."""
    for col in COLUNAS_CATEGORY:
        if col in df.columns:
            df[col] = df[col].astype("category")
    for col in ["rem_ipea"]:
        if col in df.columns and not pd.api.types.is_float_dtype(df[col]):
            df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in ["genero", "raca_cor", "grau_instr", "natureza_juridica", "codemun"]:
        if col in df.columns and not pd.api.types.is_integer_dtype(df[col]):
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int32")
    return df


def buscar_nomes_estabelecimentos(id_estabs: list[str]) -> dict[str, str]:
    """Retorna {id_estab: nome} buscando em rfb (públicos) e estabelecimentos (RAIS)."""
    if not id_estabs:
        return {}
    from src.data.db import query as _query

    nomes: dict[str, str] = {}
    pub = _query(
        """
        SELECT cnpj_texto, COALESCE(NULLIF(razao_social_tabelao, ''),
                                    NULLIF(razao_social_entes, '')) AS nome
        FROM rfb.tb_ipea_rfb_publicos
        WHERE cnpj_texto = ANY(%s)
        """,
        (id_estabs,),
    )
    for _, row in pub.iterrows():
        nomes[str(row["cnpj_texto"])] = row["nome"]
    faltam = [e for e in id_estabs if e not in nomes]
    if faltam:
        osc = _query(
            """
            SELECT s.cnpj_completo, max(e.razao_social) AS nome
            FROM estabelecimentos.tb_estabelecimentos_2018 e
            JOIN mapa_osc.tb_osc_2026 s
              ON left(s.cnpj_completo, 8) = lpad(e.cnpj_raiz::text, 8, '0')
            WHERE s.cnpj_completo = ANY(%s)
            GROUP BY s.cnpj_completo
            """,
            (faltam,),
        )
        for _, row in osc.iterrows():
            nomes[str(row["cnpj_completo"])] = row["nome"]
    return nomes

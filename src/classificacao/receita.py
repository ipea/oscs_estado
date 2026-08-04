"""Bloco D — enriquecimento do universo com o cadastro da Receita Federal.

Left join: o CNPJ sem cadastro na Receita continua na base, com as colunas em
``NA`` e a perda declarada. A cobertura entra no relatório porque o passo 3 da
cascata (CNAE) depende dela.

A natureza jurídica chega por **duas vias**: a da RAIS (que definiu a esfera
no Bloco C) e a do cadastro da Receita. Divergir entre elas não é ruido — é
exatamente onde a definição de órgão público é ambígua, o que o roteiro manda
documentar. Reportada, nunca resolvida em silêncio.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.classificacao.auditoria import AuditLog, novo_log, registrar
from src.classificacao.esquema import exigir_chave_texto, exigir_chave_unica, exigir_colunas, exigir_nao_vazio

COLS_RFB = [
    "cnpj_estab", "razao_social", "nome_fantasia", "cnae_principal",
    "cnae_secundarios", "natureza_juridica", "situacao_cadastral",
]


def ler_receita(caminho: str | Path, colunas: list[str] | None = None) -> pd.DataFrame:
    """Lê o cadastro da Receita Federal.

    Args:
        caminho: CSV com cnpj_estab (14 dígitos) e colunas de cadastro.
        colunas: subconjunto a reter. Default: :data:`COLS_RFB`.

    Raises:
        EsquemaError: se faltar coluna, 0 linha ou chave não-texto/única.
    """
    cols = colunas if colunas is not None else COLS_RFB
    chr_cols = [c for c in cols if c in {"cnpj_estab", "cnae_principal", "cnae_secundarios",
                                          "natureza_juridica", "situacao_cadastral"}]
    d = pd.read_csv(
        caminho,
        usecols=cols,
        dtype={c: str for c in chr_cols},
        keep_default_na=False,
        na_values=["NA", ""],
    )
    exigir_colunas(d, cols, "receita")
    exigir_nao_vazio(d, "receita")
    exigir_chave_texto(d, "cnpj_estab", 14, "receita")
    # CNAE de 7 dígitos, também com zero à esquerda em algumas divisões.
    if "cnae_principal" in cols:
        exigir_chave_texto(d, "cnae_principal", 7, "receita")
    exigir_chave_unica(d, "cnpj_estab", "receita")
    return d[cols].reset_index(drop=True)


def enriquecer_universo(
    universo: pd.DataFrame,
    rfb: pd.DataFrame,
    log: AuditLog | None = None,
) -> dict:
    """Left join universo ← RFB; reporta divergência de NJ entre RAIS e Receita.

    A NJ chega por duas vias — a da RAIS, que definiu a esfera no Bloco C, e a
    do cadastro da Receita. Divergir entre elas é exatamente onde a definição
    de órgão público é ambígua. Reportada, nunca resolvida em silêncio.
    """
    if log is None:
        log = novo_log()
    n0 = len(universo)
    # Suffix _rfb para a NJ da Receita, evitando sobrescrever a da RAIS.
    u = universo.merge(rfb, on="cnpj_estab", how="left", suffixes=("", "_rfb"))
    registrar(log, "blocoD: juncao com a Receita", "cnpj", n0, len(u), "igual")
    registrar(
        log, "blocoD: com cadastro na Receita", "cnpj",
        len(u), int(u["razao_social"].notna().sum()), "reduz",
    )
    exigir_chave_unica(u, "cnpj_estab", "universo enriquecido")

    divergencias_nj = pd.DataFrame()
    if "natureza_juridica" in u.columns and "natureza_juridica_rfb" in u.columns:
        mask = u["natureza_juridica_rfb"].notna() & (u["natureza_juridica"] != u["natureza_juridica_rfb"])
        if mask.any():
            divergencias_nj = (
                u[mask]
                .groupby(["natureza_juridica", "natureza_juridica_rfb"])
                .size().reset_index(name="N")
            )
        registrar(
            log, "blocoD: natureza juridica concordante entre RAIS e Receita", "cnpj",
            int(u["natureza_juridica_rfb"].notna().sum()),
            int((u["natureza_juridica_rfb"].notna() & (u["natureza_juridica"] == u["natureza_juridica_rfb"])).sum()),
            "reduz",
        )
    return {"universo": u.reset_index(drop=True), "divergencias_nj": divergencias_nj}

"""Bloco C — universo de CNPJs públicos.

O universo é construído por **duas vias independentes** e a divergência entre
elas é informação, não ruído:

1. **Via Atlas** (:func:`ler_universo_atlas`): lista explícita de CNPJs do
   Atlas do Estado Brasileiro.
2. **Via RAIS** (:func:`reconstruir_universo`): CNPJs cuja natureza jurídica
   está no mapa de NJ públicas, com a esfera derivada do mapa e a UF derivada
   do código IBGE do município.

:func:`comparar_universos` faz a união das duas e marca a origem de cada CNPJ
(``ambos``, ``so_atlas``, ``so_reconstrucao``). Nenhum lado é descartado: CNPJ
só do Atlas ganha ``esfera='nao_classificada'`` como **categoria**, nunca
silenciado.

Princípios portados do código R auditado:

* Inconsistência de NJ no mesmo CNPJ (duas NJs no mesmo ano) é resolvida pela
  de maior massa de vínculos, e o caso é reportado em ``ambiguos`` — não
  escondido.
* UF em ``NA`` (código IBGE inválido) é reportada em ``municipios_invalidos``,
  não silenciada.
* NJ na RAIS que não casa o mapa (código legado fora da tabela Concla vigente)
  é reportada em ``nj_sem_mapa`` — achado do teste contra CNES/PE real.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd

from src.classificacao.auditoria import AuditLog, registrar
from src.classificacao.esquema import (
    exigir_chave_texto,
    exigir_chave_unica,
    exigir_colunas,
    exigir_nao_vazio,
)
from src.classificacao.erros import MapaNJError

ESFERAS = ["federal", "estadual", "municipal", "outra"]

# Tabela IBGE estável desde 1988 (criação do Tocantins). Os dois primeiros
# dígitos do código de município (7 dígitos) identificam a UF.
UF_IBGE = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP",
    "17": "TO", "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB",
    "26": "PE", "27": "AL", "28": "SE", "29": "BA", "31": "MG", "32": "ES",
    "33": "RJ", "35": "SP", "41": "PR", "42": "SC", "43": "RS", "50": "MS",
    "51": "MT", "52": "GO", "53": "DF",
}


def uf_do_municipio(municipio: pd.Series) -> pd.Series:
    """Deriva UF dos dois primeiros dígitos do código IBGE de município.

    Código desconhecido vira ``NA`` declarado, não UF errada. Quem chama é
    responsável por contar os NAs e reportá-los (ver ``municipios_invalidos``).
    """
    s = municipio.astype(str).str.slice(0, 2)
    return s.map(UF_IBGE)  # NA para códigos fora do mapa


def ler_mapa_nj(caminho: str | Path) -> pd.DataFrame:
    """Lê o mapa de natureza jurídica → esfera.

    O mapa **não vem embutido** de propósito: a tabela Concla muda entre
    versões, e chutar um código aqui produziria esfera errada em silêncio.

    Args:
        caminho: arquivo CSV com colunas ``natureza_juridica`` (4 dígitos,
            texto) e ``esfera``.

    Raises:
        EsquemaError: se faltar coluna, tiver 0 linha ou chave não-texto/única.
        MapaNJError: se houver esfera fora do domínio fechado.
    """
    m = pd.read_csv(caminho, dtype=str, keep_default_na=False, na_values=["NA", ""])
    exigir_colunas(m, ["natureza_juridica", "esfera"], "mapa_nj")
    exigir_nao_vazio(m, "mapa_nj")
    exigir_chave_texto(m, "natureza_juridica", 4, "mapa_nj")
    exigir_chave_unica(m, "natureza_juridica", "mapa_nj")
    fora = sorted(set(m["esfera"].dropna()) - set(ESFERAS))
    if fora:
        raise MapaNJError(
            f"esfera fora do dominio {{{', '.join(ESFERAS)}}}: {', '.join(fora)}"
        )
    return m


def ler_universo_atlas(caminho: str | Path, coluna: str = "cnpj_estab") -> pd.DataFrame:
    """Lê a lista de CNPJs do Atlas do Estado Brasileiro.

    Só precisa do CNPJ; colunas adicionais são ignoradas de forma declarada.
    """
    a = pd.read_csv(
        caminho,
        usecols=[coluna],
        dtype={coluna: str},
        keep_default_na=False,
        na_values=["NA", ""],
    )
    exigir_colunas(a, [coluna], "atlas")
    exigir_nao_vazio(a, "atlas")
    a = a.rename(columns={coluna: "cnpj_estab"})
    exigir_chave_texto(a, "cnpj_estab", 14, "atlas")
    return a[["cnpj_estab"]].drop_duplicates(ignore_index=True)


def reconstruir_universo(
    rais: pd.DataFrame,
    mapa_nj: pd.DataFrame,
    log: Optional[AuditLog] = None,
) -> dict:
    """Reconstrói o universo pela NJ da própria RAIS, cruzada com o mapa.

    Um estabelecimento com duas NJs no mesmo ano é inconsistência do registro:
    resolvida pela de maior massa de vínculos, com o caso reportado em
    ``ambiguos`` (não escondido).

    Returns:
        Dicionário com:

        * ``universo``: DataFrame com ``cnpj_estab``, ``natureza_juridica``,
          ``esfera`` e, se houver ``municipio`` na RAIS, também ``uf``.
        * ``ambiguos``: CNPJs com mais de uma NJ na RAIS.
        * ``municipios_invalidos``: contagens por código IBGE que não casa UF.
        * ``nj_sem_mapa``: NJs na RAIS fora do mapa (códigos legados). Vazio
          se o mapa cobre tudo; não-vazio é o achado do teste CNES/PE real.
    """
    exigir_colunas(rais, ["cnpj_estab", "natureza_juridica"], "rais")
    if log is None:
        from src.classificacao.auditoria import novo_log
        log = novo_log()
    tem_mun = "municipio" in rais.columns

    # Conta por (cnpj, nj, [municipio]) e resolve ambiguidade por maior massa.
    grupo_cols = ["cnpj_estab", "natureza_juridica"] + (["municipio"] if tem_mun else [])
    cont = rais.groupby(grupo_cols, dropna=False).size().reset_index(name="N")
    ambiguos = (
        cont.groupby("cnpj_estab")["natureza_juridica"]
        .nunique()
        .reset_index(name="n")
    )
    ambiguos = ambiguos[ambiguos["n"] > 1][["cnpj_estab"]]

    # Para cada CNPJ, fica com a NJ de maior N (desempate por NJ asc -> ordem total).
    cont = cont.sort_values(["cnpj_estab", "N", "natureza_juridica"], ascending=[True, False, True])
    nj = cont.drop_duplicates("cnpj_estab", keep="first").copy()

    # merge() e não nj[mapa_nj]: explícito para evitar armadilha escopo/símbolo.
    cols = ["cnpj_estab", "natureza_juridica"] + (["municipio"] if tem_mun else [])
    u = nj[cols].merge(mapa_nj, on="natureza_juridica", how="inner")
    u = u[cols + ["esfera"]].copy()

    municipios_invalidos = pd.DataFrame()
    if tem_mun:
        u["uf"] = uf_do_municipio(u["municipio"])
        # UF em NA = código IBGE que não existe. Vira coluna vazia na entrega
        # se não for reportado — declarado, aponta o arquivo errado.
        invalidos = u[u["uf"].isna()]
        if not invalidos.empty:
            municipios_invalidos = (
                invalidos.groupby("municipio").size().reset_index(name="N")
            )
        registrar(
            log, "blocoC: municipios com UF reconhecida", "cnpj",
            len(u), int((~u["uf"].isna()).sum()), "reduz",
        )

    registrar(
        log, "blocoC: estabelecimentos na RAIS", "cnpj",
        rais["cnpj_estab"].nunique(), len(u), "reduz",
    )
    exigir_nao_vazio(u, "universo reconstruido")
    exigir_chave_unica(u, "cnpj_estab", "universo reconstruido")

    nj_sem_mapa = (
        nj[~nj["natureza_juridica"].isin(mapa_nj["natureza_juridica"])]
        .groupby("natureza_juridica").size().reset_index(name="N")
    )

    return {
        "universo": u.reset_index(drop=True),
        "ambiguos": ambiguos.reset_index(drop=True),
        "municipios_invalidos": municipios_invalidos.reset_index(drop=True),
        "nj_sem_mapa": nj_sem_mapa.reset_index(drop=True),
    }


def comparar_universos(
    atlas: pd.DataFrame,
    reconstruido: pd.DataFrame,
    log: Optional[AuditLog] = None,
) -> dict:
    """Faz a união Atlas ∪ reconstrução e marca a origem de cada CNPJ.

    CNPJ só do Atlas (sem esfera derivada) vira ``esfera='nao_classificada'``
    — **categoria**, nunca descarte. As divergências entre as listas marcam
    onde a definição de órgão público é ambígua (relatório, não ruído).
    """
    if log is None:
        from src.classificacao.auditoria import novo_log
        log = novo_log()
    exigir_colunas(atlas, ["cnpj_estab"], "atlas")
    exigir_colunas(reconstruido, ["cnpj_estab"], "reconstruido")

    a = atlas[["cnpj_estab"]].drop_duplicates().assign(no_atlas=True)
    # Se reconstruido traz esfera (ou outras colunas), elas vêm no merge.
    r_cols = ["cnpj_estab"] + [c for c in reconstruido.columns if c != "cnpj_estab"]
    r = reconstruido.drop_duplicates(subset=["cnpj_estab"])[r_cols].assign(no_reconstrucao=True)
    u = a.merge(r, on="cnpj_estab", how="outer")
    # fillna(False) em Series bool gera dtype object (mistura True/False); converte
    # explicitamente para bool porque np.select exige arrays booleanos.
    u["no_atlas"] = u["no_atlas"].fillna(False).astype(bool)
    u["no_reconstrucao"] = u["no_reconstrucao"].fillna(False).astype(bool)

    # fcase equivalente: numpy.select em ordem estrito (primeiro que casa vence).
    import numpy as np
    cond_ambos = (u["no_atlas"] & u["no_reconstrucao"]).to_numpy(dtype=bool)
    cond_so_atlas = u["no_atlas"].to_numpy(dtype=bool)
    u["origem"] = np.select(
        [cond_ambos, cond_so_atlas],
        ["ambos", "so_atlas"],
        default="so_reconstrucao",
    )
    # Esfera do lado reconstrução; CNPJ só do Atlas ganha categoria.
    if "esfera" not in u.columns:
        u["esfera"] = pd.NA
    u["esfera"] = u["esfera"].fillna("nao_classificada")
    u = u.drop(columns=["no_atlas", "no_reconstrucao"])

    registrar(log, "blocoC: uniao dos dois universos", "cnpj", len(a), len(u), "aumenta")
    registrar(
        log, "blocoC: presentes nas duas listas", "cnpj",
        len(u), int((u["origem"] == "ambos").sum()), "reduz",
    )
    exigir_chave_unica(u, "cnpj_estab", "universo")

    resumo = u.groupby(["origem", "esfera"], dropna=False).size().reset_index(name="N")
    return {"universo": u.reset_index(drop=True), "resumo": resumo}

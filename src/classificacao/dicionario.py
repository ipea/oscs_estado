"""Bloco E — dicionário de CBO para função de governo.

Lê o dicionário CSV e mede a cobertura do dicionário contra a massa de famílias
de CBO na RAIS. O critério de parada é declarado: **faltantes dentro dos 90%
da massa** derrubam o pipeline, em vez de seguir classificando com buracos.

Princípios portados do código R auditado:

* Domínio fechado para ``tipo`` (``marcadora``/``transversal``/``indefinida``).
  ``"Marcadora"`` ou ``"marcadoras"`` sairia calado do numerador — defeito
  catastrófico que a guarda pega.
* Marcadora exige ``funcao_mog``; transversal/indefinida exigem ``funcao_mog``
  ausente. Sem isso, uma família transversal com função assignada entraria
  como marcadora e adulteraria o vetor de composição.
* Proveniência da revisão manual: ``revisor`` e ``data`` obrigatórios.
* Cobertura: o critério de parada é por **massa acumulada**, não por contagem
  de famílias. Uma família rara fora do dicionário não derruba o pipeline; uma
  família grande dentro dos 90% que falta, sim.
* Ordem total no desempate (``-N, cbo_familia``): sem isso, o ponto de corte
  do limiar muda com a permutação das linhas (N2).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd

from src.classificacao.auditoria import AuditLog, novo_log, registrar
from src.classificacao.esquema import exigir_chave_texto, exigir_chave_unica, exigir_colunas, exigir_nao_vazio
from src.classificacao.erros import BlocoError, DicionarioError

TIPOS_CBO = ["marcadora", "transversal", "indefinida"]


def ler_dicionario(caminho: str | Path) -> pd.DataFrame:
    """Lê o dicionário CBO → função de governo.

    O separador pode ser ``,`` ou ``;`` (a branch R usa ``;`` para
    ``cbo_funcao.csv``); detectamos pelo que casa o cabeçalho.

    Raises:
        EsquemaError: se faltar coluna, 0 linha, chave não-texto/única.
        DicionarioError: se ``tipo`` está fora do domínio, marcadora sem
            função ou transversal/indefinida com função assignada.
    """
    # Tenta ',' primeiro; se não casar colunas, tenta ';'. engine='pyarrow'
    # detecta linhas com mais campos que o header (o engine 'python' do pandas
    # 3.0 silenciosamente redistribui os campos).
    try:
        d = pd.read_csv(
            caminho, dtype=str, keep_default_na=False, na_values=["NA", ""],
            engine="pyarrow",
        )
    except pd.errors.ParserError as e:
        raise DicionarioError(
            f"o arquivo tem linhas com mais campos que o header. Detalhe: {e}"
        )
    if "cbo_familia" not in d.columns:
        try:
            d = pd.read_csv(
                caminho, sep=";", dtype=str, keep_default_na=False,
                na_values=["NA", ""], engine="pyarrow",
            )
        except pd.errors.ParserError as e:
            raise DicionarioError(
                f"o arquivo tem linhas com mais campos que o header. Detalhe: {e}"
            )
    exigir_colunas(d, ["cbo_familia", "descricao", "funcao_mog", "tipo", "revisor", "data"], "dicionario")
    for cc in ["funcao_mog", "tipo", "revisor", "data"]:
        if d[cc].dtype == object:
            d[cc] = d[cc].astype("string")
    # string vazia -> NA para uniformizar.
    for cc in ["funcao_mog", "revisor", "data"]:
        d[cc] = d[cc].where(d[cc].fillna("").str.len() > 0, other=pd.NA)
    exigir_nao_vazio(d, "dicionario")
    exigir_chave_texto(d, "cbo_familia", 4, "dic")
    exigir_chave_unica(d, "cbo_familia", "dic")

    fora = sorted(set(d["tipo"].dropna()) - set(TIPOS_CBO))
    if fora:
        raise DicionarioError(
            f"tipo fora do dominio {{{', '.join(TIPOS_CBO)}}}: {', '.join(fora)}"
        )

    # Marcadora exige função; transversal/indefinida exigem função ausente.
    marc_sem_funcao = d[(d["tipo"] == "marcadora") & d["funcao_mog"].isna()]
    if not marc_sem_funcao.empty:
        raise DicionarioError(
            f"%d familia(s) marcadora(s) sem funcao_mog: %s"
            % (len(marc_sem_funcao), marc_sem_funcao["cbo_familia"].head(5).tolist())
        )
    nao_marc_com_funcao = d[(d["tipo"] != "marcadora") & d["funcao_mog"].notna()]
    if not nao_marc_com_funcao.empty:
        raise DicionarioError(
            f"%d familia(s) nao marcadora(s) com funcao_mog: %s"
            % (len(nao_marc_com_funcao), nao_marc_com_funcao["cbo_familia"].head(5).tolist())
        )

    # Proveniência da revisão manual: revisor e data obrigatórios.
    sem_rev = d[d["revisor"].isna() | d["data"].isna()]
    if not sem_rev.empty:
        raise DicionarioError(
            f"%d familia(s) sem revisor ou data: %s"
            % (len(sem_rev), sem_rev["cbo_familia"].head(5).tolist())
        )
    return d.reset_index(drop=True)


def cobertura_dicionario(
    rais: pd.DataFrame,
    dic: pd.DataFrame,
    limiar: float = 0.90,
    log: Optional[AuditLog] = None,
) -> dict:
    """Mede a cobertura do dicionário contra a massa de CBOs da RAIS.

    Critério de parada: **faltantes dentro dos 90% da massa** derrubam. Uma
    família grande dentro dos 90% que falta no dicionário é erro; uma família
    rara fora dos 90% não derruba.

    Args:
        rais: DataFrame com ``cbo`` (6 dígitos) ou ``cbo_familia`` (4 dígitos).
            Se tiver ``cbo``, deriva ``cbo_familia = cbo.str.slice(0, 4)``.
        dic: dicionário lido por :func:`ler_dicionario`.
        limiar: fração da massa que deve estar coberta (default 0.90).
        log: se fornecido, registra cobertura.

    Raises:
        EsquemaError: se ``rais`` não tiver ``cbo`` nem ``cbo_familia``.
        BlocoError: se houver família faltante dentro do limiar de massa.
    """
    if log is None:
        log = novo_log()
    exigir_colunas(rais, ["cbo"], "rais")
    rais = rais.copy()
    rais["cbo_familia"] = rais["cbo"].str.slice(0, 4)
    # substr("") devolve "" e não NA: sem len()>0, a família vazia entra na massa.
    massa = (
        rais[rais["cbo_familia"].notna() & (rais["cbo_familia"].str.len() > 0)]
        .groupby("cbo_familia").size().reset_index(name="N")
        .sort_values(["N", "cbo_familia"], ascending=[False, True])
        .reset_index(drop=True)
    )
    exigir_nao_vazio(massa, "massa de familias de CBO")
    massa["acum"] = massa["N"].cumsum() / massa["N"].sum()
    # shift com fill=0: inclui a familia que cruza o limiar.
    massa["acum_ant"] = massa["acum"].shift(1, fill_value=0.0)

    # Anti-join: massa[~massa.isin(dic)]. massa[dic] devolveria as linhas do
    # dicionário e o critério passaria com qualquer dicionário, inclusive vazio.
    faltantes = massa[~massa["cbo_familia"].isin(dic["cbo_familia"])]
    faltantes = faltantes[faltantes["acum_ant"] < limiar].copy()

    registrar(log, "blocoE: familias na RAIS", "familias", len(massa), len(massa), "igual")
    registrar(
        log, "blocoE: familias cobertas pelo dicionario", "familias",
        len(massa), int(massa["cbo_familia"].isin(dic["cbo_familia"]).sum()), "qualquer",
    )

    if not faltantes.empty:
        maiores = ", ".join(
            f"{r['cbo_familia']} (n={int(r['N'])})"
            for _, r in faltantes.head(5).iterrows()
        )
        raise BlocoError(
            f"%d familia(s) sem classificacao dentro dos %.0f%% da massa.\n"
            f"  Maiores pendencias: %s"
            % (len(faltantes), 100 * limiar, maiores)
        )
    return {"massa": massa, "faltantes": faltantes}

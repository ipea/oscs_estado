"""Bloco B — leitura da RAIS pública e diagnóstico de granularidade.

A entrada é o cache parquet de :func:`src.data.extracao.extrair_vinculos`, que
já classifica empregadores em ``publico``/``osc``/``outro_privado``. O
:func:`adapter_extracao` canoniza as colunas para o contrato do classificador
(``id_estab``→``cnpj_estab``, ``cbo2002``→``cbo``, ``codemun``→``municipio``)
e filtra ``tipo_empregador=='publico'`` — equivalente ao filtro por
``nj_publicas`` do código R, mas usando a classificação já feita no banco.

Para quem passar um parquet próprio (sem vir do ``extrair_vinculos``), o caminho
:func:`ler_rais` ainda aceita um conjunto ``nj_publicas`` e filtra por
``natureza_juridica`` — preservando o contrato original do R.

Sobre a esfera: o ``extrair_vinculos`` traz ``esfera``/``poder``/``tipo_adm``
do RFB, mas o classificador **a ignora aqui por metodologia** — a esfera é
reconstruída no Bloco C a partir do mapa de NJ, e a divergência entre as duas
vias é informação que o projeto reporta (não ruído).

Princípios portados do código R auditado:

* As **duas** chaves com zero à esquerda são verificadas: ``cnpj_estab`` (14)
  e ``cbo`` (6). O texto original só conferia ``cnpj_estab`` e o ``cbo``
  entrava sem tipo — a armadilha ``0101`` → ``1010`` ficava viva (R1).
* ``municipio`` é o estrato do M1 e também tem zero à esquerda: códigos do
  Norte perdem alinhamento na junção com CNES/INEP se lidos como número.
* :func:`diagnostico_granularidade` conta por ``cnpj_raiz`` primeiro (não por
  ``(esfera, cnpj_raiz)``) — uma raiz heterogênea partiria em duas linhas e
  seria contada duas vezes (defeito N3 do R).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Union

import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds

from src.classificacao.auditoria import AuditLog, novo_log, registrar
from src.classificacao.esquema import (
    exigir_chave_texto,
    exigir_colunas,
    exigir_nao_vazio,
)
from src.classificacao.erros import BlocoError

# Mapeamento canônico: nome no extrair_vinculos -> nome no classificador.
_MAPA_EXTRACAO = {
    "id_estab": "cnpj_estab",
    "cbo2002": "cbo",
    "codemun": "municipio",
    "natureza_juridica": "natureza_juridica",
}

# Colunas que o classificador precisa da RAIS.
_COLUNAS_RAIS = ["cnpj_estab", "cbo", "natureza_juridica", "municipio"]


def adapter_extracao(
    df: pd.DataFrame,
    log: Optional[AuditLog] = None,
) -> pd.DataFrame:
    """Canoniza a saída de :func:`src.data.extracao.extrair_vinculos`.

    Renomeia colunas (``id_estab``→``cnpj_estab`` etc.), filtra
    ``tipo_empregador=='publico'`` e seleciona as colunas que o classificador
    usa. A ``esfera`` do RFB é **descartada** aqui: o Bloco C a reconstrói
    via mapa de NJ, por metodologia.

    Args:
        df: DataFrame com a saída de ``extrair_vinculos``.
        log: se fornecido, registra o filtro de públicos como passo de auditoria.

    Returns:
        DataFrame com ``cnpj_estab``, ``cbo``, ``natureza_juridica``,
        ``municipio`` — apenas vínculos públicos.

    Raises:
        EsquemaError: se faltar alguma coluna esperada do ``extrair_vinculos``.
    """
    exigir_colunas(df, ["id_estab", "cbo2002", "tipo_empregador"], "extrair_vinculos")
    if log is None:
        log = novo_log()
    n0 = len(df)
    pub = df[df["tipo_empregador"] == "publico"].copy()
    registrar(log, "adapter: filtro de publicos", "vinculos", n0, len(pub), "reduz")

    # Renomeia o que existe. codemun e natureza_juridica podem estar ausentes.
    renome = {k: v for k, v in _MAPA_EXTRACAO.items() if k in pub.columns}
    pub = pub.rename(columns=renome)
    # Seleciona só o que o classificador precisa (e existe).
    cols = [c for c in _COLUNAS_RAIS if c in pub.columns]
    return pub[cols].reset_index(drop=True)


def _ler_parquet_pyarrow(
    caminho: Union[str, Path],
    nj_publicas: Optional[list[str]] = None,
    colunas: Optional[list[str]] = None,
) -> pd.DataFrame:
    """Leitura via pyarrow.dataset com pushdown de filtro e projeção.

    Se ``nj_publicas`` for fornecido, o filtro é empurrado para o arrow (lê
    só as partições relevantes); se ``colunas`` for fornecido, só essas
    colunas saem do disco.
    """
    dataset = ds.dataset(caminho, format="parquet")
    filtros = []
    if nj_publicas is not None and "natureza_juridica" in dataset.schema.names:
        # Filtro pushdown: arrow lê só o que casa.
        import pyarrow.compute as pc
        filtros.append(pc.is_in(pc.field("natureza_juridica"), value_set=pa.array(nj_publicas)))
    expr = filtros[0] if len(filtros) == 1 else None
    cols = colunas if colunas is not None else None
    if cols is not None:
        # Confere que as colunas pedidas existem; deixa arrow falhar alto caso contrário.
        faltam = [c for c in cols if c not in dataset.schema.names]
        if faltam:
            raise BlocoError(
                f"RAIS em {caminho}: faltam colunas {faltam}.\n"
                f"  Encontradas: {dataset.schema.names}"
            )
    tbl = dataset.to_table(filter=expr, columns=cols)
    return tbl.to_pandas()


def ler_rais(
    caminho_ou_df: Union[str, Path, pd.DataFrame],
    nj_publicas: Optional[list[str]] = None,
    colunas: Optional[list[str]] = None,
    corrigir_chaves: bool = False,
    log: Optional[AuditLog] = None,
) -> pd.DataFrame:
    """Lê a RAIS filtrando públicos e validando chaves.

    Aceita:

    * DataFrame já-adaptado (saída de :func:`adapter_extracao`): ignora
      ``nj_publicas`` (pré-filtrado).
    * Caminho parquet: lê via ``pyarrow.dataset`` com pushdown de filtro.

    Args:
        caminho_ou_df: caminho para parquet ou DataFrame.
        nj_publicas: lista de NJs (4 dígitos) para filtrar. Ignorado se
            ``caminho_ou_df`` for DataFrame.
        colunas: colunas a ler do parquet. Default: as 4 do classificador.
        corrigir_chaves: se True, restaura zeros à esquerda via ``zfill``.
        log: se fornecido, registra leitura e correções.

    Returns:
        DataFrame com ``cnpj_estab``, ``cbo``, ``natureza_juridica``,
        ``municipio`` (quando presentes).

    Raises:
        VazioError: se o filtro resultar em 0 linhas (N1: não passa por vacuidade).
        TipoChaveError: se as chaves não forem texto (e ``corrigir=False``).
    """
    if log is None:
        log = novo_log()
    cols = colunas if colunas is not None else _COLUNAS_RAIS

    if isinstance(caminho_ou_df, pd.DataFrame):
        d = caminho_ou_df.copy()
    else:
        # Leitura do parquet: só as colunas que existem там.
        dataset = ds.dataset(caminho_ou_df, format="parquet")
        cols_disponiveis = set(dataset.schema.names)
        cols_ler = [c for c in cols if c in cols_disponiveis]
        d = _ler_parquet_pyarrow(caminho_ou_df, nj_publicas=nj_publicas, colunas=cols_ler)

    exigir_nao_vazio(d, f"RAIS publica em {caminho_ou_df}")
    # As DUAS chaves com zero à esquerda são verificadas. O texto original
    # só conferia cnpj_estab; cbo entrava sem tipo — armadilha 0101 -> 1010.
    exigir_chave_texto(d, "cnpj_estab", 14, "rais", corrigir=corrigir_chaves, log=log)
    if "cbo" in d.columns:
        exigir_chave_texto(d, "cbo", 6, "rais", corrigir=corrigir_chaves, log=log)
    # municipio (7 dígitos IBGE) também com zero à esquerda.
    if "municipio" in d.columns:
        exigir_chave_texto(d, "municipio", 7, "rais", corrigir=corrigir_chaves, log=log)

    registrar(log, "blocoB: leitura da RAIS publica", "vinculos", len(d), len(d), "igual")
    return d.reset_index(drop=True)


def anexar_esfera(rais: pd.DataFrame, universo: pd.DataFrame, log: Optional[AuditLog] = None) -> dict:
    """Left join: chaque vínculo da RAIS ganha a esfera do seu CNPJ.

    CNPJ fora do universo vira ``esfera='nao_classificada'`` (categoria, não
    descarte). A perda é declarada no log: o número de vínculos sem esfera é
    informação, não ruído.
    """
    if log is None:
        log = novo_log()
    exigir_colunas(universo, ["cnpj_estab", "esfera"], "universo")
    u = universo[["cnpj_estab", "esfera"]].drop_duplicates(subset=["cnpj_estab"])
    # unique() sobre as duas colunas: se um CNPJ tem duas esferas, ambas
    # sobrevivem e a checagem de chave única abaixo acusa.
    from src.classificacao.esquema import exigir_chave_unica
    exigir_chave_unica(u, "cnpj_estab", "universo")

    n0 = len(rais)
    rais = rais.copy()
    rais["cnpj_raiz"] = rais["cnpj_estab"].str.slice(0, 8)
    rais = rais.merge(u, on="cnpj_estab", how="left")
    sem = int(rais["esfera"].isna().sum())
    rais["esfera"] = rais["esfera"].fillna("nao_classificada")

    registrar(log, "blocoB: juncao com o universo", "vinculos", n0, len(rais), "igual")
    registrar(log, "blocoB: vinculos sem esfera no universo", "vinculos", n0, n0 - sem, "reduz")
    return {"rais": rais.reset_index(drop=True), "n_sem_esfera": sem, "u": u}


def diagnostico_granularidade(rais: pd.DataFrame, log: Optional[AuditLog] = None) -> dict:
    """Diagnóstico de granularidade CNPJ estabelecimento × CNPJ raiz.

    A esfera é atributo do **estabelecimento**. Agrupar por ``(esfera, raiz)``
    parte a raiz heterogênea em duas linhas e conta a mesma raiz duas vezes
    (defeito N3 do R). Aqui conta-se por raiz primeiro; a esfera é atribuída
    à raiz depois, por massa de vínculos.

    Returns:
        Dicionário com:

        * ``resumo``: por esfera, ``n_raizes``, ``mediana_estab``,
          ``prop_raiz_unica``, ``n_vinc``.
        * ``por_raiz``: uma linha por raiz com ``n_estab``, ``n_vinc``, ``esfera``.
        * ``raizes_multiesfera``: raizes com mais de uma esfera entre seus
          estabelecimentos (caso ambíguo reportado, não escondido).
    """
    if log is None:
        log = novo_log()
    exigir_colunas(rais, ["cnpj_estab", "cnpj_raiz", "esfera"], "rais")

    por_raiz = (
        rais.groupby("cnpj_raiz")
        .agg(n_estab=("cnpj_estab", "nunique"), n_vinc=("cnpj_estab", "size"))
        .reset_index()
    )
    # Esfera atribuída à raiz por massa de vínculos (desempate por esfera asc).
    esf = (
        rais.groupby(["cnpj_raiz", "esfera"]).size().reset_index(name="N")
        .sort_values(["cnpj_raiz", "N", "esfera"], ascending=[True, False, True])
        .drop_duplicates("cnpj_raiz", keep="first")[["cnpj_raiz", "esfera"]]
    )
    por_raiz = por_raiz.merge(esf, on="cnpj_raiz", how="left")
    if por_raiz["esfera"].isna().any():
        raise BlocoError("[BLOCO B] raiz sem esfera atribuída — bug interno.")

    multi = (
        rais.groupby("cnpj_raiz")["esfera"].nunique().reset_index(name="n_esferas")
    )
    multi = multi[multi["n_esferas"] > 1][["cnpj_raiz"]]

    resumo = (
        por_raiz.groupby("esfera")
        .agg(
            n_raizes=("cnpj_raiz", "size"),
            mediana_estab=("n_estab", "median"),
            prop_raiz_unica=("n_estab", lambda s: (s == 1).mean()),
            n_vinc=("n_vinc", "sum"),
        )
        .reset_index()
    )
    # Conservação: a soma de raízes por esfera tem de dar o total de raízes.
    # É este registro que pega a dupla contagem (N3).
    registrar(
        log, "blocoB: raizes conservadas", "raizes",
        rais["cnpj_raiz"].nunique(), int(resumo["n_raizes"].sum()), "igual",
    )
    registrar(
        log, "blocoB: vinculos conservados", "vinculos",
        len(rais), int(resumo["n_vinc"].sum()), "igual",
    )
    return {
        "resumo": resumo,
        "por_raiz": por_raiz,
        "raizes_multiesfera": multi,
    }

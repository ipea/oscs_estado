"""Bloco F — vetor de composição temática.

Para cada CNPJ, calcula a proporção ``p`` de cada função de governo entre seus
vínculos marcadores, e deriva indicadores de concentração:

* ``hhi`` — índice de Herfindahl-Hirschman, ``sum(p^2)``;
* ``entropia`` — entropia de Shannon normalizada por ``log(k)``, em ``[0, 1]``;
* ``dominante`` — função de maior ``p`` (desempate por nome, ordem total);
* ``p_dominante`` — valor de ``p`` da função dominante;
* ``empate`` — se há mais de uma função dentro de ``tol`` do máximo;
* ``n_marc`` — total de vínculos marcadores do CNPJ;
* ``lq`` — quociente locacional clássico (``p / p_bar``);
* ``lq_loo`` — quociente locacional deixa-um-de-fora (sem contaminacao pelo
  próprio órgão no denominador).

Princípios portados do código R auditado:

* **Desempate determinístico**: ``sort_values([cnpj_estab, -p, funcao_mog])``
  antes do ``groupby.first()``. Sem isso, o ``merge`` muda a ordem das linhas
  e o dominante vira não-determinístico (defeito N2 do R).
* **Empate com tolerância**: ``p >= max(p) - tol`` em vez de ``p == max(p)``.
  Igualdade exata quebra quando a unidade deixa de ser inteira (horas no Teste
  3) — defeito N4 do R.
* **lq_loo**: o quociente clássico põe o próprio órgão no denominador; um
  órgão que domina a esfera (ministério, capital) puxa a média para si e tem
  ``lq`` atenuado rumo a 1 (valor "sem especialização"). O ``lq_loo`` remove
  essa contaminação (defeito N11 do R).
* **Invariantes como condição de parada**: ``soma(p) == 1``, ``HHI ∈ [1/k, 1]``,
  ``entropia ∈ [0, 1]``, ``p_dominante ∈ (0, 1]``, ``lq ≥ 0``. Tudo levanta,
  nada avisa.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from src.classificacao.auditoria import AuditLog, novo_log, registrar
from src.classificacao.esquema import exigir_colunas, exigir_nao_vazio
from src.classificacao.erros import BlocoError, InvarianteError

TOL = 1e-9


def composicao(
    rais: pd.DataFrame,
    dic: pd.DataFrame,
    u: pd.DataFrame,
    log: Optional[AuditLog] = None,
    tol: float = TOL,
) -> dict:
    """Vetor de composição temática por CNPJ.

    Args:
        rais: DataFrame com ``cnpj_estab`` e ``cbo_familia`` (4 dígitos).
            Se tiver apenas ``cbo`` (6 dígitos), derive ``cbo_familia``
            antes de chamar.
        dic: dicionário CBO lido por :func:`ler_dicionario`.
        u: universo com ``cnpj_estab`` e ``esfera`` (saida do Bloco C).
        log: log de auditoria.
        tol: tolerância para empate e invariantes.

    Returns:
        Dicionário com:

        * ``comp``: uma linha por (cnpj, funcao) com ``N``, ``n_marc``, ``p``,
          ``p_bar``, ``lq``, ``lq_loo``.
        * ``conc``: uma linha por cnpj com ``hhi``, ``entropia``, ``dominante``,
          ``p_dominante``, ``empate``, ``n_marc``, ``esfera``.
        * ``k``: número de funções marcadoras distintas.
        * ``perfil_tipo``: contagem de vínculos por ``tipo`` (marcadora,
          transversal, indefinida).
        * ``perfil_esfera``: contagem por (esfera, funcao) com ``p_bar``.
    """
    if log is None:
        log = novo_log()
    exigir_colunas(rais, ["cnpj_estab", "cbo_familia"], "rais")
    exigir_colunas(u, ["cnpj_estab", "esfera"], "universo")

    # Anexa tipo e funcao_mog do dicionário RAIS <- dic (left join).
    rais = rais.merge(
        dic[["cbo_familia", "tipo", "funcao_mog"]],
        on="cbo_familia",
        how="left",
    )
    rais["tipo"] = rais["tipo"].fillna("indefinida")

    # perfil_tipo: NÃO descartado como o original fazia (defeito N6 do R).
    perfil_tipo = rais.groupby("tipo", dropna=False).size().reset_index(name="N")

    n0 = len(rais)
    marc = rais[rais["tipo"] == "marcadora"].copy()
    exigir_nao_vazio(marc, "vinculos marcadores")
    registrar(log, "blocoF: filtro de marcadoras", "vinculos", n0, len(marc), "reduz")

    # Conta por (cnpj, funcao) e deriva n_marc e p.
    comp = (
        marc.groupby(["cnpj_estab", "funcao_mog"], dropna=False)
        .size()
        .reset_index(name="N")
    )
    comp["n_marc"] = comp.groupby("cnpj_estab")["N"].transform("sum")
    comp["p"] = comp["N"] / comp["n_marc"]
    registrar(log, "blocoF: vinculos marcadores conservados", "vinculos",
              len(marc), int(comp["N"].sum()), "igual")

    # Left join: CNPJ fora do universo vira categoria, não desaparece.
    n1 = len(comp)
    u_esfera = u[["cnpj_estab", "esfera"]].drop_duplicates(subset=["cnpj_estab"])
    comp = comp.merge(u_esfera, on="cnpj_estab", how="left")
    registrar(log, "blocoF: juncao com o universo", "pares cnpj-funcao", n1, len(comp), "igual")
    comp["esfera"] = comp["esfera"].fillna("nao_classificada")

    # Perfil da esfera: p_bar = N_f / sum(N_f) por esfera.
    perfil_esfera = (
        comp.groupby(["esfera", "funcao_mog"], dropna=False)["N"].sum()
        .reset_index(name="N_f")
    )
    perfil_esfera["p_bar"] = perfil_esfera.groupby("esfera")["N_f"].transform(lambda s: s / s.sum())

    n2 = len(comp)
    comp = comp.merge(perfil_esfera[["esfera", "funcao_mog", "N_f", "p_bar"]],
                      on=["esfera", "funcao_mog"], how="left")
    registrar(log, "blocoF: juncao com o perfil da esfera", "pares cnpj-funcao",
              n2, len(comp), "igual")

    # lq clássico: NaN onde p_bar é NA ou <= 0.
    p_bar_safe = comp["p_bar"].where(comp["p_bar"] > 0)
    comp["lq"] = comp["p"] / p_bar_safe

    # lq_loo: remove o próprio órgão do denominador (defeito N11 do R).
    comp["T_esf"] = comp.groupby("esfera")["N"].transform("sum")
    denom_loo = (comp["T_esf"] - comp["n_marc"])
    p_bar_loo = ((comp["N_f"] - comp["N"]) / denom_loo).where(denom_loo > 0)
    comp["lq_loo"] = comp["p"] / p_bar_loo
    comp = comp.drop(columns=["T_esf"])

    # Número de funções marcadoras distintas (k).
    marcadoras = dic[(dic["tipo"] == "marcadora") & dic["funcao_mog"].notna()]
    k = int(marcadoras["funcao_mog"].nunique())
    if k < 1:
        raise BlocoError("dicionario sem nenhuma funcao marcadora.")

    # Desempate determinístico: -p, funcao_mog (ordem total). copy() não muta
    # entrada; em pandas já é cópia implícita após sort_values, mas explicito.
    comp = comp.sort_values(["cnpj_estab", "p", "funcao_mog"],
                            ascending=[True, False, True]).reset_index(drop=True)

    # conc: agregação por cnpj. HHI e entropia vetorial; dominante/p_dominante/
    # n_marc/esfera pelo primeiro (que após sort é o dominante).
    comp["p2"] = comp["p"] ** 2
    hhi = comp.groupby("cnpj_estab")["p2"].sum().reset_index(name="hhi")

    # Entropia: 0*log(0) = NaN; zeros não contribuem, zerados silenciosamente.
    with np.errstate(invalid="ignore", divide="ignore"):
        plogp = np.where(comp["p"].values > 0,
                         comp["p"].values * np.log(comp["p"].values),
                         0.0)
    comp["_plogp"] = plogp
    neg_sum_plogp = comp.groupby("cnpj_estab")["_plogp"].sum().reset_index(name="_neg_sum_plogp")
    # +0.0 em vez de -0.0: entropia de grau 0 é 0, não -0 (evita ruído visual).
    entropia_vals = np.where(
        k >= 2,
        -neg_sum_plogp["_neg_sum_plogp"] / np.log(k),
        np.nan,
    )
    entropia_vals = np.where(entropia_vals == 0.0, 0.0, entropia_vals)
    neg_sum_plogp["entropia"] = entropia_vals
    neg_sum_plogp = neg_sum_plogp.drop(columns=["_neg_sum_plogp"])

    # Empate: count de p >= max(p) - tol por cnpj; > 1 -> True.
    comp["_pmax"] = comp.groupby("cnpj_estab")["p"].transform("max")
    comp["_perto_max"] = comp["p"] >= comp["_pmax"] - tol
    empate_count = comp.groupby("cnpj_estab")["_perto_max"].sum().reset_index(name="_count")
    empate_count["empate"] = empate_count["_count"] > 1
    empate_count = empate_count.drop(columns=["_count"])

    # First (dominante, p_dominante, n_marc, esfera): após sort, primeiro do
    # grupo é o dominante. n_marc e esfera são constantes dentro do grupo.
    firsts = comp.groupby("cnpj_estab", as_index=False).agg(
        dominante=("funcao_mog", "first"),
        p_dominante=("p", "first"),
        n_marc=("n_marc", "first"),
        esfera=("esfera", "first"),
    )

    # Junta tudo em conc.
    conc = (
        firsts
        .merge(hhi, on="cnpj_estab", how="left")
        .merge(neg_sum_plogp, on="cnpj_estab", how="left")
        .merge(empate_count, on="cnpj_estab", how="left")
    )

    # Limpa colunas auxiliares de comp.
    comp = comp.drop(columns=["p2", "_plogp", "_pmax", "_perto_max"])

    verificar_invariantes_composicao(comp, conc, k, tol=tol)

    return {
        "comp": comp.reset_index(drop=True),
        "conc": conc.reset_index(drop=True),
        "k": k,
        "perfil_tipo": perfil_tipo.reset_index(drop=True),
        "perfil_esfera": perfil_esfera.reset_index(drop=True),
    }


def verificar_invariantes_composicao(
    comp: pd.DataFrame,
    conc: pd.DataFrame,
    k: int,
    tol: float = TOL,
) -> None:
    """Invariantes como condição de parada, nunca como aviso.

    Raises:
        InvarianteError: se qualquer invariante for violado:
            - soma de ``p`` por CNPJ != 1 (dentro de ``tol``);
            - ``hhi`` fora de ``[1/k, 1]``;
            - ``entropia`` fora de ``[0, 1]`` (quando ``k >= 2``);
            - ``p_dominante`` fora de ``(0, 1]``;
            - ``lq`` negativo;
            - CNPJ repetido em ``conc``.
    """
    # soma(p) == 1 por cnpj.
    s = comp.groupby("cnpj_estab")["p"].sum().reset_index(name="s")
    desvio = (s["s"] - 1).abs()
    maus = int((desvio > tol).sum())
    if desvio.max() > tol:
        raise InvarianteError(
            f"proporcoes nao somam 1 em {maus} orgao(s); pior desvio {desvio.max():.3g}"
        )

    # HHI em [1/k, 1].
    hhi_min = 1.0 / k
    mau_hhi = conc["hhi"].isna() | (conc["hhi"] < hhi_min - tol) | (conc["hhi"] > 1 + tol)
    if mau_hhi.any():
        raise InvarianteError(
            f"hhi fora de [1/k, 1] = [{hhi_min:.4f}, 1] em {int(mau_hhi.sum())} orgao(s)"
        )

    # Entropia em [0, 1] quando k >= 2.
    if k >= 2:
        mau_e = conc["entropia"].isna() | (conc["entropia"] < -tol) | (conc["entropia"] > 1 + tol)
        if mau_e.any():
            raise InvarianteError(
                f"entropia normalizada fora de [0, 1] em {int(mau_e.sum())} orgao(s)"
            )

    # p_dominante em (0, 1].
    mau_pd = conc["p_dominante"].isna() | (conc["p_dominante"] <= 0) | (conc["p_dominante"] > 1 + tol)
    if mau_pd.any():
        raise InvarianteError("p_dominante fora de (0, 1].")

    # lq >= 0.
    if "lq" in comp.columns and not comp["lq"].isna().all():
        if (comp["lq"].dropna() < 0).any():
            raise InvarianteError("lq negativo.")

    # conc sem duplicata.
    if conc["cnpj_estab"].duplicated().any():
        raise InvarianteError("conc com CNPJ repetido.")

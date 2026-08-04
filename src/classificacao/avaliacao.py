"""Testes 1 e 3 do roteiro de validacao.

**Teste 1** — acurácia e macro-F1 contra um gabarito federal (órgãos cuja
função é inequívoca pela própria natureza jurídica: ministérios, secretarias
temáticas). O gabarito é construído por regra determinística (não por
inspeção manual), e o limite de perda declarado explicitamente.

**Teste 3** — estabilidade no ponto de referência. Se o limiar ``lim_p`` muda
um pouco (``±δ``), a classificação não pode pular. Quem pula é "instável" e
fica retido em ``retenção_limiar``. A versão auditada tinha ``order``/``sort``
implícito no pipeline R que mudava a posição das linhas e prostituía a
comparação. Aqui: registramos a posição no DataFrame do ponto de referência
(``ref_pos``), localizamos a mesma chave e migração depois, e comparamos —
equivalente ao ``match()`` do R base, robusto a permutação.

Fora de escopo (igual ao R): Seção 6 (M1/raking), Teste 2, M3, 3 eixos do
Teste 3.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from src.classificacao.auditoria import AuditLog, novo_log, registrar
from src.classificacao.esquema import exigir_colunas, exigir_nao_vazio
from src.classificacao.erros import Teste1Error, Teste3Error

TOL = 1e-9


# ============================================================
# Teste 1: avaliacao contra gabarito federal
# ============================================================

def construir_gabarito_federal(
    universo: pd.DataFrame,
    regras: dict[str, str],
) -> pd.DataFrame:
    """Constrói o gabarito federal por regra determinística.

    O gabarito é a base sobre a qual o classificador vai ser medido. Não é
    inspeção manual — é regra que mapeia razão social (ou NJ) a função de
    governo. Ex.: ``{"ministerio da saude": "saude"}``.

    Args:
        universo: DataFrame com ``cnpj_estab``, ``razao_social`` e ``esfera``.
        regras: dicionário ``{padrao_regex: funcao}``.

    Returns:
        DataFrame com ``cnpj_estab`` e ``verdade`` (função de governo).

    Raises:
        EsquemaError: se faltar coluna.
        Teste1Error: se o gabarito fica vazio (nenhum casa).
    """
    exigir_colunas(universo, ["cnpj_estab"], "universo")
    import re
    u = universo.copy()
    if "razao_social" in u.columns:
        from src.classificacao.cascata import remover_acentos
        u["_rs_norm"] = remover_acentos(u["razao_social"]).astype(str)
    else:
        u["_rs_norm"] = ""
    condicoes = []
    rotulos = []
    for padrao, funcao in regras.items():
        rx = re.compile(remover_acentos(pd.Series([padrao])).iloc[0])
        condicoes.append(u["_rs_norm"].str.contains(rx.pattern, regex=True, na=False).to_numpy(dtype=bool))
        rotulos.append(funcao)
    if not condicoes:
        raise Teste1Error("regras do gabarito vazias.")
    # numpy.select: primeiro que casa vence (equivalente a fcase).
    u["verdade"] = np.select(condicoes, rotulos, default=pd.NA)
    u = u[u["verdade"].notna()].drop(columns=["_rs_norm"]).reset_index(drop=True)
    if u.empty:
        raise Teste1Error(
            "gabarito federal vazio: nenhum CNPJ casa as regras fornecidas."
        )
    return u[["cnpj_estab", "verdade"]]


def avaliar(
    classificacao: pd.DataFrame,
    gabarito: pd.DataFrame,
    log: Optional[AuditLog] = None,
) -> dict:
    """Calcula acurácia, macro-F1 e matriz de confusão.

    Args:
        classificacao: DataFrame com ``cnpj_estab`` e ``rotulo`` (predição).
        gabarito: DataFrame com ``cnpj_estab`` e ``verdade``.
        log: log de auditoria.

    Returns:
        Dicionário com:

        * ``aval``: DataFrame com ``verdade``, ``pred`` (uma linha por CNPJ).
        * ``mat``: matriz de confusão longa (``verdade``, ``pred``, ``N``).
        * ``met``: métricas por função (``n``, ``tp``, ``precision``,
          ``recall``, ``f1``).
        * ``acuracia``: traço / total.
        * ``macro_f1``: média dos F1 por função.
        * ``n_aval``: número de CNPJs avaliados.

    Raises:
        Teste1Error: se o inner join gabarito ∩ classificação fica vazio.
    """
    if log is None:
        log = novo_log()
    exigir_colunas(classificacao, ["cnpj_estab", "rotulo"], "classificacao")
    exigir_colunas(gabarito, ["cnpj_estab", "verdade"], "gabarito")
    c = classificacao[["cnpj_estab", "rotulo"]].copy()
    g = gabarito[["cnpj_estab", "verdade"]].copy()
    # Inner join: só os que estão em ambos. O que está fora do gabarito não é
    # erro do classificador, é ausência de gabarito.
    aval = g.merge(c, on="cnpj_estab", how="inner")
    n_antes = len(g)
    registrar(log, "teste1: gabarito ∩ classificacao", "cnpj", n_antes, len(aval), "reduz")
    if aval.empty:
        raise Teste1Error("gabarito ∩ classificacao e' vazio.")
    # Rótulo NA na predição -> "indeterminado" (categoria, não descarte).
    aval["pred"] = aval["rotulo"].fillna("indeterminado")
    aval = aval[["cnpj_estab", "verdade", "pred"]].reset_index(drop=True)

    # Matriz de confusão longa.
    mat = (
        aval.groupby(["verdade", "pred"]).size().reset_index(name="N")
    )

    # Métricas por função.
    funcoes = sorted(set(aval["verdade"].unique()) | set(aval["pred"].unique()))
    met_rows = []
    for f in funcoes:
        n_v = int((aval["verdade"] == f).sum())
        tp = int(((aval["verdade"] == f) & (aval["pred"] == f)).sum())
        n_p = int((aval["pred"] == f).sum())
        precision = tp / n_p if n_p > 0 else float("nan")
        recall = tp / n_v if n_v > 0 else float("nan")
        if not np.isnan(precision) and not np.isnan(recall) and (precision + recall) > 0:
            f1 = 2 * precision * recall / (precision + recall)
        else:
            f1 = float("nan")
        met_rows.append({"funcao": f, "n": n_v, "tp": tp, "precision": precision, "recall": recall, "f1": f1})
    met = pd.DataFrame(met_rows)

    # Acurácia = traço / total (diagonal principal).
    acuracia = float((aval["verdade"] == aval["pred"]).mean())
    # macro-F1 = média dos F1 não-NA.
    f1_validos = met["f1"].dropna()
    macro_f1 = float(f1_validos.mean()) if not f1_validos.empty else float("nan")

    registrar(log, "teste1: acuracia", "cnpj", len(aval), int((aval["verdade"] == aval["pred"]).sum()), "reduz")

    return {
        "aval": aval,
        "mat": mat,
        "met": met,
        "acuracia": acuracia,
        "macro_f1": macro_f1,
        "n_aval": len(aval),
    }


def avaliar_federal(
    classificacao: pd.DataFrame,
    gabarito: pd.DataFrame,
    lim_acuracia: float = 0.80,
    lim_macro_f1: float = 0.60,
    log: Optional[AuditLog] = None,
) -> dict:
    """Teste 1 completo: avalia contra o gabarito e impõe limites de perda.

    Raises:
        Teste1Error: se acurácia ou macro-F1 ficam abaixo dos limites.
    """
    a = avaliar(classificacao, gabarito, log=log)
    if a["acuracia"] < lim_acuracia:
        raise Teste1Error(
            f"acuracia {a['acuracia']:.3f} < limite {lim_acuracia:.3f}"
        )
    if not np.isnan(a["macro_f1"]) and a["macro_f1"] < lim_macro_f1:
        raise Teste1Error(
            f"macro_f1 {a['macro_f1']:.3f} < limite {lim_macro_f1:.3f}"
        )
    return a


# ============================================================
# Teste 3: estabilidade no ponto de referencia
# ============================================================

def estabilidade_limiar(
    classificar_fn,
    conc: pd.DataFrame,
    lim_p_ref: float,
    delta: float = 0.05,
    lim_n: int = 30,
) -> dict:
    """Teste 3: estabilidade do ponto de referência.

    Compara a classificação em ``lim_p_ref`` com a classificação em
    ``lim_p_ref ± delta``. Quem muda de rótulo é "instável" e fica em
    ``instaveis``; quem muda de método fica em ``mudou_metodo``.

    Args:
        classificar_fn: função que recebe ``(conc, lim_n, lim_p)`` e devolve
            um DataFrame com ``cnpj_estab``, ``metodo``, ``rotulo``.
            Tipicamente :func:`src.classificacao.cascata.classificar` ou
            :func:`src.classificacao.cascata.cascata`.
        conc: DataFrame de concentração (Bloco F).
        lim_p_ref: ponto de referência (ex.: 0.60).
        delta: variação em torno do ponto (ex.: 0.05 -> [-, +]).
        lim_n: limiar de vínculos (mantém fixo).

    Returns:
        Dicionário com:

        * ``ref``: classificação no ponto de referência.
        * ``abaixo``: classificação em ``lim_p_ref - delta``.
        * ``acima``: classificação em ``lim_p_ref + delta``.
        * ``instaveis``: CNPJs cujo rótulo muda entre ref e abaixo/acima.
        * ``mudou_metodo``: CNPJs cujo método muda (mas rótulo não).
        * ``retencao_limiar``: subconjunto de ``instaveis`` que devem ser
            retidos (rótulo não-publicável na fronteira).
    """
    ref = classificar_fn(conc, lim_n=lim_n, lim_p=lim_p_ref)
    abaixo = classificar_fn(conc, lim_n=lim_n, lim_p=max(0.0, lim_p_ref - delta))
    acima = classificar_fn(conc, lim_n=lim_n, lim_p=min(1.0, lim_p_ref + delta))

    # Merge nas três classificações (por cnpj_estab).
    m = ref[["cnpj_estab", "metodo", "rotulo"]].rename(
        columns={"metodo": "metodo_ref", "rotulo": "rotulo_ref"}
    )
    m = m.merge(
        abaixo[["cnpj_estab", "metodo", "rotulo"]].rename(
            columns={"metodo": "metodo_abaixo", "rotulo": "rotulo_abaixo"}
        ),
        on="cnpj_estab", how="left",
    )
    m = m.merge(
        acima[["cnpj_estab", "metodo", "rotulo"]].rename(
            columns={"metodo": "metodo_acima", "rotulo": "rotulo_acima"}
        ),
        on="cnpj_estab", how="left",
    )

    # Instáveis: rótulo muda entre ref e algum dos adjacentes.
    muda_rotulo_abaixo = m["rotulo_ref"].notna() & m["rotulo_abaixo"].notna() & (m["rotulo_ref"] != m["rotulo_abaixo"])
    muda_rotulo_acima = m["rotulo_ref"].notna() & m["rotulo_acima"].notna() & (m["rotulo_ref"] != m["rotulo_acima"])
    muda_de_pr_ref = m["rotulo_ref"].isna() & (m["rotulo_abaixo"].notna() | m["rotulo_acima"].notna())
    instaveis_mask = muda_rotulo_abaixo | muda_rotulo_acima | muda_de_pr_ref
    instaveis = m[instaveis_mask].copy()

    # Mudou método mas não rótulo: menos grave, mas reportado.
    muda_metodo_mask = (
        (m["metodo_ref"] != m["metodo_abaixo"]) | (m["metodo_ref"] != m["metodo_acima"])
    ) & ~instaveis_mask
    mudou_metodo = m[muda_metodo_mask].copy()

    # retenção_limiar: instáveis cujo rótulo em ref é NA (fronteira de
    # classificação) — não-publicável.
    retencao_limiar = instaveis[instaveis["rotulo_ref"].isna()].copy()

    return {
        "ref": ref,
        "abaixo": abaixo,
        "acima": acima,
        "instaveis": instaveis.reset_index(drop=True),
        "mudou_metodo": mudou_metodo.reset_index(drop=True),
        "retencao_limiar": retencao_limiar.reset_index(drop=True),
    }


def avaliar_estabilidade(
    classificar_fn,
    conc: pd.DataFrame,
    lim_p_ref: float,
    delta: float = 0.05,
    lim_n: int = 30,
    lim_instaveis: float = 0.10,
) -> dict:
    """Teste 3 completo: impõe limite de instabilidade.

    Raises:
        Teste3Error: se a fração de instáveis excede ``lim_instaveis``.
    """
    r = estabilidade_limiar(classificar_fn, conc, lim_p_ref, delta=delta, lim_n=lim_n)
    frac = len(r["instaveis"]) / len(conc) if len(conc) > 0 else 0.0
    r["frac_instaveis"] = frac
    if frac > lim_instaveis:
        raise Teste3Error(
            f"fracao de instaveis {frac:.3f} > limite {lim_instaveis:.3f} "
            f"({len(r['instaveis'])} de {len(conc)} CNPJs)"
        )
    return r

"""Bloco H — recomputação por caminho independente.

Critério de aceitação do projeto: **nenhum número publicável pode depender de
um único trajeto de cálculo**. As funções abaixo refazem os indicadores em
numpy puro + dict (equivalente ao ``table()`` do R base, sem passar pelo
``pandas.groupby``) e confrontam com a saída do Bloco F.

Princípios portados do código R auditado:

* Caminho independente: ``table()`` e álgebra de matrizes em R base. Aqui é
  ``numpy`` puro + ``dict``, sem ``pandas.groupby`` — motor diferente garante
  que o número não é artefato do mesmo motor.
* Vetorizado, não loop por CNPJ: a versão original do R fazia ``lapply`` por
  órgão e media 1,0 s para 8 mil CNPJs (extrapola p/ 75 s em 600 mil). A
  versão auditada faz álgebra vetorial sobre a matriz (``rowSums``,
  ``do.call(pmax)``), 25× mais rápido. Aqui o equivalente: matriz densa
  ``cnpj × funcao``, ``rowSums``/``rowMaxs`` vectorizados.
* Indicador não comparável (``max_dif = NA``) **reprova**, não vira
  ``confere = NA`` que propagaria como erro opaco do interpretador.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.classificacao.erros import ReconferenciaError

TOL = 1e-9


def _pivot_cnpj_funcao(marc: pd.DataFrame) -> tuple[np.ndarray, list[str], list[str]]:
    """Matriz densa cnpj × funcao com contagens (caminho independente).

    Equivalente ao ``table(marc$cnpj_estab, marc$funcao_mog)`` do R base.
    Devolve a matriz, os rótulos de linha (cnpjs) e os de coluna (funções).
    """
    cnjs = marc["cnpj_estab"].astype(str).values
    funcs = marc["funcao_mog"].astype(str).values
    cnpj_keys = sorted(set(cnjs.tolist()))
    func_keys = sorted(set(funcs.tolist()))
    cnpj_idx = {c: i for i, c in enumerate(cnpj_keys)}
    func_idx = {f: j for j, f in enumerate(func_keys)}
    M = np.zeros((len(cnpj_keys), len(func_keys)), dtype=np.float64)
    for c, f in zip(cnjs, funcs):
        M[cnpj_idx[c], func_idx[f]] += 1
    return M, cnpj_keys, func_keys


def reconferir_composicao(
    marc: pd.DataFrame,
    conc: pd.DataFrame,
    k: int,
    tol: float = TOL,
) -> pd.DataFrame:
    """Recomputa HHI, entropia, p_dominante e n_marc por caminho independente.

    Args:
        marc: vínculos marcadores (saída do filtro ``tipo=='marcadora'`` do
            Bloco F). Precisa de ``cnpj_estab`` e ``funcao_mog``.
        conc: concentração calculada pelo Bloco F (caminho principal).
        k: número de funções marcadoras distintas.
        tol: tolerância para a comparacao.

    Returns:
        DataFrame com ``indicador``, ``max_dif`` e ``confere``.

    Raises:
        ReconferenciaError: se algum indicador divergir entre os dois caminhos,
            ou se houver órgão sem vínculo marcador.
    """
    M, cnpj_keys, _ = _pivot_cnpj_funcao(marc)
    n_marc = M.sum(axis=1)
    if (n_marc == 0).any():
        raise ReconferenciaError("orgao sem vinculo marcador.")
    P = M / n_marc[:, None]

    # HHI = sum(p^2) por linha.
    hhi_alt = (P ** 2).sum(axis=1)

    # Entropia: -sum(p*log(p))/log(k). 0*log(0)=NaN; zeros não contribuem.
    with np.errstate(invalid="ignore", divide="ignore"):
        plogp = np.where(P > 0, P * np.log(P), 0.0)
    if k >= 2:
        entropia_alt = -plogp.sum(axis=1) / np.log(k)
    else:
        entropia_alt = np.full(len(cnpj_keys), np.nan)

    # p_dominante = max(p) por linha (vetorizado, np.max axis=1).
    p_dominante_alt = P.max(axis=1)
    n_marc_alt = n_marc

    alt = pd.DataFrame(
        {
            "cnpj_estab": cnpj_keys,
            "hhi_alt": hhi_alt,
            "entropia_alt": entropia_alt,
            "p_dominante_alt": p_dominante_alt,
            "n_marc_alt": n_marc_alt,
        }
    )

    # Comparação com o caminho principal (pandas.groupby).
    cmp = conc[["cnpj_estab", "hhi", "entropia", "p_dominante", "n_marc"]].merge(
        alt, on="cnpj_estab", how="inner"
    )
    if len(cmp) != len(conc):
        raise ReconferenciaError(
            f"{len(conc)} orgaos em conc, {len(cmp)} no caminho alternativo."
        )

    def _max_dif(a, b):
        if a.isna().all() and b.isna().all():
            return 0.0
        diff = (a - b).abs()
        return float(diff.dropna().max()) if not diff.dropna().empty else float("nan")

    diffs = {
        "hhi": _max_dif(cmp["hhi"], cmp["hhi_alt"]),
        "entropia": _max_dif(cmp["entropia"], cmp["entropia_alt"]) if k >= 2 else 0.0,
        "p_dominante": _max_dif(cmp["p_dominante"], cmp["p_dominante_alt"]),
        "n_marc": _max_dif(cmp["n_marc"], cmp["n_marc_alt"]),
    }
    d = pd.DataFrame(
        {
            "indicador": list(diffs.keys()),
            "max_dif": list(diffs.values()),
        }
    )
    # Indicador não comparável (NA) reprova, não vira confere=NA.
    d["confere"] = d["max_dif"].notna() & (d["max_dif"] <= tol)
    if not d["confere"].all():
        maus = d[~d["confere"]]
        linhas = [
            f"  - {r['indicador']}: dif. maxima {r['max_dif']:.3g}"
            for _, r in maus.iterrows()
        ]
        raise ReconferenciaError(
            "indicador divergente entre caminhos:\n" + "\n".join(linhas)
        )
    return d


def reconferir_avaliacao(a: dict, tol: float = TOL) -> pd.DataFrame:
    """Recomputa acurácia e macro-F1 pelo traço e margens da matriz de confusão.

    Args:
        a: dicionário de saída de :func:`avaliar_federal`, com ``mat``
            (DataFrame longo ``verdade``, ``pred``, ``N``), ``met``
            (DataFrame por função), ``acuracia`` e ``macro_f1``.
        tol: tolerância para a comparacao.

    Returns:
        DataFrame com ``indicador``, ``max_dif`` e ``confere``.

    Raises:
        ReconferenciaError: se acurácia, macro-F1 ou massa divergirem.
    """
    mat = a["mat"].copy()
    # Matriz quadrada verdade × pred (numpy).
    verdadeLevels = sorted(mat["verdade"].unique())
    predLevels = sorted(mat["pred"].unique())
    M = np.zeros((len(verdadeLevels), len(predLevels)), dtype=np.float64)
    v_idx = {v: i for i, v in enumerate(verdadeLevels)}
    p_idx = {p: j for j, p in enumerate(predLevels)}
    for _, row in mat.iterrows():
        M[v_idx[row["verdade"]], p_idx[row["pred"]]] += row["N"]

    # Acurácia pelo traço da matriz na interseção das margens.
    comuns = [v for v in verdadeLevels if v in p_idx]
    if comuns:
        diag = sum(M[v_idx[v], p_idx[v]] for v in comuns)
    else:
        diag = 0.0
    total = M.sum()
    ac_alt = diag / total if total > 0 else float("nan")

    # macro-F1 pelas margens.
    f1_alt = []
    for f in a["met"]["funcao"]:
        i = v_idx.get(f)
        j = p_idx.get(f)
        tp = M[i, j] if (i is not None and j is not None) else 0.0
        linha = M[i, :].sum() if i is not None else 0.0
        coluna = M[:, j].sum() if j is not None else 0.0
        if linha + coluna > 0:
            f1_alt.append(2 * tp / (linha + coluna))
        else:
            f1_alt.append(np.nan)
    f1_arr = np.array(f1_alt, dtype=np.float64)
    f1_validos = f1_arr[~np.isnan(f1_arr)]
    macro_alt = float(f1_validos.mean()) if f1_validos.size > 0 else float("nan")

    diffs = {
        "acuracia": abs(a["acuracia"] - ac_alt) if not np.isnan(ac_alt) else float("nan"),
        "macro_f1": abs(a["macro_f1"] - macro_alt) if not np.isnan(macro_alt) else float("nan"),
        "massa": abs(float(a["mat"]["N"].sum()) - float(len(a["aval"]))),
    }
    d = pd.DataFrame(
        {"indicador": list(diffs.keys()), "max_dif": list(diffs.values())}
    )
    d["confere"] = d["max_dif"].notna() & (d["max_dif"] <= tol)
    if not d["confere"].all():
        maus = d[~d["confere"]]
        linhas = [
            f"  - {r['indicador']}: dif. {r['max_dif']:.3g}" for _, r in maus.iterrows()
        ]
        raise ReconferenciaError("avaliacao divergente:\n" + "\n".join(linhas))
    return d

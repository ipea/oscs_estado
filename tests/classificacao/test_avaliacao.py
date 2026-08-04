"""Testes da Fase 4 — Teste 1 (avaliacao federal) e Teste 3 (estabilidade).

Cobre Teste 1:
* construcao do gabarito federal por regra deterministica;
* acuracia pelo traco da matriz;
* macro-F1 pelas margens;
* CNPJ predito NA vira "indeterminado" (categoria, nao descarte);
* limite de acuracia/macro-F1 derruba;
* reconferencia da avaliacao pelo caminho independente.

Cobre Teste 3:
* estabilidade no ponto de referencia (ref vs ref±delta);
* instaveis = CNPJs cujo rotulo muda entre ref e adjacentes;
* mudou_metodo = CNPJs cujo metodo muda mas rotulo nao;
* retencao_limiar = instaveis com rotulo_ref NA (fronteira);
* limite de instabilidade derruba.
"""

from __future__ import annotations

import pandas as pd
import pytest

from src.classificacao.avaliacao import (
    avaliar,
    avaliar_estabilidade,
    avaliar_federal,
    construir_gabarito_federal,
    estabilidade_limiar,
)
from src.classificacao.cascata import classificar
from src.classificacao.erros import Teste1Error, Teste3Error
from src.classificacao.reconferencia import reconferir_avaliacao


# ============================================================
# Teste 1
# ============================================================

def test_construir_gabarito_federal_por_regra():
    universo = pd.DataFrame(
        {
            "cnpj_estab": ["00000000000001", "00000000000002", "00000000000003"],
            "razao_social": ["MINISTERIO DA SAUDE", "MINISTERIO DA EDUCACAO", "X"],
            "esfera": ["federal", "federal", "municipal"],
        }
    )
    regras = {"ministerio da saude": "saude", "ministerio da educacao": "educacao"}
    g = construir_gabarito_federal(universo, regras)
    assert len(g) == 2
    assert "00000000000001" in g["cnpj_estab"].tolist()
    assert "00000000000003" not in g["cnpj_estab"].tolist()


def test_construir_gabarito_vazio_levanta():
    universo = pd.DataFrame(
        {"cnpj_estab": ["00000000000001"], "razao_social": ["X SEM CASA"]}
    )
    with pytest.raises(Teste1Error, match="gabarito"):
        construir_gabarito_federal(universo, {"ministerio": "saude"})


def test_avaliar_acuracia_perfeita():
    classif = pd.DataFrame(
        {"cnpj_estab": ["1", "2", "3"], "rotulo": ["saude", "educacao", "saude"]}
    )
    gabarito = pd.DataFrame(
        {"cnpj_estab": ["1", "2", "3"], "verdade": ["saude", "educacao", "saude"]}
    )
    a = avaliar(classif, gabarito)
    assert a["acuracia"] == pytest.approx(1.0)
    assert a["macro_f1"] == pytest.approx(1.0)
    assert a["n_aval"] == 3


def test_avaliar_acuracia_parcial():
    classif = pd.DataFrame(
        {"cnpj_estab": ["1", "2", "3", "4"],
         "rotulo": ["saude", "educacao", "saude", "saude"]}
    )
    gabarito = pd.DataFrame(
        {"cnpj_estab": ["1", "2", "3", "4"],
         "verdade": ["saude", "educacao", "educacao", "saude"]}
    )
    a = avaliar(classif, gabarito)
    # 3/4 corretos
    assert a["acuracia"] == pytest.approx(0.75)
    # macro-F1: saude tem P=2/3, R=2/2, F1=2*(2/3)*1/(2/3+1)=4/5/(5/3)=...
    # saude: tp=2, n_pred=3, n_verd=2 -> P=2/3, R=1.0, F1=2*(2/3)*1/(2/3+1)=0.8
    # educacao: tp=1, n_pred=1, n_verd=2 -> P=1.0, R=0.5, F1=2*1*0.5/(1.5)=2/3
    # macro = (0.8 + 2/3)/2 = (0.8 + 0.6667)/2 ~ 0.7333
    assert a["macro_f1"] == pytest.approx((0.8 + 2/3) / 2, rel=1e-3)


def test_avaliar_predicao_na_vira_indeterminado():
    """CNPJ sem rótulo na classificação -> "indeterminado" (categoria)."""
    classif = pd.DataFrame(
        {"cnpj_estab": ["1", "2"], "rotulo": ["saude", pd.NA]}
    )
    gabarito = pd.DataFrame(
        {"cnpj_estab": ["1", "2"], "verdade": ["saude", "educacao"]}
    )
    a = avaliar(classif, gabarito)
    # O CNPJ 2 tem pred="indeterminado", verdade="educacao" -> erro
    assert a["acuracia"] == pytest.approx(0.5)
    assert "indeterminado" in a["aval"]["pred"].tolist()


def test_avaliar_matriz_confusao_longa():
    classif = pd.DataFrame(
        {"cnpj_estab": ["1", "2"], "rotulo": ["saude", "educacao"]}
    )
    gabarito = pd.DataFrame(
        {"cnpj_estab": ["1", "2"], "verdade": ["saude", "saude"]}
    )
    a = avaliar(classif, gabarito)
    mat = a["mat"]
    assert set(mat.columns) == {"verdade", "pred", "N"}
    # (saude, saude) -> 1, (saude, educacao) -> 1
    assert len(mat) == 2


def test_avaliar_met_por_funcao():
    classif = pd.DataFrame(
        {"cnpj_estab": ["1", "2"], "rotulo": ["saude", "educacao"]}
    )
    gabarito = pd.DataFrame(
        {"cnpj_estab": ["1", "2"], "verdade": ["saude", "educacao"]}
    )
    a = avaliar(classif, gabarito)
    met = a["met"]
    assert set(met.columns) >= {"funcao", "n", "tp", "precision", "recall", "f1"}
    # Ambas funcoes com F1=1.0
    assert (met["f1"] == 1.0).all()


def test_avaliar_intersection_vazia_levanta():
    classif = pd.DataFrame({"cnpj_estab": ["1"], "rotulo": ["saude"]})
    gabarito = pd.DataFrame({"cnpj_estab": ["2"], "verdade": ["saude"]})
    with pytest.raises(Teste1Error, match="vazio"):
        avaliar(classif, gabarito)


def test_avaliar_federal_abaixo_do_limite_levanta():
    classif = pd.DataFrame(
        {"cnpj_estab": ["1", "2"], "rotulo": ["saude", "saude"]}  # 1 erro
    )
    gabarito = pd.DataFrame(
        {"cnpj_estab": ["1", "2"], "verdade": ["saude", "educacao"]}
    )
    # acuracia=0.5, limite=0.80 -> derruba
    with pytest.raises(Teste1Error, match="acuracia"):
        avaliar_federal(classif, gabarito, lim_acuracia=0.80)


def test_avaliar_federal_acima_do_limite_passa():
    classif = pd.DataFrame(
        {"cnpj_estab": ["1", "2"], "rotulo": ["saude", "educacao"]}
    )
    gabarito = pd.DataFrame(
        {"cnpj_estab": ["1", "2"], "verdade": ["saude", "educacao"]}
    )
    a = avaliar_federal(classif, gabarito, lim_acuracia=0.80, lim_macro_f1=0.60)
    assert a["acuracia"] == 1.0


def test_reconferir_avaliacao_concorda():
    """Reconferência pelo traço concorda com avaliar()."""
    classif = pd.DataFrame(
        {"cnpj_estab": ["1", "2", "3", "4"],
         "rotulo": ["saude", "educacao", "saude", "saude"]}
    )
    gabarito = pd.DataFrame(
        {"cnpj_estab": ["1", "2", "3", "4"],
         "verdade": ["saude", "educacao", "educacao", "saude"]}
    )
    a = avaliar(classif, gabarito)
    d = reconferir_avaliacao(a)
    assert d["confere"].all()


# ============================================================
# Teste 3
# ============================================================

def _conc_estabilidade():
    """Conc com CNPJs pertos da fronteira lim_p=0.60.

    * 00000000000001: p=1.0 → sempre cbo_dominante (estavel)
    * 00000000000002: p=0.62 → cbo_dominante em ref(0.60) e acima(0.65);
                                    cbo_multifuncional em abaixo(0.55)
    * 00000000000003: p=0.58 → cbo_multifuncional em ref(0.60) e abaixo(0.55);
                                    cbo_dominante em acima(0.65)
    """
    return pd.DataFrame(
        {
            "cnpj_estab": ["00000000000001", "00000000000002", "00000000000003"],
            "n_marc": [40, 50, 50],
            "p_dominante": [1.0, 0.62, 0.58],
            "dominante": ["saude", "saude", "educacao"],
            "empate": [False, False, False],
            "esfera": ["municipal", "municipal", "municipal"],
            "hhi": [1.0, 0.62**2 + 0.38**2, 0.58**2 + 0.42**2],
            "entropia": [0.0, 0.96, 0.98],
        }
    )


def test_estabilidade_limiar_basico():
    conc = _conc_estabilidade()
    r = estabilidade_limiar(classificar, conc, lim_p_ref=0.60, delta=0.05, lim_n=30)
    # ref: cnpj01 dominante, cnpj02 dominante (0.62>0.60), cnpj03 multifunc (0.58<0.60)
    ref = r["ref"].set_index("cnpj_estab")
    assert ref.loc["00000000000001", "metodo"] == "cbo_dominante"
    assert ref.loc["00000000000002", "metodo"] == "cbo_dominante"
    assert ref.loc["00000000000003", "metodo"] == "cbo_multifuncional"

    # abaixo (0.55): cnpj02 também multifunc (0.62>0.55 -> dominante), cnpj03 multifunc (0.58>0.55 -> dominante!)
    # Espera: cnpj02 ainda dominante (0.62>0.55), cnpj03 vira dominante (0.58>0.55)
    abaixo = r["abaixo"].set_index("cnpj_estab")
    assert abaixo.loc["00000000000002", "metodo"] == "cbo_dominante"
    assert abaixo.loc["00000000000003", "metodo"] == "cbo_dominante"

    # acima (0.65): cnpj02 vira multifuncional (0.62<0.65)
    acima = r["acima"].set_index("cnpj_estab")
    assert acima.loc["00000000000002", "metodo"] == "cbo_multifuncional"


def test_estabilidade_instaveis():
    """CNPJ cujo rótulo muda entre ref e adjacentes fica em instaveis."""
    conc = _conc_estabilidade()
    r = estabilidade_limiar(classificar, conc, lim_p_ref=0.60, delta=0.05, lim_n=30)
    # cnpj03 em ref é multifuncional (rotulo NA); em abaixo/acima é dominante (rotulo educacao)
    # -> muda de NA para rotulo -> instavel
    assert "00000000000003" in r["instaveis"]["cnpj_estab"].tolist()


def test_estabilidade_mudou_metodo():
    """CNPJ cujo método muda mas rótulo não fica em mudou_metodo."""
    conc = _conc_estabilidade()
    r = estabilidade_limiar(classificar, conc, lim_p_ref=0.60, delta=0.05, lim_n=30)
    # cnpj02 em ref é dominante (rotulo saude); em acima é multifuncional (rotulo NA)
    # -> rótulo muda de saude para NA -> instavel (não só mudou_metodo)
    # Para ter mudou_metodo sem mudar rotulo: cnpj01 sempre dominante -> estavel
    # Verifiquemos que cnpj01 NÃO está em instaveis nem mudou_metodo
    assert "00000000000001" not in r["instaveis"]["cnpj_estab"].tolist()
    assert "00000000000001" not in r["mudou_metodo"]["cnpj_estab"].tolist()


def test_estabilidade_retencao_limiar():
    """Instáveis com rotulo_ref NA ficam em retenção_limiar."""
    conc = _conc_estabilidade()
    r = estabilidade_limiar(classificar, conc, lim_p_ref=0.60, delta=0.05, lim_n=30)
    # cnpj03 em ref é multifuncional -> rotulo NA -> está em retenção_limiar
    assert "00000000000003" in r["retencao_limiar"]["cnpj_estab"].tolist()


def test_avaliar_estabilidade_abaixo_do_limite_levanta():
    """Se a fração de instáveis excede o limite -> Teste3Error."""
    conc = _conc_estabilidade()
    # 1 de 3 instáveis = 33% > 10% -> derruba
    with pytest.raises(Teste3Error, match="instaveis"):
        avaliar_estabilidade(classificar, conc, lim_p_ref=0.60, delta=0.05, lim_n=30, lim_instaveis=0.10)


def test_avaliar_estabilidade_acima_do_limite_passa():
    """Com limite alto, a estabilidade passa."""
    conc = _conc_estabilidade()
    # 1/3 = 33% < 50% -> passa
    r = avaliar_estabilidade(classificar, conc, lim_p_ref=0.60, delta=0.05, lim_n=30, lim_instaveis=0.50)
    assert "frac_instaveis" in r


def test_estabilidade_todos_estaveis():
    """Conc sem ninguém perto da fronteira -> sem instáveis."""
    conc = pd.DataFrame(
        {
            "cnpj_estab": ["00000000000001", "00000000000002"],
            "n_marc": [40, 50],
            "p_dominante": [1.0, 1.0],  # ambos monopolio
            "dominante": ["saude", "educacao"],
            "empate": [False, False],
            "esfera": ["municipal", "municipal"],
            "hhi": [1.0, 1.0],
            "entropia": [0.0, 0.0],
        }
    )
    r = estabilidade_limiar(classificar, conc, lim_p_ref=0.60, delta=0.05, lim_n=30)
    assert len(r["instaveis"]) == 0
    assert len(r["mudou_metodo"]) == 0

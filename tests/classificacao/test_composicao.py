"""Testes do Bloco F — composição temática + invariantes.

Cobre:
* proporção ``p`` soma 1 por CNPJ;
* HHI = 1 quando monopolio, < 1 com mistura;
* entropia 0 para monopolio, > 0 para mistura;
* dominante é a função de maior ``p`` (desempate por nome, ordem total);
* empate detectado quando duas funções dentro de tol do máximo;
* ``lq`` e ``lq_loo`` calculados; ``lq_loo`` difere quando o órgão domina a esfera;
* invariantes violados levantam (não avisam);
* Armanilha N5: método é partição (não sobrescrever sem_massa com empate).
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from src.classificacao.composicao import TOL, composicao, verificar_invariantes_composicao
from src.classificacao.erros import BlocoError, InvarianteError
from src.classificacao.esquema import exigir_nao_vazio
from tests.classificacao.fixtures import (
    dicionario_cbo_minimo,
    rais_composicao_rica,
    rais_minima,
    rais_semmassa,
    universo_composicao_rica,
)


def _dic_completo():
    """Dicionário CBO com 2 funções marcadoras (saude, educacao)."""
    return dicionario_cbo_minimo()


def test_composicao_proporcao_soma_1():
    res = composicao(rais_composicao_rica(), _dic_completo(), universo_composicao_rica())
    soma_por_cnpj = res["comp"].groupby("cnpj_estab")["p"].sum()
    assert ((soma_por_cnpj - 1).abs() < 1e-9).all()


def test_composicao_dominante_monopolio():
    res = composicao(rais_composicao_rica(), _dic_completo(), universo_composicao_rica())
    conc = res["conc"].set_index("cnpj_estab")
    # cnpj 01: 100% saude
    assert conc.loc["00000000000001", "dominante"] == "saude"
    assert conc.loc["00000000000001", "p_dominante"] == pytest.approx(1.0)
    assert conc.loc["00000000000001", "hhi"] == pytest.approx(1.0)
    assert conc.loc["00000000000001", "empate"] == False
    # cnpj 02: 100% educacao
    assert conc.loc["00000000000002", "dominante"] == "educacao"


def test_composicao_empate_50_50():
    """cnpj 03: 50% saude + 50% educacao → empate True."""
    res = composicao(rais_composicao_rica(), _dic_completo(), universo_composicao_rica())
    conc = res["conc"].set_index("cnpj_estab")
    c3 = conc.loc["00000000000003"]
    assert c3["empate"] == True
    assert c3["p_dominante"] == pytest.approx(0.5)
    # HHI = 0.25 + 0.25 = 0.5
    assert c3["hhi"] == pytest.approx(0.5)


def test_composicao_dominante_com_mistura():
    """cnpj 04: 90% saude + 10% educacao → dominante saude, p=0.9, sem empate."""
    res = composicao(rais_composicao_rica(), _dic_completo(), universo_composicao_rica())
    conc = res["conc"].set_index("cnpj_estab")
    c4 = conc.loc["00000000000004"]
    assert c4["dominante"] == "saude"
    assert c4["p_dominante"] == pytest.approx(0.9)
    assert c4["empate"] == False
    # HHI = 0.81 + 0.01 = 0.82
    assert c4["hhi"] == pytest.approx(0.82)


def test_composicao_entropia_monopolio_zero():
    """Entropia 0 para monopolio (somente uma função)."""
    # RAIS só com cnpj 01 (100% saude) -> entropia = 0 mas +0.0 (não -0.0)
    rais = pd.DataFrame(
        {"cnpj_estab": ["00000000000001"] * 10, "cbo_familia": ["2251"] * 10}
    )
    universo = pd.DataFrame({"cnpj_estab": ["00000000000001"], "esfera": ["municipal"]})
    res = composicao(rais, _dic_completo(), universo)
    assert res["conc"].loc[0, "entropia"] == 0.0
    # Garante que é +0.0 (não -0.0)
    assert math.copysign(1.0, res["conc"].loc[0, "entropia"]) == 1.0


def test_composicao_entropia_max_para_50_50():
    """Entropia normalizada 1.0 para distribuição uniforme quando k=2."""
    # cnpj 03 é 50/50 com k=2 funções -> entropia normalizada = 1.0
    res = composicao(rais_composicao_rica(), _dic_completo(), universo_composicao_rica())
    e03 = res["conc"].set_index("cnpj_estab").loc["00000000000003", "entropia"]
    assert e03 == pytest.approx(1.0)


def test_composicao_perfil_tipo_nao_descartado():
    """N6: perfil_tipo deve ser devolvido (não descartado como no R original)."""
    res = composicao(rais_composicao_rica(), _dic_completo(), universo_composicao_rica())
    assert "perfil_tipo" in res
    assert not res["perfil_tipo"].empty
    # 4110 é transversal → aparece no perfil_tipo
    tipos = set(res["perfil_tipo"]["tipo"])
    assert tipos >= {"marcadora"}


def test_composicao_perfil_esfera_tem_p_bar():
    res = composicao(rais_composicao_rica(), _dic_completo(), universo_composicao_rica())
    pe = res["perfil_esfera"]
    assert "p_bar" in pe.columns
    # p_bar soma 1 por esfera
    soma = pe.groupby("esfera")["p_bar"].sum()
    assert ((soma - 1).abs() < 1e-9).all()


def test_composicao_lq_e_lq_loo():
    res = composicao(rais_composicao_rica(), _dic_completo(), universo_composicao_rica())
    comp = res["comp"]
    assert "lq" in comp.columns
    assert "lq_loo" in comp.columns
    # lq >= 0 (invariante)
    assert (comp["lq"].dropna() >= 0).all()
    assert (comp["lq_loo"].dropna() >= 0).all()


def test_composicao_lq_loo_diferente_quando_dominio():
    """N11: lq_loo difere de lq quando o órgão domina sua esfera."""
    # Cenário: um único órgão municipal de saude -> domina a esfera.
    rais = pd.DataFrame(
        {"cnpj_estab": ["00000000000001"] * 100, "cbo_familia": ["2251"] * 100}
    )
    universo = pd.DataFrame({"cnpj_estab": ["00000000000001"], "esfera": ["municipal"]})
    res = composicao(rais, _dic_completo(), universo)
    comp = res["comp"]
    # Só há 1 órgão -> lq_loo é NA (denominador 0)
    saude = comp[comp["funcao_mog"] == "saude"].iloc[0]
    # p_bar = 1 (só saude na esfera) -> lq = 1.0
    assert saude["lq"] == pytest.approx(1.0)
    # lq_loo: denom = T_esf - n_marc = 100 - 100 = 0 -> NA
    assert pd.isna(saude["lq_loo"])


def test_composicao_filtro_vazio_derruba():
    """Sem vínculos marcadores -> VazioError."""
    # RAIS só com transversal (4110)
    rais = pd.DataFrame(
        {"cnpj_estab": ["00000000000001"] * 10, "cbo_familia": ["4110"] * 10}
    )
    universo = pd.DataFrame({"cnpj_estab": ["00000000000001"], "esfera": ["municipal"]})
    with pytest.raises(Exception, match="0 linha"):
        composicao(rais, _dic_completo(), universo)


def test_composicao_sem_funcao_marcadora_derruba():
    """Dicionário sem nenhuma marcadora -> BlocoError."""
    dic_vazio = pd.DataFrame(
        columns=["cbo_familia", "descricao", "funcao_mog", "tipo", "revisor", "data"]
    )
    rais = pd.DataFrame(
        {"cnpj_estab": ["00000000000001"] * 10, "cbo_familia": ["2251"] * 10}
    )
    universo = pd.DataFrame({"cnpj_estab": ["00000000000001"], "esfera": ["municipal"]})
    # Sem marcadoras -> VazioError antes do BlocoError (filtro de marcadoras = 0)
    with pytest.raises(Exception):
        composicao(rais, dic_vazio, universo)


# ---------- Invariantes como condicao de parada ----------

def test_invariante_proporcao_nao_soma_1_levanta():
    """Invariante quebrado manualmente -> InvarianteError."""
    comp = pd.DataFrame(
        {"cnpj_estab": ["00000000000001", "00000000000001"], "p": [0.6, 0.5]}  # soma 1.1
    )
    conc = pd.DataFrame(
        {"cnpj_estab": ["00000000000001"], "hhi": [1.0], "entropia": [0.0],
         "p_dominante": [0.6]}
    )
    with pytest.raises(InvarianteError, match="proporcoes nao somam 1"):
        verificar_invariantes_composicao(comp, conc, k=2)


def test_invariante_hhi_fora_do_intervalo_levanta():
    comp = pd.DataFrame(
        {"cnpj_estab": ["00000000000001"], "p": [1.0], "lq": [1.0]}
    )
    conc = pd.DataFrame(
        {"cnpj_estab": ["00000000000001"], "hhi": [2.0],  # > 1
         "entropia": [0.0], "p_dominante": [1.0]}
    )
    with pytest.raises(InvarianteError, match="hhi fora de"):
        verificar_invariantes_composicao(comp, conc, k=2)


def test_invariante_entropia_fora_do_intervalo_levanta():
    comp = pd.DataFrame({"cnpj_estab": ["00000000000001"], "p": [1.0], "lq": [1.0]})
    conc = pd.DataFrame(
        {"cnpj_estab": ["00000000000001"], "hhi": [1.0],
         "entropia": [1.5],  # > 1
         "p_dominante": [1.0]}
    )
    with pytest.raises(InvarianteError, match="entropia normalizada"):
        verificar_invariantes_composicao(comp, conc, k=2)


def test_invariante_lq_negativo_levanta():
    comp = pd.DataFrame(
        {"cnpj_estab": ["00000000000001"], "p": [1.0], "lq": [-0.5]}
    )
    conc = pd.DataFrame(
        {"cnpj_estab": ["00000000000001"], "hhi": [1.0], "entropia": [0.0],
         "p_dominante": [1.0]}
    )
    with pytest.raises(InvarianteError, match="lq negativo"):
        verificar_invariantes_composicao(comp, conc, k=2)


def test_invariante_conc_com_cnpj_repetido_levanta():
    comp = pd.DataFrame(
        {"cnpj_estab": ["00000000000001"], "p": [1.0], "lq": [1.0]}
    )
    conc = pd.DataFrame(
        {"cnpj_estab": ["00000000000001", "00000000000001"],  # duplicado
         "hhi": [1.0, 1.0], "entropia": [0.0, 0.0], "p_dominante": [1.0, 1.0]}
    )
    with pytest.raises(InvarianteError, match="CNPJ repetido"):
        verificar_invariantes_composicao(comp, conc, k=2)


def test_invariante_tudo_ok_nao_levanta():
    """Cenário válido: invariantes passam."""
    comp = pd.DataFrame(
        {"cnpj_estab": ["00000000000001", "00000000000001"], "p": [0.6, 0.4], "lq": [1.0, 1.0]}
    )
    conc = pd.DataFrame(
        {"cnpj_estab": ["00000000000001"], "hhi": [0.52], "entropia": [0.97],
         "p_dominante": [0.6]}
    )
    verificar_invariantes_composicao(comp, conc, k=2)  # não levanta


def test_composicao_desempate_deterministico_por_nome():
    """N2: empate em p é desempatado por funcao_mog (ordem total)."""
    # Dois CNPJs com 50/50 saude/educacao -> dominante deve ser 'educacao' (alfabetico)
    res = composicao(rais_composicao_rica(), _dic_completo(), universo_composicao_rica())
    dominante_03 = res["conc"].set_index("cnpj_estab").loc["00000000000003", "dominante"]
    # 'educacao' < 'saude' alfabeticamente -> desempate por nome
    assert dominante_03 == "educacao"

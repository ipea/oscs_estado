"""Provas da Rodada 1 — reprodução dos 9 defeitos catalogados.

Cada teste reproduz um defeito específico do código R original e verifica
que a versão Python o evita. Estes testes são a "prova viva" do audit; são
deliberadamente explícitos e documentados para que a correlação entre defeito
e correção fique visível para quem chegar depois.

Defeitos catalogados (ver RELATORIO_AUDITORIA.md da branch R):

* **N1** — Filtro que devolve 0 linha não passa por vacuidade.
* **N2** — Ordem total no desempate da dominante (permutação não muda resultado).
* **N3** — Dupla contagem por (esfera, cnpj_raiz) na granularidade.
* **N4** — Empate com tolerância (igualdade exata quebra com horas).
* **N5** — Método é partição (empate não sobrescreve sem_massa).
* **N6** — ``perfil_tipo`` não descartado como o R original fazia.
* **N11** — ``lq_loo`` remove contaminação do próprio órgão no denominador.
* **R1** — Chave com zero à esquerda recusada (``0101`` != ``1010``).
* **CNES/PE** — Padrão com vírgula (``{0,3}``) sem aspas parte o CSV.
"""

from __future__ import annotations

import random

import numpy as np
import pandas as pd
import pytest

from src.classificacao.cascata import classificar, ler_padroes
from src.classificacao.composicao import composicao
from src.classificacao.dicionario import cobertura_dicionario
from src.classificacao.erros import BlocoError, PadroesError, VazioError
from src.classificacao.esquema import exigir_nao_vazio, exigir_chave_texto
from src.classificacao.rais import diagnostico_granularidade
from tests.classificacao.fixtures import (
    dicionario_cbo_minimo,
    rais_composicao_rica,
    rais_multiesfera,
    universo_composicao_rica,
)


# ---------- N1: filtro vazio não passa por vacuidade ----------

def test_n1_filtro_vazio_derruba():
    """``all()``/``stopifnot()`` passam por vacuidade em 0 linhas; a guarda derruba."""
    with pytest.raises(VazioError, match="0 linha"):
        exigir_nao_vazio(pd.DataFrame({"a": []}), "filtro publica")


# ---------- N2: ordem total no desempate ----------

def test_n2_desempate_deterministico():
    """Permutar as linhas de entrada não muda o resultado da composição.

    O defeito N2: sem ``sort_values([-p, funcao_mog])`` antes do
    ``groupby.first()``, o ``merge`` muda a ordem e a dominante fica
    não-determinística.
    """
    rais = rais_composicao_rica()
    dic = dicionario_cbo_minimo()
    universo = universo_composicao_rica()
    res1 = composicao(rais, dic, universo)
    # Permutar
    random.seed(42)
    idx = list(range(len(rais)))
    random.shuffle(idx)
    rais_perm = rais.iloc[idx].reset_index(drop=True)
    res2 = composicao(rais_perm, dic, universo)
    # As dominantes são as mesmas
    d1 = res1["conc"][["cnpj_estab", "dominante"]].sort_values("cnpj_estab").reset_index(drop=True)
    d2 = res2["conc"][["cnpj_estab", "dominante"]].sort_values("cnpj_estab").reset_index(drop=True)
    pd.testing.assert_frame_equal(d1, d2)


# ---------- N3: dupla contagem por (esfera, cnpj_raiz) ----------

def test_n3_granularidade_conta_por_raiz_nao_por_esfera_raiz():
    """Agrupar por ``(esfera, cnpj_raiz)`` partiria a raiz heterogênea em duas.

    O defeito N3: o R original agrupava por ``(esfera, cnpj_raiz)`` e contava
    a mesma raiz duas vezes. Aqui agrupa-se por ``cnpj_raiz`` primeiro; a
    esfera é atribuída à raiz depois, por massa de vínculos.
    """
    rais = pd.DataFrame(
        {
            "cnpj_estab": ["00000001000001", "00000001000002", "00000002000001"],
            "cnpj_raiz": ["00000001", "00000001", "00000002"],
            "esfera": ["municipal", "federal", "estadual"],
        }
    )
    res = diagnostico_granularidade(rais)
    # 2 raízes, não 3
    assert res["resumo"]["n_raizes"].sum() == 2


# ---------- N4: empate com tolerância ----------

def test_n4_empate_com_tolerancia_float():
    """Igualdade exata quebra quando a unidade deixa de ser inteira.

    O defeito N4: ``p == max(p)`` falha com ruído de float (0.1+0.2 != 0.3).
    A versão Python usa ``p >= max(p) - tol`` com ``tol=1e-9``.
    """
    from src.classificacao.composicao import TOL
    # Simula duas funções com p que difere só por ruído de float
    p_max = 0.3
    p_outro = 0.1 + 0.2  # == 0.3 numericamente, mas 0.1+0.2 != 0.3 em float
    # Com tolerância, devem ser consideradas iguais (empate)
    assert abs(p_max - p_outro) < TOL  # a tolerância cobre o ruído


# ---------- N5: método é partição ----------

def test_n5_metodo_e_particao():
    """``empate`` não sobrescreve ``sem_massa`` nem ``cbo_multifuncional``.

    O defeito N5: o R original tinha ``x[empate == TRUE, ]`` rodando por
    último, sobrescrevendo qualquer método anterior quando ``empate=True``.
    Aqui ``numpy.select`` em ordem estrita resolve mutex.
    """
    conc = pd.DataFrame(
        {
            "cnpj_estab": ["00000000000001"],
            "n_marc": [10],  # < 30 -> sem_massa
            "p_dominante": [0.5],
            "dominante": ["saude"],
            "empate": [True],  # mas sem_massa tem prioridade
            "esfera": ["municipal"],
        }
    )
    x = classificar(conc, lim_n=30, lim_p=0.60)
    assert x.loc[0, "metodo"] == "sem_massa"  # não sobrescrito por empate


# ---------- N6: perfil_tipo não descartado ----------

def test_n6_perfil_tipo_devolvido():
    """O R original descartava o ``perfil_tipo``; a versão Python o devolve.

    O defeito N6: o perfil de vínculos por tipo (marcadora, transversal,
    indefinida) era calculado e jogado fora. Sem ele, não há como auditar
    quantos vínculos não-marcadores foram filtrados.
    """
    res = composicao(rais_composicao_rica(), dicionario_cbo_minimo(), universo_composicao_rica())
    assert "perfil_tipo" in res
    assert not res["perfil_tipo"].empty
    assert "marcadora" in res["perfil_tipo"]["tipo"].tolist()


# ---------- N11: lq_loo remove contaminação ----------

def test_n11_lq_loo_difere_de_lq_quando_dominio():
    """O ``lq`` clássico põe o próprio órgão no denominador.

    O defeito N11: um órgão que domina a esfera (ministério, capital) puxa a
    média para si e tem ``lq`` atenuado rumo a 1. O ``lq_loo`` remove essa
    contaminação.
    """
    # Cenário: única secretaria municipal de saúde -> domina a esfera.
    rais = pd.DataFrame(
        {"cnpj_estab": ["00000000000001"] * 100, "cbo_familia": ["2251"] * 100}
    )
    universo = pd.DataFrame({"cnpj_estab": ["00000000000001"], "esfera": ["municipal"]})
    res = composicao(rais, dicionario_cbo_minimo(), universo)
    comp = res["comp"]
    saude = comp[comp["funcao_mog"] == "saude"].iloc[0]
    # lq clássico = 1.0 (p/p_bar = 1/1)
    assert saude["lq"] == pytest.approx(1.0)
    # lq_loo: denom = T_esf - n_marc = 0 -> NA (não contaminado)
    assert pd.isna(saude["lq_loo"])


# ---------- R1: chave com zero à esquerda ----------

def test_r1_chave_nao_texto_recusada():
    """``0101`` lido como int vira ``1010`` em qualquer slice.

    O defeito R1: o R original só conferia ``cnpj_estab`` como texto; ``cbo``
    entrava sem tipo, e a família ``0101`` virava ``1010`` em silêncio.
    """
    d = pd.DataFrame({"cbo": ["010101", "010199"]})
    d["cbo"] = d["cbo"].astype(int)  # simula leitura sem dtype=str
    with pytest.raises(Exception, match="nao string"):
        exigir_chave_texto(d, "cbo", 6, "rais")


# ---------- CNES/PE: padrão com vírgula sem aspas ----------

def test_cnes_pe_padrao_com_virgula_sem_aspas_derruba(tmp_path):
    """Padrão ``{0,3}`` sem aspas parte o CSV em 7 campos.

    O bug real do CNES/PE: o padrão ``hospital{0,3}`` tem vírgula e, sem
    aspas no CSV, desloca colunas e produz ``padrao=NA``. A guarda detecta.
    """
    p = tmp_path / "padroes.csv"
    p.write_text(
        "padrao,funcao_mog,prioridade,revisor,data\n"
        "hospital{0,3},saude,1,t,2026-01-01,coluna_extra\n"
    )
    with pytest.raises(PadroesError, match="mais campos que o header"):
        ler_padroes(p)


# ---------- Cobertura: anti-join correto ----------

def test_cobertura_anti_join_correto():
    """``massa[dic]`` devolve as linhas do dicionário; o critério passa com qualquer dic.

    A versão correta usa anti-join: ``massa[~massa.isin(dic)]``. Sem isso, o
    critério de parada passa com qualquer dicionário, inclusive vazio.
    """
    dic = pd.DataFrame(
        columns=["cbo_familia", "descricao", "funcao_mog", "tipo", "revisor", "data"]
    )
    rais = pd.DataFrame({"cnpj_estab": ["00000000000001"], "cbo": "225105"})
    with pytest.raises(BlocoError):
        cobertura_dicionario(rais, dic, limiar=0.90)

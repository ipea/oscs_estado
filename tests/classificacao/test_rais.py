"""Testes do Bloco B — rais e granularidade.

Cobre:
* adapter canoniza colunas e filtra públicos;
* ler_rais valida chaves (cnpj_estab, cbo, municipio);
* anexar_esfera faz left join e reporta sem-esfera;
* diagnostico_granularidade conta por raiz (não por (esfera, raiz)) — N3;
* raiz heterogênea em duas esferas é reportada em raizes_multiesfera.
"""

from __future__ import annotations

import pandas as pd
import pytest

from src.classificacao.auditoria import relatorio
from src.classificacao.rais import (
    adapter_extracao,
    anexar_esfera,
    diagnostico_granularidade,
    ler_rais,
)
from tests.classificacao.fixtures import rais_minima


# ---------- adapter_extracao ----------

def test_adapter_filtra_publicos_e_canoniza():
    df = rais_minima()
    out = adapter_extracao(df)
    # 4 públicos, 1 privado filtrado
    assert len(out) == 4
    assert "cnpj_estab" in out.columns
    assert "cbo" in out.columns
    assert "natureza_juridica" in out.columns
    # Nenhum privado restou
    assert (df["tipo_empregador"] == "publico").sum() == 4


def test_adapter_registra_passo_de_auditoria():
    from src.classificacao.auditoria import novo_log
    log = novo_log()
    adapter_extracao(rais_minima(), log=log)
    r = relatorio(log)
    assert not r.empty
    assert "filtro de publicos" in r.iloc[0]["passo"]


# ---------- ler_rais ----------

def test_ler_rais_aceita_dataframe_adaptado():
    df = rais_minima()
    adaptado = adapter_extracao(df)
    # Passa um DataFrame: ler_rais só valida chaves.
    out = ler_rais(adaptado)
    assert len(out) == 4
    assert out["cnpj_estab"].str.len().eq(14).all()
    assert out["cbo"].str.len().eq(6).all()


def test_ler_rais_corrigir_chaves_restaura_zeros():
    df = rais_minima()
    adaptado = adapter_extracao(df)
    # Quebra cnpj para int (perde zero à esquerda)
    quebrado = adaptado.copy()
    quebrado["cnpj_estab"] = quebrado["cnpj_estab"].astype(int)
    quebrado["cbo"] = quebrado["cbo"].astype(int)
    out = ler_rais(quebrado, corrigir_chaves=True)
    assert out["cnpj_estab"].str.len().eq(14).all()
    assert out["cbo"].str.len().eq(6).all()


def test_ler_rais_rejeita_cbo_nao_texto_sem_corrigir():
    df = rais_minima()
    adaptado = adapter_extracao(df)
    quebrado = adaptado.copy()
    quebrado["cbo"] = quebrado["cbo"].astype(int)
    with pytest.raises(Exception, match="nao string"):
        ler_rais(quebrado, corrigir_chaves=False)


# ---------- anexar_esfera ----------

def test_anexar_esfera_left_join():
    rais = adapter_extracao(rais_minima())
    universo = pd.DataFrame(
        {
            "cnpj_estab": ["00000000000001", "00000000000003", "00000000000004"],
            "esfera": ["municipal", "federal", "estadual"],
        }
    )
    out = anexar_esfera(rais, universo)
    r = out["rais"]
    # Todos ainda estão (left join não perde)
    assert len(r) == 4
    # cnpj 00000000000002 não está no universo -> nao_classificada
    sem = r[r["cnpj_estab"] == "00000000000002"]
    assert sem["esfera"].iloc[0] == "nao_classificada"
    assert out["n_sem_esfera"] == 1


def test_anexar_esfera_adiciona_cnpj_raiz():
    rais = adapter_extracao(rais_minima())
    universo = pd.DataFrame({"cnpj_estab": ["00000000000001"], "esfera": ["municipal"]})
    out = anexar_esfera(rais, universo)
    assert "cnpj_raiz" in out["rais"].columns
    assert out["rais"]["cnpj_raiz"].str.len().eq(8).all()


# ---------- diagnostico_granularidade ----------

def test_diagnostico_conta_por_raiz_nao_por_esfera_raiz():
    """N3: agrupar por (esfera, raiz) partiria a raiz heterogênea em duas."""
    rais = pd.DataFrame(
        {
            "cnpj_estab": ["00000001000001", "00000001000002", "00000002000001"],
            "cnpj_raiz": ["00000001", "00000001", "00000002"],
            "esfera": ["municipal", "federal", "estadual"],
        }
    )
    res = diagnostico_granularidade(rais)
    # 2 raízes reais, não 3 (que seria o bug por (esfera, raiz))
    assert res["resumo"]["n_raizes"].sum() == 2
    # Raiz 00000001 está em duas esferas -> reportada
    assert "00000001" in res["raizes_multiesfera"]["cnpj_raiz"].tolist()


def test_diagnostico_mediana_e_prop_raiz_unica():
    rais = pd.DataFrame(
        {
            "cnpj_estab": ["00000001000001", "00000001000002", "00000002000001"],
            "cnpj_raiz": ["00000001", "00000001", "00000002"],
            "esfera": ["municipal", "municipal", "municipal"],
        }
    )
    res = diagnostico_granularidade(rais)
    # mediana_estab = 1.5 (raiz 1 tem 2 estab, raiz 2 tem 1)
    # prop_raiz_unica = 1 de 2 = 0.5
    s = res["resumo"].iloc[0]
    assert s["n_raizes"] == 2
    assert s["mediana_estab"] == 1.5
    assert s["prop_raiz_unica"] == 0.5
    assert s["n_vinc"] == 3


def test_diagnostico_conservacao_de_raizes_no_log():
    from src.classificacao.auditoria import novo_log
    log = novo_log()
    rais = pd.DataFrame(
        {
            "cnpj_estab": ["00000001000001", "00000001000002"],
            "cnpj_raiz": ["00000001", "00000001"],
            "esfera": ["municipal", "municipal"],
        }
    )
    diagnostico_granularidade(rais, log=log)
    r = relatorio(log)
    # Conservação: soma das raízes por esfera = total de raízes
    conservacao = r[r["passo"] == "blocoB: raizes conservadas"]
    assert conservacao["conforme"].iloc[0]

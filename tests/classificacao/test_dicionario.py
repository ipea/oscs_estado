"""Testes do Bloco E — dicionário de CBO e cobertura.

Cobre:
* leitura do dicionário CSV portado (separador ``;``);
* domínio fechado de ``tipo`` — "Marcadora" rejeitado;
* marcadora exige função; transversal/indefinida exigem função ausente;
* ``revisor`` e ``data`` obrigatórios;
* cobertura: anti-join ```massa[~massa.isin(dic)]```, limiar em massa acumulada;
* ordem total no desempate (``-N, cbo_familia``);
* família grande faltante dentro dos 90% derruba; família rara fora, não.
"""

from __future__ import annotations

import pandas as pd
import pytest

from src.classificacao.dicionario import cobertura_dicionario, ler_dicionario
from src.classificacao.erros import BlocoError, DicionarioError
from tests.classificacao.fixtures import dicionario_cbo_minimo


# ---------- ler_dicionario ----------

def test_ler_dicionario_csv_portado(cbo_funcao_path):
    d = ler_dicionario(cbo_funcao_path)
    assert set(["cbo_familia", "descricao", "funcao_mog", "tipo"]).issubset(d.columns)
    assert set(d["tipo"].unique()).issubset({"marcadora", "transversal", "indefinida"})
    # O dicionário portado tem 4 dígitos sem zero à esquerda (2251, 2235 etc.)
    assert d["cbo_familia"].str.len().eq(4).all()


def test_ler_dicionario_rejeita_tipo_fora_dominio(tmp_path):
    p = tmp_path / "dic.csv"
    p.write_text(
        "cbo_familia;descricao;funcao_mog;tipo;revisor;data\n"
        "2251;medicos;saude;Marcadora;teste;2026-01-01\n"
    )
    with pytest.raises(DicionarioError, match="fora do dominio"):
        ler_dicionario(p)


def test_ler_dicionario_rejeita_marcadora_sem_funcao(tmp_path):
    p = tmp_path / "dic.csv"
    p.write_text(
        "cbo_familia;descricao;funcao_mog;tipo;revisor;data\n"
        "2251;medicos;;marcadora;teste;2026-01-01\n"
    )
    with pytest.raises(DicionarioError, match="marcadora.*sem funcao_mog"):
        ler_dicionario(p)


def test_ler_dicionario_rejeita_transversal_com_funcao(tmp_path):
    p = tmp_path / "dic.csv"
    p.write_text(
        "cbo_familia;descricao;funcao_mog;tipo;revisor;data\n"
        "4110;escriturarios;administracao;transversal;teste;2026-01-01\n"
    )
    with pytest.raises(DicionarioError, match="nao marcadora.*com funcao_mog"):
        ler_dicionario(p)


def test_ler_dicionario_rejeita_sem_revisor(tmp_path):
    p = tmp_path / "dic.csv"
    p.write_text(
        "cbo_familia;descricao;funcao_mog;tipo;revisor;data\n"
        "2251;medicos;saude;marcadora;;2026-01-01\n"
    )
    with pytest.raises(DicionarioError, match="sem revisor ou data"):
        ler_dicionario(p)


# ---------- cobertura_dicionario ----------

def _rais_com_massa(familia_n, familia_faltante):
    """Monta RAIS com ``familia_n`` pequena + ``familia_faltante`` grande."""
    rows = []
    # Família grande (90% da massa) que falta no dicionário:
    for i in range(90):
        rows.append({"cnpj_estab": f"{i:014d}", "cbo": familia_faltante + "05"})
    # Família pequena (10%) que está no dicionário:
    for i in range(10):
        rows.append({"cnpj_estab": f"{1000+i:014d}", "cbo": familia_n + "05"})
    return pd.DataFrame(rows)


def test_cobertura_familia_grande_faltante_derruba():
    dic = dicionario_cbo_minimo()
    rais = _rais_com_massa("2251", "9999")  # 9999 = 90% da massa, falta no dic
    with pytest.raises(BlocoError, match="sem classificacao dentro dos 90%"):
        cobertura_dicionario(rais, dic, limiar=0.90)


def test_cobertura_familia_rara_faltante_nao_derruba():
    """Família fora dos 90% da massa pode faltar sem derrubar."""
    dic = dicionario_cbo_minimo()
    # Inverte: 90% são 2251 (no dic), 10% são 9999 (falta).
    rais = pd.DataFrame(
        [{"cnpj_estab": f"{i:014d}", "cbo": "225105"} for i in range(90)]
        + [{"cnpj_estab": f"{1000+i:014d}", "cbo": "999905"} for i in range(10)]
    )
    out = cobertura_dicionario(rais, dic, limiar=0.90)
    # 9999 está fora dos 90% -> faltantes vazio
    assert out["faltantes"].empty


def test_cobertura_ordem_total_no_desempate():
    """A família que cruza o limiar é determinística (N2)."""
    dic = dicionario_cbo_minimo()
    rais = pd.DataFrame(
        [{"cnpj_estab": f"{i:014d}", "cbo": "225105"} for i in range(50)]
        + [{"cnpj_estab": f"{1000+i:014d}", "cbo": "231205"} for i in range(50)]
    )
    # Permuta as linhas: o resultado não pode mudar.
    import random
    random.seed(42)
    idx = list(range(len(rais)))
    random.shuffle(idx)
    rais_perm = rais.iloc[idx].reset_index(drop=True)
    out1 = cobertura_dicionario(rais, dic, limiar=0.90)
    out2 = cobertura_dicionario(rais_perm, dic, limiar=0.90)
    # Massa acumulada é a mesma independente da ordem de entrada
    pd.testing.assert_series_equal(
        out1["massa"]["acum"].reset_index(drop=True),
        out2["massa"]["acum"].reset_index(drop=True),
    )


def test_cobertura_dicionario_vazio_nao_passa():
    """Anti-join com dicionário vazio: todas famílias faltam -> derruba."""
    dic = pd.DataFrame(
        columns=["cbo_familia", "descricao", "funcao_mog", "tipo", "revisor", "data"]
    )
    rais = pd.DataFrame({"cnpj_estab": ["00000000000001"], "cbo": "225105"})
    with pytest.raises(BlocoError):
        cobertura_dicionario(rais, dic, limiar=0.90)


def test_cobertura_familia_vazia_nao_entra_na_massa():
    """cbo vazio (substring 0:4 = "") não deve contar como família."""
    dic = dicionario_cbo_minimo()
    rais = pd.DataFrame(
        {
            "cnpj_estab": ["00000000000001", "00000000000002"],
            "cbo": ["225105", ""],  # segunda linha com cbo vazio
        }
    )
    out = cobertura_dicionario(rais, dic, limiar=0.90)
    # A massa não inclui a família vazia
    assert "" not in out["massa"]["cbo_familia"].tolist()

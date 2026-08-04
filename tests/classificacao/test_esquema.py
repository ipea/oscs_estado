"""Testes do Bloco A — esquema.

Cobre os modos de falha caros do pipeline, catalogados na auditoria do R:

* **N1** — filtro vazio não passa por vacuidade: ``exigir_nao_vazio`` derruba.
* **R1** — chave não-texto recusada: ``0101`` lido como int **não** vira
  ``1010`` em silêncio; a guarda exige ``corrigir=True`` para restaurar zeros.
* chave com largura errada é recusada com exemplos na mensagem.
* chave duplicada é recusada (junção multiplicaria linhas).
* ``exigir_colunas`` aceita str ou iterable e lista as colunas encontradas.
"""

from __future__ import annotations

import pandas as pd
import pytest

from src.classificacao.auditoria import novo_log, relatorio
from src.classificacao.erros import (
    ChaveUnicaError,
    EsquemaError,
    TipoChaveError,
    VazioError,
)
from src.classificacao.esquema import (
    exigir_chave_texto,
    exigir_chave_unica,
    exigir_colunas,
    exigir_nao_vazio,
)


# ---------- exigir_colunas ----------

def test_exigir_colunas_presentes_nao_faz_nada():
    d = pd.DataFrame({"a": [1], "b": [2]})
    exigir_colunas(d, ["a", "b"], "tabela")  # não levanta


def test_exigir_colunas_aceita_str_simples():
    d = pd.DataFrame({"a": [1]})
    exigir_colunas(d, "a", "tabela")  # não levanta


def test_exigir_colunas_faltantes_lista_encontradas():
    d = pd.DataFrame({"a": [1], "b": [2]})
    with pytest.raises(EsquemaError) as exc:
        exigir_colunas(d, ["a", "c", "d"], "tabela")
    msg = str(exc.value)
    assert "c" in msg and "d" in msg
    assert "a" in msg and "b" in msg  # lista as encontradas também


# ---------- exigir_nao_vazio ----------

def test_exigir_nao_vazio_com_dados_nao_faz_nada():
    exigir_nao_vazio(pd.DataFrame({"a": [1]}), "tabela")  # não levanta


def test_exigir_nao_vazio_derruba_filtro_vazio():
    """N1: filtro que devolve 0 linha derruba explícito, não por vacuidade."""
    with pytest.raises(VazioError, match="0 linha"):
        exigir_nao_vazio(pd.DataFrame({"a": []}), "rais publica")


# ---------- exigir_chave_texto ----------

def test_chave_texto_valida_nao_faz_nada():
    d = pd.DataFrame({"cnpj": ["00000000000001", "00000000000002"]})
    exigir_chave_texto(d, "cnpj", 14, "rais")  # não levanta


def test_chave_nao_texto_eh_recusada():
    """R1: 0101 lido como int não vira 1010 em silêncio."""
    d = pd.DataFrame({"cbo": ["010101", "010199"]})
    # Força numérico para simular leitura sem dtype=str
    d["cbo"] = d["cbo"].astype(int)
    with pytest.raises(TipoChaveError, match="nao string"):
        exigir_chave_texto(d, "cbo", 6, "rais")


def test_chave_nao_texto_corrigir_restaura_zeros():
    """corrigir=True restaura zeros à esquerda sem estourar em 14 dígitos."""
    d = pd.DataFrame({"cnpj": [1, 2, 99999999999999]})
    log = novo_log()
    exigir_chave_texto(d, "cnpj", 14, "rais", corrigir=True, log=log)
    assert d["cnpj"].iloc[0] == "00000000000001"
    assert d["cnpj"].iloc[1] == "00000000000002"
    assert d["cnpj"].iloc[2] == "99999999999999"  # 14 dígitos, sem NA
    # Auditoria registra a correção
    assert len(relatorio(log)) == 1
    assert "zeros restaurados" in relatorio(log).loc[0, "passo"]


def test_chave_corrigir_registra_passo_de_auditoria():
    d = pd.DataFrame({"cbo": [101, 2235]})
    log = novo_log()
    exigir_chave_texto(d, "cbo", 6, "rais", corrigir=True, log=log)
    r = relatorio(log)
    assert not r.empty
    assert r.loc[0, "sinal_declarado"] == "igual"


def test_chave_com_largura_errada_eh_recusada():
    d = pd.DataFrame({"cnpj": ["00000000000001", "123"]})  # uma com 14, outra com 3
    with pytest.raises(TipoChaveError, match="nao tem 14 caracteres"):
        exigir_chave_texto(d, "cnpj", 14, "rais")


def test_chave_com_na_eh_recusada():
    d = pd.DataFrame({"cnpj": ["00000000000001", None]})
    with pytest.raises(TipoChaveError):
        exigir_chave_texto(d, "cnpj", 14, "rais")


def test_chave_corrigir_com_na_preserva_na_e_recusada_na_largura():
    """Após correção, NA continua NA e é detectado pela guarda de largura."""
    d = pd.DataFrame({"cnpj": [1.0, float("nan")]})
    with pytest.raises(TipoChaveError):
        exigir_chave_texto(d, "cnpj", 14, "rais", corrigir=True)


# ---------- exigir_chave_unica ----------

def test_chave_unica_sem_duplicata_nao_faz_nada():
    d = pd.DataFrame({"cnpj": ["00000000000001", "00000000000002"]})
    exigir_chave_unica(d, "cnpj", "universo")  # não levanta


def test_chave_com_duplicata_eh_recusada():
    d = pd.DataFrame(
        {"cnpj": ["00000000000001", "00000000000001", "00000000000002"]}
    )
    with pytest.raises(ChaveUnicaError, match="1 valor.*repetido"):
        exigir_chave_unica(d, "cnpj", "universo")


def test_chave_unica_mensagem_lista_exemplos():
    d = pd.DataFrame(
        {
            "cnpj": [
                "00000000000001",
                "00000000000001",
                "00000000000002",
                "00000000000002",
            ]
        }
    )
    with pytest.raises(ChaveUnicaError) as exc:
        exigir_chave_unica(d, "cnpj", "universo")
    msg = str(exc.value)
    assert "00000000000001" in msg
    assert "00000000000002" in msg
    assert "2 valor" in msg  # dois unicos duplicados

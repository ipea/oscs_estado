"""Testes do Bloco A — auditoria.

Cobre:
* registro acumula por mutação (novo_log/registrar/relatorio);
* sinal ``reduz`` admite igual (não-crescente), ``aumenta`` admite igual;
* sinal ``igual`` exige conservação; ``qualquer`` sempre conforme;
* ``validar_log`` derruba apenas quando algum passo viola, e a mensagem aponta.
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from src.classificacao.auditoria import (
    novo_log,
    registrar,
    relatorio,
    validar_log,
)
from src.classificacao.erros import AuditoriaError


def test_novo_log_comeca_vazio():
    log = novo_log()
    assert log.itens == []
    assert relatorio(log).empty


def test_registrar_acumula_por_mutacao():
    log = novo_log()
    registrar(log, "passo 1", "vinculos", 1000, 800, "reduz")
    registrar(log, "passo 2", "cnpj", 800, 800, "igual")
    r = relatorio(log)
    assert len(r) == 2
    assert list(r["passo"]) == ["passo 1", "passo 2"]
    assert r.loc[0, "delta"] == pytest.approx(-200.0)
    assert r.loc[0, "prop"] == pytest.approx(-0.2)


def test_registrar_devolve_log_para_encadeamento():
    log = novo_log()
    out = registrar(log, "p", "u", 10, 10, "igual")
    assert out is log


def test_prop_nan_quando_antes_zero():
    log = novo_log()
    registrar(log, "p", "u", 0, 5, "aumenta")
    r = relatorio(log)
    assert math.isnan(r.loc[0, "prop"])


def test_reduz_admite_igual_nao_crescente():
    """Filtro que legitimamente não remove nada não pode derrubar o pipeline."""
    log = novo_log()
    registrar(log, "filtro", "v", 100, 100, "reduz")
    validar_log(log)  # não levanta


def test_reduz_reprova_se_aumentou():
    log = novo_log()
    registrar(log, "filtro", "v", 100, 110, "reduz")
    with pytest.raises(AuditoriaError, match="violaram o sinal declarado"):
        validar_log(log)


def test_aumenta_admite_igual_nao_decrescente():
    log = novo_log()
    registrar(log, "união", "cnpj", 100, 100, "aumenta")
    validar_log(log)


def test_aumenta_reprova_se_diminuiu():
    log = novo_log()
    registrar(log, "união", "cnpj", 100, 90, "aumenta")
    with pytest.raises(AuditoriaError):
        validar_log(log)


def test_igual_exige_conservacao_exata():
    log = novo_log()
    registrar(log, "conservação", "v", 800, 800, "igual")
    validar_log(log)  # passa

    log2 = novo_log()
    registrar(log2, "conservação", "v", 800, 801, "igual")
    with pytest.raises(AuditoriaError):
        validar_log(log2)


def test_igual_dentro_de_tolerancia_float():
    """Soma de floats com ruído (0.1+0.2) deve contar como igual."""
    log = novo_log()
    registrar(log, "soma", "p", 0.3, 0.1 + 0.2, "igual")
    validar_log(log)  # passa pela tolerância 1e-9


def test_qualquer_sempre_conforme():
    log = novo_log()
    registrar(log, "qualquer", "v", 100, 50, "qualquer")
    registrar(log, "qualquer2", "v", 50, 200, "qualquer")
    validar_log(log)


def test_validar_log_mensagem_aponta_passos_maus():
    log = novo_log()
    registrar(log, "bom", "v", 100, 90, "reduz")
    registrar(log, "mau", "v", 90, 100, "reduz")
    with pytest.raises(AuditoriaError) as exc:
        validar_log(log)
    msg = str(exc.value)
    assert "mau" in msg
    assert "reduz" in msg
    assert "100" in msg  # depois
    assert "bom" not in msg  # só os maus aparecem


def test_validar_log_vazio_passa():
    log = novo_log()
    r = validar_log(log)
    assert r.empty


def test_sinal_invalido_eh_erro_de_programacao():
    log = novo_log()
    with pytest.raises(ValueError, match="sinal"):
        registrar(log, "p", "u", 10, 10, "cresce")  # sinal não existe


def test_relatorio_tem_colunas_esperadas():
    log = novo_log()
    registrar(log, "p", "u", 10, 8, "reduz")
    r = relatorio(log)
    esperadas = {
        "passo",
        "unidade",
        "antes",
        "depois",
        "delta",
        "prop",
        "sinal_declarado",
        "sinal_observado",
        "conforme",
    }
    assert esperadas.issubset(set(r.columns))

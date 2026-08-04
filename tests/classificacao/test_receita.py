"""Testes do Bloco D — enriquecimento com a Receita Federal.

Cobre:
* leitura do cadastro RFB com validação de chaves;
* left join universo ← RFB (não perde CNPJ sem cadastro);
* divergência de NJ entre RAIS e Receita é reportada (não silenciada);
* concordância de NJ registrada no log.
"""

from __future__ import annotations

import pandas as pd

from src.classificacao.auditoria import novo_log, relatorio
from src.classificacao.receita import enriquecer_universo, ler_receita
from tests.classificacao.fixtures import rfb_minimo


def test_enriquecer_universo_left_join_nao_perde():
    universo = pd.DataFrame(
        {
            "cnpj_estab": ["00000000000001", "00000000000002", "00000000000099"],
            "esfera": ["municipal", "municipal", "federal"],
            "natureza_juridica": ["1031", "1031", "1015"],
        }
    )
    rfb = rfb_minimo()
    out = enriquecer_universo(universo, rfb)
    u = out["universo"]
    # 3 CNPJs vezes 1 + RFB colunas; cnpj 99 sem cadastro -> razao_social NA
    assert len(u) == 3
    assert u["razao_social"].notna().sum() == 2
    assert u[u["cnpj_estab"] == "00000000000099"]["razao_social"].isna().iloc[0]


def test_enriquecer_reporta_divergencia_nj():
    universo = pd.DataFrame(
        {
            "cnpj_estab": ["00000000000001", "00000000000002"],
            "esfera": ["municipal", "municipal"],
            "natureza_juridica": ["1031", "1015"],  # segundo diverge do RFB
        }
    )
    rfb = rfb_minimo()
    out = enriquecer_universo(universo, rfb)
    div = out["divergencias_nj"]
    # CNPJ 02 tem NJ 1015 na RAIS e 1031 na RFB -> reportado
    assert not div.empty
    assert ((div["natureza_juridica"] == "1015") & (div["natureza_juridica_rfb"] == "1031")).any()


def test_enriquecer_sem_divergencia_devolve_vazio():
    universo = pd.DataFrame(
        {
            "cnpj_estab": ["00000000000001", "00000000000003"],
            "esfera": ["municipal", "federal"],
            "natureza_juridica": ["1031", "1015"],  # ambas concordam com RFB
        }
    )
    rfb = rfb_minimo()
    out = enriquecer_universo(universo, rfb)
    assert out["divergencias_nj"].empty


def test_enriquecer_registra_concordancia_no_log():
    universo = pd.DataFrame(
        {
            "cnpj_estab": ["00000000000001"],
            "esfera": ["municipal"],
            "natureza_juridica": ["1031"],
        }
    )
    log = novo_log()
    out = enriquecer_universo(universo, rfb_minimo(), log=log)
    r = relatorio(log)
    passo = r[r["passo"].str.contains("concordante")]
    assert not passo.empty
    assert passo["conforme"].iloc[0]


def test_ler_receita_valida_cnpj_e_cnae(tmp_path):
    p = tmp_path / "rfb.csv"
    p.write_text(
        "cnpj_estab,razao_social,nome_fantasia,cnae_principal,cnae_secundarios,natureza_juridica,situacao_cadastral\n"
        "00000000000001,X,,8610101,,1031,02\n"
    )
    d = ler_receita(p)
    assert d["cnpj_estab"].str.len().eq(14).all()
    assert d["cnae_principal"].str.len().eq(7).all()

"""Teste de integração do pipeline completo.

Monta uma RAIS sintética, os dicionários portados, e executa
:func:`rodar_pipeline` ponta a ponta, verificando que:

* o log de auditoria passa em todas as validações;
* a reconferência concorda com o caminho principal;
* os artefatos são gravados em disco;
* a classificação tem o número esperado de CNPJs rotulados.

Não depende de banco de dados nem de API: tudo é DataFrame em memória.
"""

from __future__ import annotations

import pandas as pd
import pytest

from src.classificacao.entregas import md5_arquivo
from src.classificacao.pipeline import rodar_pipeline


def _rais_sintetica() -> pd.DataFrame:
    """RAIS com 5 estabelecimentos públicos cobrindo vários cenários."""
    rows = []
    # Orgao 1: 40 enfermeiros (saude) -> dominante
    for _ in range(40):
        rows.append({
            "cnpj_estab": "00000000000001", "cbo": "223505",
            "natureza_juridica": "1031", "municipio": "5300108",
        })
    # Orgao 2: 50 professores (educacao) -> dominante
    for _ in range(50):
        rows.append({
            "cnpj_estab": "00000000000002", "cbo": "231205",
            "natureza_juridica": "1031", "municipio": "5300108",
        })
    # Orgao 3: 30 saude + 30 educacao -> empate
    for _ in range(30):
        rows.append({
            "cnpj_estab": "00000000000003", "cbo": "225105",
            "natureza_juridica": "1031", "municipio": "5300108",
        })
    for _ in range(30):
        rows.append({
            "cnpj_estab": "00000000000003", "cbo": "231205",
            "natureza_juridica": "1031", "municipio": "5300108",
        })
    # Orgao 4: 5 vinculos (pouca massa) -> sem_massa -> indeterminado
    for _ in range(5):
        rows.append({
            "cnpj_estab": "00000000000004", "cbo": "225105",
            "natureza_juridica": "1015", "municipio": "5300108",
        })
    return pd.DataFrame(rows)


def test_pipeline_completo_ponta_a_ponta(tmp_path, mapa_nj_path, cbo_funcao_path,
                                          cnae_funcao_path, padroes_path):
    """Executa o pipeline completo com RAIS sintética e dicionários portados."""
    rais = _rais_sintetica()
    # Grava a RAIS em parquet para o pipeline ler via pyarrow.
    rais_path = tmp_path / "rais.parquet"
    rais.to_parquet(rais_path, engine="pyarrow", index=False)

    destino = tmp_path / "saida"

    res = rodar_pipeline(
        rais_path=rais_path,
        mapa_nj_path=mapa_nj_path,
        dic_cbo_path=cbo_funcao_path,
        dic_cnae_path=cnae_funcao_path,
        padroes_path=padroes_path,
        destino=destino,
        lim_n=30,
        lim_p=0.60,
        versao_classificador="test-0.1.0",
    )

    # Log de auditoria válido (validar_log não levantou).
    assert res["log"] is not None
    assert res["log"].shape[0] > 0  # tem passos registrados

    # Reconferência: todos os indicadores conferem.
    assert res["reconferencia"]["confere"].all()

    # Classificação: 4 CNPJs (os 4 públicos da RAIS).
    classif = res["classificacao"]
    assert len(classif) == 4

    # CNPJ 01: 40 vínculos saude -> cbo_dominante
    c01 = classif.set_index("cnpj_estab").loc["00000000000001"]
    assert c01["metodo"] == "cbo_dominante"
    assert c01["rotulo"] == "saude"

    # CNPJ 02: 50 vínculos educacao -> cbo_dominante
    c02 = classif.set_index("cnpj_estab").loc["00000000000002"]
    assert c02["metodo"] == "cbo_dominante"
    assert c02["rotulo"] == "educacao"

    # CNPJ 03: 30+30 empate -> não dominante (empate ou cbo_multifuncional)
    c03 = classif.set_index("cnpj_estab").loc["00000000000003"]
    assert c03["metodo"] in ("empate", "cbo_multifuncional")
    assert pd.isna(c03["rotulo"])  # sem rótulo

    # CNPJ 04: 5 vínculos -> sem_massa -> indeterminado
    c04 = classif.set_index("cnpj_estab").loc["00000000000004"]
    assert c04["metodo"] == "indeterminado"
    assert pd.isna(c04["rotulo"])

    # Artefatos gravados
    assert (destino / "classificacao.parquet").exists()
    assert (destino / "composicao.parquet").exists()
    assert (destino / "concentracao.parquet").exists()
    assert (destino / "proveniencia.json").exists()

    # Proveniência tem versão e MD5
    import json
    with open(destino / "proveniencia.json") as f:
        prov = json.load(f)
    assert prov["versao_classificador"] == "test-0.1.0"
    assert "rais" in prov["md5_entradas"]
    assert prov["md5_entradas"]["rais"]["md5"] is not None


def test_pipeline_com_modelo_injetado(tmp_path, mapa_nj_path, cbo_funcao_path,
                                      cnae_funcao_path, padroes_path):
    """Pipeline com ``fn_modelo`` injetada: o resíduo vai ao modelo."""

    def fn_modelo(alvo):
        # Devolve rótulo "saude" para qualquer resíduo, confiança 0.95.
        return pd.DataFrame({
            "cnpj_estab": alvo["cnpj_estab"],
            "rotulo": ["saude"] * len(alvo),
            "confianca": [0.95] * len(alvo),
            "resposta_bruta": ["resposta_bruta"] * len(alvo),
        })

    rais = _rais_sintetica()
    rais_path = tmp_path / "rais.parquet"
    rais.to_parquet(rais_path, engine="pyarrow", index=False)

    res = rodar_pipeline(
        rais_path=rais_path,
        mapa_nj_path=mapa_nj_path,
        dic_cbo_path=cbo_funcao_path,
        dic_cnae_path=cnae_funcao_path,
        padroes_path=padroes_path,
        destino=tmp_path / "saida",
        fn_modelo=fn_modelo,
        lim_n=30, lim_p=0.60, conf_min=0.70,
    )
    classif = res["classificacao"]
    # CNPJ 04 (5 vinculos -> sem_massa -> residuo) deve ir ao modelo
    c04 = classif.set_index("cnpj_estab").loc["00000000000004"]
    assert c04["metodo"] == "modelo"
    assert c04["rotulo"] == "saude"
    assert c04["confianca"] == 0.95

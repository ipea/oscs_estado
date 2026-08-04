"""Testes da Fase 5 — entregas, ambiente e particionado.

Cobre:
* MD5 de arquivo e DataFrame (determinístico);
* gravar parquet e CSV round-trip;
* proveniência com MD5 + versões de pacotes;
* entregar cria os 3 parquets + JSON de proveniência;
* conferir_ambiente detecta pacote ausente e divergência de versão;
* leitura particionada detecta CNPJ em mais de uma partição.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from src.classificacao.ambiente import conferir_ambiente, versoes_instaladas, PACOTES_CHAVE
from src.classificacao.entregas import (
    entregar,
    gerar_proveniencia,
    gravar_csv,
    gravar_parquet,
    md5_arquivo,
    md5_dataframe,
)
from src.classificacao.erros import AmbienteError, ParticaoError
from src.classificacao.particionado import ler_particionado, ler_particao, listar_particoes


# ---------- MD5 e gravacao ----------

def test_md5_arquivo_deterministico(tmp_path):
    p = tmp_path / "x.txt"
    p.write_text("hello world")
    h1 = md5_arquivo(p)
    h2 = md5_arquivo(p)
    assert h1 == h2
    assert len(h1) == 32  # hex MD5

def test_md5_arquivo_muda_conteudo(tmp_path):
    p1 = tmp_path / "a.txt"; p1.write_text("a")
    p2 = tmp_path / "b.txt"; p2.write_text("b")
    assert md5_arquivo(p1) != md5_arquivo(p2)

def test_md5_dataframe_deterministico():
    df = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
    assert md5_dataframe(df) == md5_dataframe(df.copy())

def test_gravar_parquet_roundtrip(tmp_path):
    df = pd.DataFrame({"cnpj_estab": ["00000000000001"], "rotulo": ["saude"]})
    p = gravar_parquet(df, tmp_path / "out.parquet")
    assert p.exists()
    lido = pd.read_parquet(p)
    pd.testing.assert_frame_equal(lido, df)

def test_gravar_csv_roundtrip(tmp_path):
    df = pd.DataFrame({"a": [1, 2]})
    p = gravar_csv(df, tmp_path / "out.csv")
    assert p.exists()
    lido = pd.read_csv(p)
    pd.testing.assert_frame_equal(lido, df)


# ---------- Proveniencia ----------

def test_gerar_proveniencia_estrutura(tmp_path):
    f = tmp_path / "insumo.csv"; f.write_text("a,b\n1,2\n")
    prov = gerar_proveniencia(
        entradas={"meu_insumo": f},
        pacotes=["pandas"],
        versao_classificador="0.1.0",
        destino=tmp_path / "prov.json",
    )
    assert prov["versao_classificador"] == "0.1.0"
    assert "meu_insumo" in prov["md5_entradas"]
    assert prov["md5_entradas"]["meu_insumo"]["md5"] is not None
    assert "pandas" in prov["pacotes"]
    # JSON gravado
    with open(tmp_path / "prov.json") as fp:
        d = json.load(fp)
    assert d["versao_classificador"] == "0.1.0"

def test_gerar_proveniencia_arquivo_ausente(tmp_path):
    prov = gerar_proveniencia(
        entradas={"ausente": tmp_path / "nao_existe.csv"},
        pacotes=[],
    )
    assert prov["md5_entradas"]["ausente"]["md5"] is None
    assert "erro" in prov["md5_entradas"]["ausente"]


# ---------- Entregar ----------

def test_entregar_cria_artefatos(tmp_path):
    classif = pd.DataFrame({"cnpj_estab": ["00000000000001"], "metodo": ["cbo_dominante"], "rotulo": ["saude"]})
    comp = pd.DataFrame({"cnpj_estab": ["00000000000001"], "funcao_mog": ["saude"], "p": [1.0]})
    conc = pd.DataFrame({"cnpj_estab": ["00000000000001"], "hhi": [1.0], "entropia": [0.0]})

    res = entregar(
        classificacao=classif,
        composicao=comp,
        concentracao=conc,
        diretorio=tmp_path / "saida",
        versao_classificador="1.0.0",
    )
    assert (tmp_path / "saida" / "classificacao.parquet").exists()
    assert (tmp_path / "saida" / "composicao.parquet").exists()
    assert (tmp_path / "saida" / "concentracao.parquet").exists()
    assert (tmp_path / "saida" / "proveniencia.json").exists()
    assert res["proveniencia"]["versao_classificador"] == "1.0.0"


# ---------- Ambiente ----------

def test_versoes_instaladas():
    v = versoes_instaladas(["pandas", "pacote_inexistente_xyz"])
    assert v.loc[v["pacote"] == "pandas", "versao_instalada"].iloc[0] is not pd.NA
    assert pd.isna(v.loc[v["pacote"] == "pacote_inexistente_xyz", "versao_instalada"].iloc[0])

def test_conferir_ambiente_permissivo_passa():
    # sem estrito: pacote ausente é reportado mas não derruba
    r = conferir_ambiente(["pandas", "pacote_inexistente_xyz"], estrito=False)
    assert not r["conforme"]

def test_conferir_ambiente_estrito_derruba():
    with pytest.raises(AmbienteError, match="divergem"):
        conferir_ambiente(["pacote_inexistente_xyz"], estrito=True)

def test_conferir_ambiente_estrito_versao_errada():
    # pandas está instalado, mas a versão esperada é impossível
    with pytest.raises(AmbienteError, match="divergem"):
        conferir_ambiente(["pandas"], versoes_esperadas={"pandas": "0.0.0"}, estrito=True)

def test_conferir_ambiente_estrito_tudo_conforme():
    r = conferir_ambiente(["pandas"], versoes_esperadas={"pandas": None}, estrito=False)
    # pandas instalado, sem versão esperada -> conforme
    assert r["conforme"]


# ---------- Particionado ----------

def _criar_particao(tmp_path, esfera, df):
    """Cria um diretório hive esfera=valor com um parquet."""
    d = tmp_path / f"esfera={esfera}"
    d.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pandas(df), d / "data.parquet")

def test_ler_particionado_basico(tmp_path):
    """Lê 2 partições (federal, municipal) sem sobreposição de CNPJ."""
    df_fed = pd.DataFrame({"cnpj_estab": ["00000000000001", "00000000000002"], "cbo": ["223505", "225105"]})
    df_mun = pd.DataFrame({"cnpj_estab": ["00000000000003", "00000000000004"], "cbo": ["223505", "231205"]})
    _criar_particao(tmp_path, "federal", df_fed)
    _criar_particao(tmp_path, "municipal", df_mun)

    res = ler_particionado(tmp_path, "esfera")
    assert len(res["dados"]) == 4
    assert set(res["particoes"]) == {"federal", "municipal"}
    assert res["cnpjs_em_mais_de_uma"].empty

def test_ler_particionado_cnpj_em_duas_particoes_levanta(tmp_path):
    """CNPJ em 2 partições -> ParticaoError (soma partiria)."""
    df_fed = pd.DataFrame({"cnpj_estab": ["00000000000001"], "cbo": ["223505"]})
    df_mun = pd.DataFrame({"cnpj_estab": ["00000000000001"], "cbo": ["225105"]})  # mesmo CNPJ
    _criar_particao(tmp_path, "federal", df_fed)
    _criar_particao(tmp_path, "municipal", df_mun)

    with pytest.raises(ParticaoError, match="mais de uma particao"):
        ler_particionado(tmp_path, "esfera")

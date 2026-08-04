"""Testes do Bloco C — universo de CNPJs públicos.

Cobre:
* leitura dos dicionários CSV portados (mapa_nj, atlas);
* reconstrução do universo a partir da RAIS;
* união Atlas ∪ reconstrução com marcação de origem;
* ambiguidade de NJ no mesmo CNPJ (resolvida por massa, reportada);
* município inválido reportado (não silenciado);
* NJ legada fora do mapa reportada em ``nj_sem_mapa``;
* UF derivada do código IBGE.
"""

from __future__ import annotations

import pandas as pd
import pytest

from src.classificacao.erros import MapaNJError
from src.classificacao.universo import (
    ESFERAS,
    uf_do_municipio,
    comparar_universos,
    ler_mapa_nj,
    reconstruir_universo,
)
from tests.classificacao.fixtures import (
    atlas_minimo,
    mapa_nj_minimo,
    rais_com_ambiguidade_nj,
    rais_minima,
)


# ---------- ler_mapa_nj ----------

def test_ler_mapa_nj_csv_portado(mapa_nj_path):
    m = ler_mapa_nj(mapa_nj_path)
    assert set(["natureza_juridica", "esfera"]).issubset(m.columns)
    assert len(m) == 32
    assert set(m["esfera"].unique()).issubset(set(ESFERAS))


def test_ler_mapa_nj_rejeita_esfera_fora_dominio(tmp_path):
    p = tmp_path / "mapa.csv"
    p.write_text("natureza_juridica,esfera\n1015,Federal\n")
    with pytest.raises(MapaNJError, match="fora do dominio"):
        ler_mapa_nj(p)


# ---------- uf_do_municipio ----------

def test_uf_do_municipio_de_7_digitos():
    s = pd.Series(["5300108", "1100015", "3500000"])
    ufs = uf_do_municipio(s)
    assert ufs.tolist() == ["DF", "RO", "SP"]


def test_uf_do_municipio_codigo_invalido_vira_na():
    s = pd.Series(["9900000", "5300108"])
    ufs = uf_do_municipio(s)
    assert pd.isna(ufs.iloc[0])
    assert ufs.iloc[1] == "DF"


# ---------- reconstruir_universo ----------

def test_reconstruir_universo_basico():
    rais = rais_minima().rename(columns={"id_estab": "cnpj_estab", "cbo2002": "cbo", "codemun": "municipio"})
    pub = rais[rais["natureza_juridica"].isin(["1015", "1023", "1031", "1120"])]
    res = reconstruir_universo(pub, mapa_nj_minimo())
    u = res["universo"]
    assert set(u.columns) >= {"cnpj_estab", "natureza_juridica", "esfera", "uf"}
    # 4 públicos, todos com UF derivada
    assert len(u) == 4
    assert u["uf"].notna().all()
    # Esferas atribuídas corretamente
    esferas = dict(zip(u["cnpj_estab"], u["esfera"]))
    assert esferas["00000000000001"] == "municipal"  # NJ 1120
    assert esferas["00000000000003"] == "federal"  # NJ 1015


def test_reconstruir_universo_ambiguidade_resolvida_por_massa():
    rais = rais_com_ambiguidade_nj()
    res = reconstruir_universo(rais, mapa_nj_minimo())
    u = res["universo"]
    # O CNPJ 00000000000001 tem duas NJs; a de maior massa vence.
    assert len(u[u["cnpj_estab"] == "00000000000001"]) == 1
    # ambiguos reporta o CNPJ
    assert "00000000000001" in res["ambiguos"]["cnpj_estab"].tolist()


def test_reconstruir_universo_nj_sem_mapa_eh_reportada():
    # NJ 9999 não está no mapa -> reportada em nj_sem_mapa.
    rais = pd.DataFrame(
        {
            "cnpj_estab": ["00000000000001", "00000000000002"],
            "cbo": ["223505", "225105"],
            "natureza_juridica": ["1120", "9999"],  # 9999 fora do mapa
            "municipio": ["5300108", "5300108"],
        }
    )
    res = reconstruir_universo(rais, mapa_nj_minimo())
    # Apenas o CNPJ com NJ no mapa entra no universo
    assert len(res["universo"]) == 1
    # nj_sem_mapa reporta a NJ 9999
    assert "9999" in res["nj_sem_mapa"]["natureza_juridica"].tolist()


def test_reconstruir_universo_municipio_invalido_reportado():
    # Código IBGE inexistente -> UF em NA -> reportado
    rais = pd.DataFrame(
        {
            "cnpj_estab": ["00000000000001", "00000000000002"],
            "cbo": ["223505", "225105"],
            "natureza_juridica": ["1120", "1015"],
            "municipio": ["5300108", "9900000"],  # segundo invalido
        }
    )
    res = reconstruir_universo(rais, mapa_nj_minimo())
    assert not res["municipios_invalidos"].empty
    assert "9900000" in res["municipios_invalidos"]["municipio"].tolist()
    # O CNPJ continua no universo (não descartado), mas com UF em NA
    u = res["universo"]
    assert u[u["cnpj_estab"] == "00000000000002"]["uf"].isna().iloc[0]


# ---------- comparar_universos ----------

def test_comparar_universos_marca_origem():
    rais = rais_minima().rename(columns={"id_estab": "cnpj_estab", "cbo2002": "cbo", "codemun": "municipio"})
    pub = rais[rais["natureza_juridica"].isin(["1015", "1023", "1031", "1120"])]
    rec = reconstruir_universo(pub, mapa_nj_minimo())["universo"]
    atlas = atlas_minimo()
    res = comparar_universos(atlas, rec)
    u = res["universo"]
    # Sobreposição: 00000000000001 e 00000000000003 estão em ambos
    ambos = u[u["origem"] == "ambos"]
    assert set(ambos["cnpj_estab"]) >= {"00000000000001", "00000000000003"}
    # 99999999999999 só Atlas -> sem esfera derivada -> nao_classificada
    so_atlas = u[u["cnpj_estab"] == "99999999999999"]
    assert so_atlas["origem"].iloc[0] == "so_atlas"
    assert so_atlas["esfera"].iloc[0] == "nao_classificada"
    # resumo reporta as três categorias
    assert set(res["resumo"]["origem"]) >= {"ambos", "so_atlas", "so_reconstrucao"}


def test_comparar_universos_sem_sobreposicao():
    atlas = pd.DataFrame({"cnpj_estab": ["00000000000001"]})
    rec = pd.DataFrame({"cnpj_estab": ["00000000000002"], "esfera": ["federal"]})
    res = comparar_universos(atlas, rec)
    u = res["universo"]
    assert len(u) == 2
    assert set(u["origem"]) == {"so_atlas", "so_reconstrucao"}


def test_comparar_universos_chave_unica():
    atlas = pd.DataFrame({"cnpj_estab": ["00000000000001", "00000000000001"]})
    rec = pd.DataFrame({"cnpj_estab": ["00000000000002"], "esfera": ["federal"]})
    # atlas com dup deve qquer drop_duplicates primeiro
    res = comparar_universos(atlas, rec)
    from src.classificacao.esquema import exigir_chave_unica
    exigir_chave_unica(res["universo"], "cnpj_estab", "u")  # não levanta

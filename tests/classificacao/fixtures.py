"""Fixtures sintéticas para os testes do classificador.

Dados de estrutura conhecida, espelhando ``fixtures.R`` da branch R. São
pequenos de propósito: o que se verifica é a **lógica** do pipeline (invariantes,
guardas, desempates), não escala.
"""

from __future__ import annotations

import pandas as pd


def rais_minima() -> pd.DataFrame:
    """RAIS sintética com 4 estabelecimentos públicos e 1 privado.

    Estrutura:

    * 2 estabelecimentos municipais (saúde e educação, por CBO marcador)
    * 1 estabelecimento federal (saúde)
    * 1 estabelecimento estadual (educação)
    * 1 estabelecimento privado ( filtrado pelo adapter)
    """
    return pd.DataFrame(
        {
            "id_estab": [
                "00000000000001",  # municipal saúde
                "00000000000002",  # municipal educação
                "00000000000003",  # federal saúde
                "00000000000004",  # estadual educação
                "00000000000005",  # privado (filtrado)
            ],
            "cbo2002": [
                "223505",  # enfermeiro (família 2235 = saude)
                "231205",  # professor fundamental (2312 = educacao)
                "225105",  # médico clínico (2251 = saude)
                "231205",  # professor fundamental
                "411010",  # escriturário (transversal)
            ],
            "codemun": ["5300108", "5300108", "5300108", "5300108", "5300108"],
            "natureza_juridica": ["1120", "1031", "1015", "1023", "2054"],
            "tipo_empregador": ["publico", "publico", "publico", "publico", "outro_privado"],
        }
    )


def rais_com_ambiguidade_nj() -> pd.DataFrame:
    """RAIS com um CNPJ que tem duas NJs no mesmo ano (inconsistência)."""
    return pd.DataFrame(
        {
            "cnpj_estab": [
                "00000000000001",
                "00000000000001",  # mesmo CNPJ, NJ diferente
                "00000000000002",
            ],
            "cbo": ["223505", "231205", "225105"],
            "natureza_juridica": ["1120", "1031", "1015"],
            "municipio": ["5300108", "5300108", "5300108"],
        }
    )


def rais_multiesfera() -> pd.DataFrame:
    """RAIS com uma raiz CNPJ em duas esferas (caso ambíguo, reportado)."""
    return pd.DataFrame(
        {
            "cnpj_estab": [
                "00000001000001",  # raiz 00000001, esfera municipal
                "00000001000002",  # raiz 00000001, esfera federal (ambíguo)
                "00000002000001",
            ],
            "cnpj_raiz": ["00000001", "00000001", "00000002"],
            "esfera": ["municipal", "federal", "estadual"],
            "cbo": ["223505", "225105", "231205"],
        }
    )


def mapa_nj_minimo() -> pd.DataFrame:
    """Mapa NJ → esfera com as 4 NJs usadas em rais_minima."""
    return pd.DataFrame(
        {
            "natureza_juridica": ["1015", "1023", "1031", "1120"],
            "esfera": ["federal", "estadual", "municipal", "municipal"],
        }
    )


def atlas_minimo() -> pd.DataFrame:
    """Atlas com 3 CNPJs (sobreposição parcial com a RAIS)."""
    return pd.DataFrame({"cnpj_estab": ["00000000000001", "00000000000003", "99999999999999"]})


def dicionario_cbo_minimo() -> pd.DataFrame:
    """Dicionário CBO cobrindo as famílias usadas em rais_minima."""
    return pd.DataFrame(
        {
            "cbo_familia": ["2251", "2235", "2312", "4110"],
            "descricao": ["medicos clinicos", "enfermeiros", "professores fundamental", "escriturarios"],
            "funcao_mog": ["saude", "saude", "educacao", pd.NA],
            "tipo": ["marcadora", "marcadora", "marcadora", "transversal"],
            "revisor": ["teste", "teste", "teste", "teste"],
            "data": ["2026-01-01", "2026-01-01", "2026-01-01", "2026-01-01"],
        }
    )


def dicionario_cbo_com_indefinida() -> pd.DataFrame:
    """Dicionário com uma família indefinida adicional."""
    d = dicionario_cbo_minimo().copy()
    nova = pd.DataFrame(
        {
            "cbo_familia": ["5211"],
            "descricao": ["vigilantes"],
            "funcao_mog": [pd.NA],
            "tipo": ["indefinida"],
            "revisor": ["teste"],
            "data": ["2026-01-01"],
        }
    )
    return pd.concat([d, nova], ignore_index=True)


def rfb_minimo() -> pd.DataFrame:
    """Cadastro RFB com razao_social e cnae_principal."""
    return pd.DataFrame(
        {
            "cnpj_estab": [
                "00000000000001",
                "00000000000002",
                "00000000000003",
            ],
            "razao_social": [
                "SECRETARIA MUNICIPAL DE SAUDE",
                "SECRETARIA MUNICIPAL DE EDUCACAO",
                "HOSPITAL DAS FORCAS ARMADAS",
            ],
            "nome_fantasia": ["", "", "HFA"],
            "cnae_principal": ["8610101", "8513900", "8610101"],
            "cnae_secundarios": ["", "", ""],
            "natureza_juridica": ["1031", "1031", "1015"],
            "situacao_cadastral": ["02", "02", "02"],
        }
    )


# ---------- Fixtures para o Bloco F (composicao) ----------

def rais_composicao_rica() -> pd.DataFrame:
    """RAIS com 4 estabelecimentos cubrindo os caminhos do Bloco F:

    * ``00000000000001``: 100% saúde (40 vínculos) → dominante sem empate.
    * ``00000000000002``: 100% educação (50) → dominante sem empate.
    * ``00000000000003``: 50% saúde + 50% educação (30+30) → empate.
    * ``00000000000004``: 90% saúde + 10% educação (90+10) → dominante com 0.9.
    """
    rows = []
    for _ in range(40):
        rows.append({"cnpj_estab": "00000000000001", "cbo_familia": "2251"})
    for _ in range(50):
        rows.append({"cnpj_estab": "00000000000002", "cbo_familia": "2312"})
    for _ in range(30):
        rows.append({"cnpj_estab": "00000000000003", "cbo_familia": "2251"})
    for _ in range(30):
        rows.append({"cnpj_estab": "00000000000003", "cbo_familia": "2312"})
    for _ in range(90):
        rows.append({"cnpj_estab": "00000000000004", "cbo_familia": "2251"})
    for _ in range(10):
        rows.append({"cnpj_estab": "00000000000004", "cbo_familia": "2312"})
    return pd.DataFrame(rows)


def rais_semmassa() -> pd.DataFrame:
    """RAIS com um estabelecimento de pouca massa (10 vínculos < lim_n=30)."""
    rows = []
    for _ in range(7):
        rows.append({"cnpj_estab": "00000000000001", "cbo_familia": "2251"})
    for _ in range(3):
        rows.append({"cnpj_estab": "00000000000001", "cbo_familia": "2312"})
    return pd.DataFrame(rows)


def universo_composicao_rica() -> pd.DataFrame:
    """Universo com esferas para rais_composicao_rica."""
    return pd.DataFrame(
        {
            "cnpj_estab": [
                "00000000000001",
                "00000000000002",
                "00000000000003",
                "00000000000004",
            ],
            "esfera": ["municipal", "municipal", "municipal", "estadual"],
        }
    )

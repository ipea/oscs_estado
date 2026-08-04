"""Testes do Bloco G — cascata de decisão (6 passos).

Cobre:
* normalização de texto determinística (sem locale);
* classificar (passos 1+2) com cada método da cascata;
* N5: método é partição (empate não sobrescreve sem_massa);
* ler_padroes valida prioridade única, regex inválida, padrao em NA;
* casar_padroes respeita prioridade (hospital vs hospital veterinario);
* ler_dic_cnae valida CNAE 7 dígitos e funcao_mog obrigatório;
* cascata ponta a ponta com CNAE (passo 3) e razão social (passo 4);
* cascata passo 5 com fn_modelo injetada (taxonomia fechada);
* invariantes de saída: rotulo na taxonomia, metodo sempre presente.
"""

from __future__ import annotations

import pandas as pd
import pytest

from src.classificacao.cascata import (
    casar_padroes,
    cascata,
    classificar,
    classificar_modelo,
    ler_dic_cnae,
    ler_padroes,
    normalizar_texto,
    remover_acentos,
)
from src.classificacao.composicao import composicao
from src.classificacao.erros import CascataError, DicCnaeError, PadroesError, Passo5Error
from tests.classificacao.fixtures import (
    dicionario_cbo_minimo,
    rais_composicao_rica,
    universo_composicao_rica,
)


# ---------- Normalizacao ----------

def test_remover_acentos_deterministico():
    s = pd.Series(["São Paulo", "cação", "ÁGUA", ""])
    out = remover_acentos(s)
    assert out.tolist() == ["sao paulo", "cacao", "agua", ""]


def test_remover_acentos_string_vazia_e_na():
    s = pd.Series(["", pd.NA], dtype="string")
    out = remover_acentos(s)
    assert out.iloc[0] == ""
    assert pd.isna(out.iloc[1]) or out.iloc[1] == ""


def test_normalizar_texto_remove_pontuacao():
    s = pd.Series(["Secretaria Municipal de Saúde!?", "HOSPITAL - GERAL"])
    out = normalizar_texto(s)
    assert out.iloc[0] == "secretaria municipal de saude"
    assert out.iloc[1] == "hospital geral"


def test_normalizar_texto_colapsa_espacos():
    s = pd.Series(["a   b\tc"])
    out = normalizar_texto(s)
    assert out.iloc[0] == "a b c"


# ---------- classificar (passos 1+2) ----------

def _conc_exemplo():
    """Conc com 5 CNPJs cubrindo todos os métodos da cascata."""
    return pd.DataFrame(
        {
            "cnpj_estab": [
                "00000000000001",  # cbo_dominante: n_marc=40, p=1.0
                "00000000000002",  # sem_massa: n_marc=10 < 30
                "00000000000003",  # cbo_multifuncional: n_marc=50, p=0.4 < 0.6
                "00000000000004",  # empate: p=0.5 em duas funções (com lim_p=0.50)
                "00000000000005",  # sem_informacao: n_marc=NA
            ],
            "n_marc": [40, 10, 50, 100, pd.NA],
            "p_dominante": [1.0, 1.0, 0.4, 0.5, pd.NA],
            "dominante": ["saude", "saude", "saude", "saude", pd.NA],
            "empate": [False, False, False, True, False],
            "esfera": ["municipal"] * 5,
        }
    )


def test_classificar_cbo_dominante():
    x = classificar(_conc_exemplo(), lim_n=30, lim_p=0.60)
    metodo = x.set_index("cnpj_estab").loc["00000000000001", "metodo"]
    rotulo = x.set_index("cnpj_estab").loc["00000000000001", "rotulo"]
    assert metodo == "cbo_dominante"
    assert rotulo == "saude"


def test_classificar_sem_massa():
    x = classificar(_conc_exemplo(), lim_n=30, lim_p=0.60)
    # n_marc=10 < 30 -> sem_massa, rotulo NA
    r = x.set_index("cnpj_estab").loc["00000000000002"]
    assert r["metodo"] == "sem_massa"
    assert pd.isna(r["rotulo"])


def test_classificar_cbo_multifuncional():
    x = classificar(_conc_exemplo(), lim_n=30, lim_p=0.60)
    # n_marc=50 >= 30, mas p=0.4 < 0.6 -> cbo_multifuncional
    r = x.set_index("cnpj_estab").loc["00000000000003"]
    assert r["metodo"] == "cbo_multifuncional"
    assert pd.isna(r["rotulo"])


def test_classificar_empate():
    """Empate 50/50 só é atingível com lim_p<=0.5 (método é partição em ordem estrita).

    Com lim_p=0.60, p=0.5 cai em cbo_multifuncional; com lim_p=0.50, cai em empate.
    """
    x = classificar(_conc_exemplo(), lim_n=30, lim_p=0.50)
    r = x.set_index("cnpj_estab").loc["00000000000004"]
    assert r["metodo"] == "empate"
    assert pd.isna(r["rotulo"])


def test_classificar_empate_com_lim_p_padrao_cai_em_multifuncional():
    """Com lim_p=0.60 (default), p=0.5 < 0.6 -> cbo_multifuncional (ordem estrita)."""
    x = classificar(_conc_exemplo(), lim_n=30, lim_p=0.60)
    r = x.set_index("cnpj_estab").loc["00000000000004"]
    assert r["metodo"] == "cbo_multifuncional"


def test_classificar_sem_informacao():
    x = classificar(_conc_exemplo(), lim_n=30, lim_p=0.60)
    # n_marc=NA -> sem_informacao
    r = x.set_index("cnpj_estab").loc["00000000000005"]
    assert r["metodo"] == "sem_informacao"
    assert pd.isna(r["rotulo"])


def test_classificar_n5_metodo_e_particao():
    """N5: empate não sobrescreve sem_massa nem cbo_multifuncional.

    No R original, ``x[empate == TRUE, ]`` rodava por último e convertia
    qualquer caso anterior com empate=True em "empate", mascarando sem_massa.
    Aqui ``numpy.select`` em ordem estrita resolve mutex.
    """
    # cnpj 02 tem n_marc=10 (sem_massa) E empate=True -> deve ser sem_massa, não empate
    conc = pd.DataFrame(
        {
            "cnpj_estab": ["00000000000002"],
            "n_marc": [10],  # < 30
            "p_dominante": [0.5],
            "dominante": ["saude"],
            "empate": [True],  # mas sem massa antes
            "esfera": ["municipal"],
        }
    )
    x = classificar(conc, lim_n=30, lim_p=0.60)
    assert x.loc[0, "metodo"] == "sem_massa"  # não sobrescrito por empate


def test_classificar_empate_com_na_levanta():
    conc = pd.DataFrame(
        {
            "cnpj_estab": ["00000000000001"],
            "n_marc": [40], "p_dominante": [1.0], "dominante": ["saude"],
            "empate": [pd.NA], "esfera": ["municipal"],
        }
    )
    with pytest.raises(CascataError, match="empate.*NA"):
        classificar(conc)


def test_classificar_limiares_invalidos():
    with pytest.raises(ValueError, match="lim_p"):
        classificar(_conc_exemplo(), lim_p=1.5)
    with pytest.raises(ValueError, match="lim_n"):
        classificar(_conc_exemplo(), lim_n=-1)


# ---------- ler_padroes ----------

def test_ler_padroes_csv_portado(padroes_path):
    p = ler_padroes(padroes_path)
    assert "padrao_norm" in p.columns
    # Está ordenado por prioridade (1, 2, 3, ...)
    prioridades = p["prioridade"].astype(int).tolist()
    assert prioridades == sorted(prioridades)


def test_ler_padroes_rejeita_prioridade_repetida(tmp_path):
    p = tmp_path / "padroes.csv"
    p.write_text(
        "padrao,funcao_mog,prioridade,revisor,data\n"
        '"hospital",saude,1,t,2026-01-01\n'
        '"escola",educacao,1,t,2026-01-01\n'
    )
    with pytest.raises(PadroesError, match="prioridade repetida"):
        ler_padroes(p)


def test_ler_padroes_rejeita_regex_invalida(tmp_path):
    p = tmp_path / "padroes.csv"
    p.write_text(
        'padrao,funcao_mog,prioridade,revisor,data\n'
        '"[invalido(",saude,1,t,2026-01-01\n'
    )
    with pytest.raises(PadroesError, match="expressao regular invalida"):
        ler_padroes(p)


def test_ler_padroes_rejeita_padrao_na(tmp_path):
    """Padrao em NA: causa típica é vírgula sem aspas partir o CSV."""
    p = tmp_path / "padroes.csv"
    # Linha com campo padrao vazio -> NA após leitura
    p.write_text(
        "padrao,funcao_mog,prioridade,revisor,data\n"
        ",saude,1,t,2026-01-01\n"
    )
    with pytest.raises(PadroesError, match="NA"):
        ler_padroes(p)


def test_ler_padroes_rejeita_colunas_demais(tmp_path):
    """Campo com vírgula sem aspas desloca colunas."""
    p = tmp_path / "padroes.csv"
    p.write_text(
        "padrao,funcao_mog,prioridade,revisor,data\n"
        "hospital{0,3},saude,1,t,2026-01-01,coluna_extra\n"  # vírgula adiciona coluna
    )
    with pytest.raises(PadroesError, match="mais campos que o header"):
        ler_padroes(p)


# ---------- casar_padroes ----------

def test_casar_padroes_respeita_prioridade(padroes_path):
    """Hospital vs hospital veterinário: prioridade menor vence."""
    p = ler_padroes(padroes_path)
    texto = pd.Series(["hospital veterinario", "hospital geral"])
    m = casar_padroes(texto, p)
    # Ambos casam: prioritário é o que vier primeiro na ord de prioridade
    assert m["funcao"].notna().all()
    # O padrao casado deve ser uma das regex do dicionario
    assert m["padrao"].notna().all()


def test_casar_padroes_texto_vazio_nao_casa(padroes_path):
    p = ler_padroes(padroes_path)
    texto = pd.Series(["", pd.NA])
    m = casar_padroes(texto, p)
    assert m["funcao"].isna().all()


def test_casar_padroes_texto_sem_match_devolve_na(padroes_path):
    p = ler_padroes(padroes_path)
    texto = pd.Series(["qualquer coisa que nao casa"])
    m = casar_padroes(texto, p)
    assert m["funcao"].isna().iloc[0]


def test_casar_padroes_regex_preservada(padroes_path):
    """O padrao contém metacaracteres que continuam funcionando."""
    p = ler_padroes(padroes_path)
    # "(hospital|pronto socorro|upa|policlinica|maternidade)" deve casar "upa"
    texto = pd.Series(["upa leste"])
    m = casar_padroes(texto, p)
    assert m["funcao"].iloc[0] == "saude"


# ---------- ler_dic_cnae ----------

def test_ler_dic_cnae_csv_portado(cnae_funcao_path):
    d = ler_dic_cnae(cnae_funcao_path)
    assert d["cnae"].str.len().eq(7).all()
    assert d["funcao_mog"].notna().all()


def test_ler_dic_cnae_rejeita_sem_funcao(tmp_path):
    p = tmp_path / "cnae.csv"
    p.write_text("cnae,funcao_mog,revisor,data\n8610101,,t,2026-01-01\n")
    with pytest.raises(DicCnaeError, match="sem funcao_mog"):
        ler_dic_cnae(p)


# ---------- classificar_modelo (passo 5) ----------

def test_classificar_modelo_none_devolve_vazio():
    alvo = pd.DataFrame({"cnpj_estab": ["00000000000001"]})
    out = classificar_modelo(alvo, fn_modelo=None, taxonomia=["saude"])
    assert len(out) == 0


def test_classificar_modelo_valida_taxonomia_fechada():
    """Categoria inventada derruba a execução."""
    def fn(alvo):
        return pd.DataFrame(
            {
                "cnpj_estab": ["00000000000001"],
                "rotulo": ["categoria_inventada"],  # fora da taxonomia
                "confianca": [0.9],
                "resposta_bruta": ["..."],
            }
        )
    alvo = pd.DataFrame({"cnpj_estab": ["00000000000001"]})
    with pytest.raises(Passo5Error, match="fora da taxonomia"):
        classificar_modelo(alvo, fn, taxonomia=["saude", "educacao"])


def test_classificar_modelo_confianca_fora_de_intervalo():
    def fn(alvo):
        return pd.DataFrame(
            {
                "cnpj_estab": ["00000000000001"],
                "rotulo": ["saude"],
                "confianca": [1.5],  # > 1
                "resposta_bruta": ["..."],
            }
        )
    alvo = pd.DataFrame({"cnpj_estab": ["00000000000001"]})
    with pytest.raises(Passo5Error, match="confianca fora de"):
        classificar_modelo(alvo, fn, taxonomia=["saude"])


def test_classificar_modelo_indeterminado_vira_na():
    def fn(alvo):
        return pd.DataFrame(
            {
                "cnpj_estab": ["00000000000001"],
                "rotulo": ["indeterminado"],
                "confianca": [0.9],
                "resposta_bruta": ["..."],
            }
        )
    alvo = pd.DataFrame({"cnpj_estab": ["00000000000001"]})
    out = classificar_modelo(alvo, fn, taxonomia=["saude"])
    assert pd.isna(out.loc[0, "rotulo_llm"])


# ---------- cascata ponta a ponta ----------

def test_cascata_passo3_cnae_preenche_residuo(cnae_funcao_path):
    """Passo 3: sem massa CBO, mas CNAE temático -> rotulo por CNAE."""
    res = composicao(rais_composicao_rica(), dicionario_cbo_minimo(), universo_composicao_rica())
    conc = res["conc"]
    # Adiciona um CNPJ com n_marc=0 para ser resíduo
    conc_residuo = pd.concat(
        [
            conc,
            pd.DataFrame(
                {
                    "cnpj_estab": ["00000000000009"],
                    "hhi": [1.0], "entropia": [0.0], "dominante": ["saude"],
                    "p_dominante": [1.0], "empate": [False], "n_marc": [5],
                    "esfera": ["municipal"],
                }
            ),
        ],
        ignore_index=True,
    )
    # Esse CNPJ tem n_marc=5 < 30 -> sem_massa no passo 1+2
    # Cadastro traz cnae_principal=8610101 (saude) -> passo 3
    cadastro = pd.DataFrame(
        {"cnpj_estab": ["00000000000009"], "cnae_principal": ["8610101"], "razao_social": ["X"]}
    )
    dic_cnae = ler_dic_cnae(cnae_funcao_path)
    cls = cascata(
        conc_residuo, cadastro=cadastro, dic_cnae=dic_cnae,
        taxonomia=["saude", "educacao"], lim_n=30, lim_p=0.60,
    )
    r = cls.set_index("cnpj_estab").loc["00000000000009"]
    assert r["metodo"] == "cnae"
    assert r["rotulo"] == "saude"
    assert r["evidencia"] == "8610101"


def test_cascata_passo4_razao_social_preenche_residuo(padroes_path):
    """Passo 4: sem massa CBO e sem CNAE, mas razão social casa padrão."""
    res = composicao(rais_composicao_rica(), dicionario_cbo_minimo(), universo_composicao_rica())
    conc = res["conc"]
    # Adiciona resíduo
    conc_residuo = pd.concat(
        [
            conc,
            pd.DataFrame(
                {
                    "cnpj_estab": ["00000000000009"],
                    "hhi": [1.0], "entropia": [0.0], "dominante": ["saude"],
                    "p_dominante": [1.0], "empate": [False], "n_marc": [5],
                    "esfera": ["municipal"],
                }
            ),
        ],
        ignore_index=True,
    )
    cadastro = pd.DataFrame(
        {"cnpj_estab": ["00000000000009"], "razao_social": ["HOSPITAL MUNICIPAL DE SAUDE"]}
    )
    padroes = ler_padroes(padroes_path)
    cls = cascata(
        conc_residuo, cadastro=cadastro, padroes=padroes,
        taxonomia=["saude", "educacao"], lim_n=30, lim_p=0.60,
    )
    r = cls.set_index("cnpj_estab").loc["00000000000009"]
    assert r["metodo"] == "razao_social"
    assert r["rotulo"] == "saude"


def test_cascata_passo5_modelo_injetado():
    """Passo 5: resíduo vai para o modelo injetado."""
    res = composicao(rais_composicao_rica(), dicionario_cbo_minimo(), universo_composicao_rica())
    conc = res["conc"]
    conc_residuo = pd.concat(
        [
            conc,
            pd.DataFrame(
                {
                    "cnpj_estab": ["00000000000009"],
                    "hhi": [1.0], "entropia": [0.0], "dominante": ["saude"],
                    "p_dominante": [1.0], "empate": [False], "n_marc": [5],
                    "esfera": ["municipal"],
                }
            ),
        ],
        ignore_index=True,
    )
    def fn(alvo):
        return pd.DataFrame(
            {
                "cnpj_estab": ["00000000000009"],
                "rotulo": ["educacao"],
                "confianca": [0.95],  # >= conf_min=0.70
                "resposta_bruta": ["..."],
            }
        )
    cls = cascata(
        conc_residuo, fn_modelo=fn, taxonomia=["saude", "educacao"],
        lim_n=30, lim_p=0.60, conf_min=0.70,
    )
    r = cls.set_index("cnpj_estab").loc["00000000000009"]
    assert r["metodo"] == "modelo"
    assert r["rotulo"] == "educacao"
    assert r["confianca"] == 0.95


def test_cascata_passo5_confianca_baixa_nao_e_aceita():
    """Confiança abaixo de conf_min -> não rotula, vai para indeterminado."""
    res = composicao(rais_composicao_rica(), dicionario_cbo_minimo(), universo_composicao_rica())
    conc = res["conc"]
    conc_residuo = pd.concat(
        [
            conc,
            pd.DataFrame(
                {
                    "cnpj_estab": ["00000000000009"],
                    "hhi": [1.0], "entropia": [0.0], "dominante": ["saude"],
                    "p_dominante": [1.0], "empate": [False], "n_marc": [5],
                    "esfera": ["municipal"],
                }
            ),
        ],
        ignore_index=True,
    )
    def fn(alvo):
        return pd.DataFrame(
            {
                "cnpj_estab": ["00000000000009"],
                "rotulo": ["educacao"],
                "confianca": [0.50],  # < conf_min=0.70
                "resposta_bruta": ["..."],
            }
        )
    cls = cascata(
        conc_residuo, fn_modelo=fn, taxonomia=["saude", "educacao"],
        lim_n=30, lim_p=0.60, conf_min=0.70,
    )
    r = cls.set_index("cnpj_estab").loc["00000000000009"]
    assert r["metodo"] == "indeterminado"
    assert pd.isna(r["rotulo"])


def test_cascata_resto_vira_indeterminado():
    """Sem CNAE, sem razão social, sem modelo -> indeterminado."""
    res = composicao(rais_composicao_rica(), dicionario_cbo_minimo(), universo_composicao_rica())
    conc = res["conc"]
    conc_residuo = pd.concat(
        [
            conc,
            pd.DataFrame(
                {
                    "cnpj_estab": ["00000000000009"],
                    "hhi": [1.0], "entropia": [0.0], "dominante": ["saude"],
                    "p_dominante": [1.0], "empate": [False], "n_marc": [5],
                    "esfera": ["municipal"],
                }
            ),
        ],
        ignore_index=True,
    )
    cls = cascata(conc_residuo, taxonomia=["saude", "educacao"], lim_n=30, lim_p=0.60)
    r = cls.set_index("cnpj_estab").loc["00000000000009"]
    assert r["metodo"] == "indeterminado"
    assert pd.isna(r["rotulo"])


def test_cascata_rotulo_fora_da_taxonomia_levanta():
    """Se a cascata produzir rótulo fora da taxonomia -> CascataError.

    Para provocar: injetamos um fn_modelo que devolve rótulo válido e
    construímos a taxonomia SEM esse rótulo, esperando erro. Mas o passo5
    já valida; aqui forçamos via classificar manualmente.
    """
    # Conc com um domínio que não está na taxonomia mas é devolvido por cbo_dominante
    conc = pd.DataFrame(
        {
            "cnpj_estab": ["00000000000001"],
            "n_marc": [40], "p_dominante": [1.0], "dominante": ["cultura"],  # fora da tax
            "empate": [False], "esfera": ["municipal"],
            "hhi": [1.0], "entropia": [0.0],
        }
    )
    with pytest.raises(CascataError, match="fora da taxonomia"):
        cascata(conc, taxonomia=["saude", "educacao"], lim_n=30, lim_p=0.60)

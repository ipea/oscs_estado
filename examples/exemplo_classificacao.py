#!/usr/bin/env python
"""Exemplo ponta a ponta do classificador temático de órgãos públicos.

Executa o pipeline completo com dados sintéticos, mostreando cada bloco.

Rode com::

    uv run python examples/exemplo_classificacao.py

Não depende de banco de dados nem de API: tudo é DataFrame em memória.
Os dicionários reais são lidos de ``src/classificacao/dicionarios/``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

# Garante que src/ está no path (quando rodado direto, não como módulo).
PROJETO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJETO))

from src.classificacao import (
    composicao,
    cascata,
    ler_dicionario,
    ler_mapa_nj,
    ler_dic_cnae,
    ler_padroes,
    reconferir_composicao,
    reconstruir_universo,
    relatorio,
    validar_log,
    novo_log,
)


def rais_sintetica() -> pd.DataFrame:
    """RAIS com 4 estabelecimentos públicos cobrindo cenários distintos."""
    rows = []
    for _ in range(40):
        rows.append({"cnpj_estab": "00000000000001", "cbo": "223505",
                     "natureza_juridica": "1031", "municipio": "5300108"})
    for _ in range(50):
        rows.append({"cnpj_estab": "00000000000002", "cbo": "231205",
                     "natureza_juridica": "1031", "municipio": "5300108"})
    for _ in range(30):
        rows.append({"cnpj_estab": "00000000000003", "cbo": "225105",
                     "natureza_juridica": "1031", "municipio": "5300108"})
    for _ in range(30):
        rows.append({"cnpj_estab": "00000000000003", "cbo": "231205",
                     "natureza_juridica": "1031", "municipio": "5300108"})
    for _ in range(10):
        rows.append({"cnpj_estab": "00000000000004", "cbo": "225105",
                     "natureza_juridica": "1015", "municipio": "5300108"})
    return pd.DataFrame(rows)


def main():
    dic_dir = PROJETO / "src" / "classificacao" / "dicionarios"
    log = novo_log()

    # --- Bloco E (leitura de dicionarios) ---
    print("=" * 60)
    print("Bloco E: leitura de dicionarios")
    mapa_nj = ler_mapa_nj(dic_dir / "mapa_nj.csv")
    dic_cbo = ler_dicionario(dic_dir / "cbo_funcao.csv")
    dic_cnae = ler_dic_cnae(dic_dir / "cnae_funcao.csv")
    padroes = ler_padroes(dic_dir / "padroes_razao_social.csv")
    print(f"  mapa_nj: {len(mapa_nj)} NJs")
    print(f"  dic_cbo: {len(dic_cbo)} familias")
    print(f"  dic_cnae: {len(dic_cnae)} classes")
    print(f"  padroes: {len(padroes)} padroes")

    # --- Bloco B (RAIS) ---
    print()
    print("=" * 60)
    print("Bloco B: leitura da RAIS")
    rais = rais_sintetica()
    rais["cbo_familia"] = rais["cbo"].str.slice(0, 4)
    print(f"  {len(rais)} vincululos, {rais['cnpj_estab'].nunique()} estabelecimentos")

    # --- Bloco C (universo) ---
    print()
    print("=" * 60)
    print("Bloco C: reconstrucao do universo")
    res_universo = reconstruir_universo(rais, mapa_nj, log=log)
    universo = res_universo["universo"]
    print(f"  {len(universo)} CNPJs no universo")
    if not res_universo["nj_sem_mapa"].empty:
        print(f"  [atencao] {len(res_universo['nj_sem_mapa'])} NJ(s) sem mapa")

    # --- Bloco F (composicao) ---
    print()
    print("=" * 60)
    print("Bloco F: composicao tematica")
    res_comp = composicao(rais, dic_cbo, universo, log=log)
    conc = res_comp["conc"]
    print(f"  k = {res_comp['k']} funcoes marcadoras")
    print(conc[["cnpj_estab", "dominante", "p_dominante", "hhi", "entropia", "empate", "n_marc"]].to_string(index=False))

    # --- Bloco H (reconferencia) ---
    print()
    print("=" * 60)
    print("Bloco H: reconferencia por caminho independente")
    marc = rais.merge(dic_cbo[["cbo_familia", "tipo", "funcao_mog"]], on="cbo_familia", how="left")
    marc = marc[marc["tipo"] == "marcadora"].copy()
    rec = reconferir_composicao(marc, conc, res_comp["k"])
    print(rec.to_string(index=False))

    # --- Bloco G (cascata) ---
    print()
    print("=" * 60)
    print("Bloco G: cascata de decisao")
    taxonomia = sorted(
        dic_cbo[(dic_cbo["tipo"] == "marcadora") & dic_cbo["funcao_mog"].notna()]["funcao_mog"].unique()
    )
    print(f"  taxonomia: {taxonomia}")
    classif = cascata(
        conc,
        dic_cnae=dic_cnae,
        padroes=padroes,
        taxonomia=taxonomia,
        lim_n=30, lim_p=0.60,
        log=log,
    )
    print(classif[["cnpj_estab", "metodo", "rotulo", "evidencia"]].to_string(index=False))

    # --- Auditoria ---
    print()
    print("=" * 60)
    print("Auditoria: log de passos")
    rel = relatorio(log)
    print(rel[["passo", "unidade", "antes", "depois", "sinal_declarado", "conforme"]].to_string(index=False))
    validar_log(log)
    print()
    print("Todos os passos conformes. Pipeline OK.")


if __name__ == "__main__":
    main()

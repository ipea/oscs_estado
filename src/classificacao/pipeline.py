"""Orquestração do pipeline completo do classificador.

Encadeia os Blocos A–H em uma única função :func:`rodar_pipeline`, com log de
auditoria centra, validação em cada passo, e entrega final em parquet +
proveniência. ``fn_modelo`` (passo 5 da cascata) é injetada: ``None`` pula o
passo, e a suíte roda sem chamar API.

Uso típico::

    from src.classificacao import rodar_pipeline

    res = rodar_pipeline(
        rais_path="outputs/rais_publica.parquet",
        mapa_nj_path="src/classificacao/dicionarios/mapa_nj.csv",
        dic_cbo_path="src/classificacao/dicionarios/cbo_funcao.csv",
        dic_cnae_path="src/classificacao/dicionarios/cnae_funcao.csv",
        padroes_path="src/classificacao/dicionarios/padroes_razao_social.csv",
        destino="outputs/classificador/",
    )
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional, Union

import pandas as pd

from src.classificacao.auditoria import AuditLog, novo_log, relatorio, validar_log
from src.classificacao.cascata import cascata, ler_dic_cnae, ler_padroes
from src.classificacao.composicao import composicao
from src.classificacao.dicionario import cobertura_dicionario, ler_dicionario
from src.classificacao.rais import ler_rais
from src.classificacao.entregas import entregar
from src.classificacao.erros import ClassificadorError
from src.classificacao.receita import enriquecer_universo, ler_receita
from src.classificacao.reconferencia import reconferir_composicao
from src.classificacao.universo import comparar_universos, ler_mapa_nj, reconstruir_universo

Caminho = Union[str, Path]


def rodar_pipeline(
    rais_path: Caminho,
    mapa_nj_path: Caminho,
    dic_cbo_path: Caminho,
    dic_cnae_path: Caminho,
    padroes_path: Caminho,
    destino: Caminho,
    atlas_path: Optional[Caminho] = None,
    receita_path: Optional[Caminho] = None,
    fn_modelo: Optional[Callable] = None,
    lim_n: int = 30,
    lim_p: float = 0.60,
    conf_min: float = 0.70,
    limiar_cobertura: float = 0.90,
    versao_classificador: str = "unknown",
    log: Optional[AuditLog] = None,
) -> dict:
    """Executa o pipeline completo do classificador (Blocos A–H + entregas).

    Args:
        rais_path: parquet com a saída de ``extrair_vinculos``.
        mapa_nj_path: CSV do mapa de natureza jurídica.
        dic_cbo_path: CSV do dicionário CBO.
        dic_cnae_path: CSV do dicionário CNAE.
        padroes_path: CSV dos padrões de razão social.
        destino: diretório onde gravar os artefatos finais.
        atlas_path: CSV da lista Atlas (opcional).
        receita_path: CSV do cadastro RFB (opcional, para passos 3/4).
        fn_modelo: função injetada para o passo 5. ``None`` pula.
        lim_n, lim_p: limiares do passo 1+2.
        conf_min: confiança mínima do passo 5.
        limiar_cobertura: limiar de cobertura do dicionário (Bloco E).
        versao_classificador: versão para o relatório de proveniência.
        log: log de auditoria (cria novo se None).

    Returns:
        Dicionário com ``classificacao``, ``composicao``, ``concentracao``,
        ``log``, ``reconferencia``, ``entregas``.

    Raises:
        ClassificadorError: (ou subclasses) em qualquer falha do pipeline.
    """
    if log is None:
        log = novo_log()

    # Bloco E (leitura dos dicionarios — feita antes para validar insumos).
    mapa_nj = ler_mapa_nj(mapa_nj_path)
    dic_cbo = ler_dicionario(dic_cbo_path)
    dic_cnae = ler_dic_cnae(dic_cnae_path)
    padroes = ler_padroes(padroes_path)

    # Taxonomia: funções marcadoras distintas do dicionário.
    taxonomia = sorted(
        dic_cbo[(dic_cbo["tipo"] == "marcadora") & dic_cbo["funcao_mog"].notna()]["funcao_mog"].unique()
    )

    # Bloco B: leitura da RAIS publica. Se rais_path é um parquet, ler_rais
    # faz pushdown. Se DataFrame, ignora nj_publicas.
    rais = ler_rais(rais_path, nj_publicas=mapa_nj["natureza_juridica"].tolist(), log=log)

    # Bloco E (cobertura): mede antes de seguir (familha grande faltante derruba).
    cobertura_dicionario(rais, dic_cbo, limiar=limiar_cobertura, log=log)

    # Bloco C: reconstrói o universo pela NJ da RAIS.
    res_universo = reconstruir_universo(rais, mapa_nj, log=log)
    universo = res_universo["universo"]

    # Bloco C (opcional): união com Atlas.
    if atlas_path is not None:
        from src.classificacao.universo import ler_universo_atlas
        atlas = ler_universo_atlas(atlas_path)
        res_comparacao = comparar_universos(atlas, universo, log=log)
        universo = res_comparacao["universo"]

    # Bloco D (opcional): enriquece com RFB.
    cadastro = None
    if receita_path is not None:
        rfb = ler_receita(receita_path)
        res_enriquecer = enriquecer_universo(universo, rfb, log=log)
        universo_enriq = res_enriquecer["universo"]
        cadastro = universo_enriq[["cnpj_estab"] + [c for c in universo_enriq.columns if c in {"razao_social", "cnae_principal"}]]

    # Bloco F: composição temática.
    # rais precisa de cbo_familia: deriva de cbo se necessário.
    rais_comp = rais.copy()
    if "cbo_familia" not in rais_comp.columns and "cbo" in rais_comp.columns:
        rais_comp["cbo_familia"] = rais_comp["cbo"].str.slice(0, 4)
    res_comp = composicao(rais_comp, dic_cbo, universo, log=log)
    comp = res_comp["comp"]
    conc = res_comp["conc"]
    k = res_comp["k"]

    # Bloco H (reconferência): recomputação por caminho independente.
    marc = rais_comp.merge(
        dic_cbo[["cbo_familia", "tipo", "funcao_mog"]], on="cbo_familia", how="left"
    )
    marc = marc[marc["tipo"] == "marcadora"].copy()
    reconferencia = reconferir_composicao(marc, conc, k)

    # Bloco G: cascata de decisão (6 passos).
    classificacao = cascata(
        conc,
        cadastro=cadastro,
        dic_cnae=dic_cnae,
        padroes=padroes,
        fn_modelo=fn_modelo,
        taxonomia=taxonomia,
        lim_n=lim_n,
        lim_p=lim_p,
        conf_min=conf_min,
        log=log,
    )

    # Validação final do log.
    validar_log(log)

    # Entregas.
    entradas = {
        "rais": rais_path,
        "mapa_nj": mapa_nj_path,
        "dic_cbo": dic_cbo_path,
        "dic_cnae": dic_cnae_path,
        "padroes": padroes_path,
    }
    if atlas_path is not None:
        entradas["atlas"] = atlas_path
    if receita_path is not None:
        entradas["receita"] = receita_path

    res_entregar = entregar(
        classificacao=classificacao,
        composicao=comp,
        concentracao=conc,
        diretorio=destino,
        entradas=entradas,
        versao_classificador=versao_classificador,
    )

    return {
        "classificacao": classificacao,
        "composicao": comp,
        "concentracao": conc,
        "log": relatorio(log),
        "reconferencia": reconferencia,
        "entregas": res_entregar,
    }

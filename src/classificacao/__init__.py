"""Classificador temático de órgãos públicos.

Pipeline auditado que classifica CNPJs públicos por função de governo (saúde,
educação, assistência social, segurança pública) a partir da RAIS. Porte do
código R da branch ``classifier-gov-agencies`` para Python, preservando a
metodologia e os invariantes.

API pública (preenchida por fases):

* **Bloco A** — auditoria e esquema:
  :func:`novo_log`, :func:`registrar`, :func:`relatorio`, :func:`validar_log`,
  :func:`exigir_colunas`, :func:`exigir_nao_vazio`, :func:`exigir_chave_texto`,
  :func:`exigir_chave_unica`

Os Blocos B–H, Testes 1/3, orquestração e entregas são adicionados nas fases
seguintes.
"""

from src.classificacao.ambiente import PACOTES_CHAVE, conferir_ambiente, versoes_instaladas
from src.classificacao.auditoria import (
    AuditLog,
    limpar_log,
    novo_log,
    registrar,
    relatorio,
    validar_log,
)
from src.classificacao.avaliacao import (
    avaliar,
    avaliar_estabilidade,
    avaliar_federal,
    construir_gabarito_federal,
    estabilidade_limiar,
)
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
from src.classificacao.composicao import TOL, composicao, verificar_invariantes_composicao
from src.classificacao.dicionario import cobertura_dicionario, ler_dicionario
from src.classificacao.entregas import (
    entregar,
    gerar_proveniencia,
    gravar_csv,
    gravar_parquet,
    md5_arquivo,
    md5_dataframe,
)
from src.classificacao.erros import (
    AmbienteError,
    AuditoriaError,
    BlocoError,
    CascataError,
    ChaveUnicaError,
    ClassificadorError,
    DicionarioError,
    DicCnaeError,
    EsquemaError,
    InvarianteError,
    MapaNJError,
    PadroesError,
    ParticaoError,
    Passo5Error,
    ReconferenciaError,
    RobustezError,
    Teste1Error,
    Teste3Error,
    TipoChaveError,
    VazioError,
)
from src.classificacao.esquema import (
    exigir_chave_texto,
    exigir_chave_unica,
    exigir_colunas,
    exigir_nao_vazio,
)
from src.classificacao.particionado import ler_particao, ler_particionado, listar_particoes
from src.classificacao.pipeline import rodar_pipeline
from src.classificacao.rais import (
    adapter_extracao,
    anexar_esfera,
    diagnostico_granularidade,
    ler_rais,
)
from src.classificacao.receita import enriquecer_universo, ler_receita
from src.classificacao.reconferencia import reconferir_avaliacao, reconferir_composicao
from src.classificacao.universo import (
    ESFERAS,
    UF_IBGE,
    comparar_universos,
    ler_mapa_nj,
    ler_universo_atlas,
    reconstruir_universo,
    uf_do_municipio,
)

__all__ = [
    # Bloco A - auditoria
    "AuditLog",
    "novo_log",
    "registrar",
    "relatorio",
    "validar_log",
    "limpar_log",
    # Bloco A - esquema
    "exigir_colunas",
    "exigir_nao_vazio",
    "exigir_chave_texto",
    "exigir_chave_unica",
    # Bloco B - rais
    "adapter_extracao",
    "ler_rais",
    "anexar_esfera",
    "diagnostico_granularidade",
    # Bloco C - universo
    "ESFERAS",
    "UF_IBGE",
    "uf_do_municipio",
    "ler_mapa_nj",
    "ler_universo_atlas",
    "reconstruir_universo",
    "comparar_universos",
    # Bloco D - receita
    "ler_receita",
    "enriquecer_universo",
    # Bloco E - dicionario
    "ler_dicionario",
    "cobertura_dicionario",
    # Bloco F - composicao
    "TOL",
    "composicao",
    "verificar_invariantes_composicao",
    # Bloco G - cascata
    "classificar",
    "cascata",
    "remover_acentos",
    "normalizar_texto",
    "ler_dic_cnae",
    "ler_padroes",
    "casar_padroes",
    "classificar_modelo",
    # Bloco H - reconferencia
    "reconferir_composicao",
    "reconferir_avaliacao",
    # Testes 1 e 3
    "construir_gabarito_federal",
    "avaliar",
    "avaliar_federal",
    "estabilidade_limiar",
    "avaliar_estabilidade",
    # Orquestracao e entregas
    "rodar_pipeline",
    "gravar_parquet",
    "gravar_csv",
    "md5_arquivo",
    "md5_dataframe",
    "gerar_proveniencia",
    "entregar",
    # Ambiente
    "versoes_instaladas",
    "conferir_ambiente",
    "PACOTES_CHAVE",
    # Particionado
    "listar_particoes",
    "ler_particao",
    "ler_particionado",
    # Exceções
    "ClassificadorError",
    "EsquemaError",
    "TipoChaveError",
    "ChaveUnicaError",
    "VazioError",
    "AuditoriaError",
    "InvarianteError",
    "MapaNJError",
    "DicionarioError",
    "BlocoError",
    "CascataError",
    "Passo5Error",
    "Teste1Error",
    "Teste3Error",
    "ReconferenciaError",
    "ParticaoError",
    "RobustezError",
    "AmbienteError",
    "PadroesError",
    "DicCnaeError",
]

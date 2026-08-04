"""Entregas finais: parquet, CSV e relatorio de proveniencia.

Grava os artefatos do classificador em disco, acompanhados de um relatorio de
proveniencia que registra:

* MD5 dos arquivos de entrada (RAIS, dicionarios, RFB, universo);
* versões dos pacotes instalados (via ``importlib.metadata``);
* versão do classificador (lida de ``pyproject.toml``);
* timestamp UTC.

Equivalente ao bloco de ``proveniencia.R`` do R, mas sem dependência de
``sessionInfo()`` (que muda entre plataformas).
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Union

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from src.classificacao.ambiente import versoes_instaladas
from src.classificacao.erros import BlocoError

Caminho = Union[str, Path]


def md5_arquivo(caminho: Caminho, chunk: int = 65536) -> str:
    """Calcula MD5 de um arquivo (streaming, sem carregar tudo na memoria)."""
    h = hashlib.md5()
    with open(caminho, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def md5_dataframe(df: pd.DataFrame) -> str:
    """Calcula MD5 do conteúdo de um DataFrame (via parquet em memoria).

    Determinístico: parquet é binário estável para o mesmo conteúdo.
    """
    import io
    buf = io.BytesIO()
    df.to_parquet(buf, engine="pyarrow", index=False)
    return hashlib.md5(buf.getvalue()).hexdigest()


def gravar_parquet(
    df: pd.DataFrame,
    caminho: Caminho,
    compression: str = "zstd",
) -> Path:
    """Grava DataFrame em parquet com compressão zstd (default).

    Args:
        df: DataFrame a gravar.
        caminho: destino (cria diretórios pai se necessário).
        compression: algoritmo de compressão (default ``"zstd"``).

    Returns:
        O caminho gravado (Path).
    """
    p = Path(caminho)
    p.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(p, engine="pyarrow", compression=compression, index=False)
    return p


def gravar_csv(df: pd.DataFrame, caminho: Caminho) -> Path:
    """Grava DataFrame em CSV (UTF-8, sem BOM)."""
    p = Path(caminho)
    p.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(p, index=False, encoding="utf-8")
    return p


def gerar_proveniencia(
    entradas: dict[str, Caminho],
    pacotes: Optional[list[str]] = None,
    versao_classificador: str = "unknown",
    destino: Optional[Caminho] = None,
) -> dict:
    """Gera relatório de proveniência.

    Args:
        entradas: dicionário ``{nome_logico: caminho_arquivo}`` dos insumos.
        pacotes: pacotes cujas versões registrar. Default: pandas, numpy etc.
        versao_classificador: versão do classificador (lida de pyproject.toml).
        destino: se fornecido, grava JSON neste caminho.

    Returns:
        Dicionário com ``timestamp``, ``md5_entradas``, ``pacotes``,
        ``versao_classificador``.
    """
    if pacotes is None:
        from src.classificacao.ambiente import PACOTES_CHAVE
        pacotes = PACOTES_CHAVE

    ts = datetime.now(timezone.utc).isoformat()

    md5_entradas = {}
    for nome, caminho in entradas.items():
        p = Path(caminho)
        if p.exists():
            md5_entradas[nome] = {"caminho": str(p), "md5": md5_arquivo(p)}
        else:
            md5_entradas[nome] = {"caminho": str(p), "md5": None, "erro": "arquivo nao encontrado"}

    versoes = versoes_instaladas(pacotes)
    versoes_dict = {
        r["pacote"]: r["versao_instalada"] if pd.notna(r["versao_instalada"]) else None
        for _, r in versoes.iterrows()
    }

    prov = {
        "timestamp_utc": ts,
        "versao_classificador": versao_classificador,
        "md5_entradas": md5_entradas,
        "pacotes": versoes_dict,
    }

    if destino is not None:
        p = Path(destino)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(prov, f, indent=2, ensure_ascii=False)

    return prov


def entregar(
    classificacao: pd.DataFrame,
    composicao: pd.DataFrame,
    concentracao: pd.DataFrame,
    diretorio: Caminho,
    entradas: Optional[dict[str, Caminho]] = None,
    pacotes: Optional[list[str]] = None,
    versao_classificador: str = "unknown",
) -> dict:
    """Grava todos os artefatos finais do classificador.

    Cria no ``diretorio``:

    * ``classificacao.parquet`` — saída da cascata (rótulo + método por CNPJ).
    * ``composicao.parquet`` — vetor de composição por CNPJ×função.
    * ``concentracao.parquet`` — indicadores de concentração por CNPJ.
    * ``proveniencia.json`` — MD5 dos insumos + versões dos pacotes.

    Returns:
        Dicionário com os caminhos gravados e a proveniência.
    """
    d = Path(diretorio)
    d.mkdir(parents=True, exist_ok=True)

    paths = {
        "classificacao": gravar_parquet(classificacao, d / "classificacao.parquet"),
        "composicao": gravar_parquet(composicao, d / "composicao.parquet"),
        "concentracao": gravar_parquet(concentracao, d / "concentracao.parquet"),
    }
    prov = gerar_proveniencia(
        entradas=entradas or {},
        pacotes=pacotes,
        versao_classificador=versao_classificador,
        destino=d / "proveniencia.json",
    )
    return {"arquivos": paths, "proveniencia": prov}

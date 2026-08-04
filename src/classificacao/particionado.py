"""Leitura particionada da RAIS (pyarrow.dataset).

Para volumes que excedem a memória, a RAIS é lida por partição (esfera ou UF),
com pushdown de filtro e projeção no ``pyarrow.dataset``. A checagem de que
nenhum CNPJ aparece em mais de uma partição é guardada explícita — sem ela, a
soma de vínculos partiria e ninguém perceberia.

Equivalente ao bloco de leitura particionada do R, que usava
``arrow::open_dataset()``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Union

import pandas as pd
import pyarrow.dataset as ds

from src.classificacao.auditoria import AuditLog, novo_log, registrar
from src.classificacao.esquema import exigir_chave_texto, exigir_colunas
from src.classificacao.erros import ParticaoError

Caminho = Union[str, Path]


def listar_particoes(caminho: Caminho, coluna: str) -> list[str]:
    """Lista os valores de partição (hive) disponíveis.

    Args:
        caminho: diretório raiz do dataset particionado.
        coluna: nome da coluna de partição (ex.: ``"esfera"``).

    Returns:
        Lista de valores de partição (ex.: ``["federal", "estadual", "municipal"]``).
    """
    dataset = ds.dataset(caminho, format="parquet", partitioning="hive")
    frags = dataset.get_fragments()
    valores = set()
    for frag in frags:
        # O partition_expression traz o filtro da partição.
        expr = frag.partition_expression
        # Tenta extrair o valor da coluna de partição.
        try:
            import pyarrow.compute as pc
            field = pc.field(coluna)
            if expr is not None:
                # expr pode ser is_in ou equal; tentamos cast simples.
                s = str(expr)
                # Heurística: pega o valor entre aspas em "coluna = 'valor'".
                import re
                m = re.search(rf"{coluna}\s*[=!]=\s*['\"]([^'\"]+)['\"]", s)
                if m:
                    valores.add(m.group(1))
        except Exception:
            pass
    if not valores:
        # Fallback: assume que o dataset tem a coluna e lista unique.
        try:
            tbl = dataset.to_table(columns=[coluna])
            valores = set(tbl[coluna].to_pylist())
        except Exception:
            pass
    return sorted(valores)


def ler_particao(
    caminho: Caminho,
    coluna_particao: str,
    valor_particao: str,
    colunas: Optional[list[str]] = None,
) -> pd.DataFrame:
    """Lê uma partição da RAIS via pyarrow.dataset com pushdown.

    Args:
        caminho: diretório raiz do dataset particionado.
        coluna_particao: nome da coluna de partição (ex.: ``"esfera"``).
        valor_particao: valor da partição (ex.: ``"municipal"``).
        colunas: colunas a projetar. Default: todas.

    Returns:
        DataFrame com os dados da partição.
    """
    dataset = ds.dataset(caminho, format="parquet", partitioning="hive")
    import pyarrow.compute as pc
    filtro = pc.equal(pc.field(coluna_particao), valor_particao)
    tbl = dataset.to_table(filter=filtro, columns=colunas)
    return tbl.to_pandas()


def ler_particionado(
    caminho: Caminho,
    coluna_particao: str,
    colunas: Optional[list[str]] = None,
    log: Optional[AuditLog] = None,
) -> dict:
    """Lê todas as partições e verifica que nenhum CNPJ aparece em mais de uma.

    Args:
        caminho: diretório raiz do dataset particionado.
        coluna_particao: nome da coluna de partição.
        colunas: colunas a projetar.
        log: log de auditoria.

    Returns:
        Dicionário com:

        * ``dados``: DataFrame com todas as partições concatenadas.
        * ``particoes``: lista de valores lidos.
        * ``cnpjs_por_particao``: DataFrame com ``particao``, ``n_cnpj``.
        * ``cnpjs_em_mais_de_uma``: CNPJs que aparecem em >1 partição.

    Raises:
        ParticaoError: se há CNPJ em mais de uma partição (a soma partiria).
    """
    if log is None:
        log = novo_log()
    particoes = listar_particoes(caminho, coluna_particao)
    if not particoes:
        raise ParticaoError(f"nenhuma particao encontrada em {caminho}/{coluna_particao}")

    frames = []
    contagem = []
    for val in particoes:
        d = ler_particao(caminho, coluna_particao, val, colunas=colunas)
        d[coluna_particao] = val
        frames.append(d)
        contagem.append({"particao": val, "n_cnpj": d["cnpj_estab"].nunique() if "cnpj_estab" in d.columns else 0})
        registrar(log, f"particao: leitura {coluna_particao}={val}", "vinculos", len(d), len(d), "igual")

    dados = pd.concat(frames, ignore_index=True)
    cnpjs_por_particao = pd.DataFrame(contagem)

    # Checagem: nenhum CNPJ em mais de uma partição.
    if "cnpj_estab" in dados.columns:
        dup = (
            dados.groupby("cnpj_estab")[coluna_particao].nunique()
            .reset_index(name="n_particoes")
        )
        multi = dup[dup["n_particoes"] > 1]
        if not multi.empty:
            exemplos = multi.head(5)["cnpj_estab"].tolist()
            raise ParticaoError(
                f"{len(multi)} CNPJ(s) em mais de uma particao; a soma partiria. "
                f"Exemplos: {exemplos}"
            )

    registrar(
        log, "particionado: soma de particoes", "cnpj",
        int(cnpjs_por_particao["n_cnpj"].sum()), dados["cnpj_estab"].nunique() if "cnpj_estab" in dados.columns else 0,
        "igual",
    )
    return {
        "dados": dados,
        "particoes": particoes,
        "cnpjs_por_particao": cnpjs_por_particao,
        "cnpjs_em_mais_de_uma": multi.reset_index(drop=True) if "cnpj_estab" in dados.columns else pd.DataFrame(),
    }

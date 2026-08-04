"""Verificacao de ambiente (lock de pacotes).

Confere que os pacotes instalados batem com as versoes declaradas em
``pyproject.toml`` (via ``importlib.metadata``). Em modo estrito, divergencia
derruba; em modo permissivo, avisa e segue.

Equivalente ao ``renv::status()`` do R: garante reprodutibilidade.
"""

from __future__ import annotations

import importlib
import importlib.metadata
from pathlib import Path
from typing import Optional

import pandas as pd

from src.classificacao.erros import AmbienteError


def versoes_instaladas(pacotes: list[str]) -> pd.DataFrame:
    """Devolve as versões instaladas dos pacotes declarados.

    Args:
        pacotes: nomes de distribuição PyPI (ex.: ``["pandas", "pyarrow"]``).

    Returns:
        DataFrame com ``pacote``, ``versao_instalada`` (ou NA se ausente).
    """
    rows = []
    for p in pacotes:
        try:
            v = importlib.metadata.version(p)
        except importlib.metadata.PackageNotFoundError:
            v = pd.NA
        rows.append({"pacote": p, "versao_instalada": v})
    return pd.DataFrame(rows)


def conferir_ambiente(
    pacotes: list[str],
    versoes_esperadas: Optional[dict[str, str]] = None,
    estrito: bool = False,
) -> dict:
    """Confere que os pacotes instalados batem com o esperado.

    Args:
        pacotes: nomes dos pacotes a verificar.
        versoes_esperadas: dicionário ``{pacote: versao_exata}``. Se None,
            só verifica presença.
        estrito: se True, divergencia de versão derruba (AmbienteError).

    Returns:
        Dicionário com ``status`` (DataFrame), ``conforme`` (bool).

    Raises:
        AmbienteError: se ``estrito=True`` e algum pacote ausente ou com
            versão divergente.
    """
    status = versoes_instaladas(pacotes)
    if versoes_esperadas is not None:
        status["versao_esperada"] = status["pacote"].map(versoes_esperadas)
        status["conforme"] = status.apply(
            lambda r: r["versao_instalada"] == r["versao_esperada"]
            if pd.notna(r["versao_esperada"]) and pd.notna(r["versao_instalada"])
            else pd.isna(r["versao_esperada"]) and pd.notna(r["versao_instalada"]),
            axis=1,
        )
    else:
        status["versao_esperada"] = pd.NA
        status["conforme"] = status["versao_instalada"].notna()

    if estrito:
        maus = status[~status["conforme"]]
        if not maus.empty:
            linhas = [
                f"  - {r['pacote']}: instalado={r['versao_instalada']}, "
                f"esperado={r['versao_esperada']}"
                for _, r in maus.iterrows()
            ]
            raise AmbienteError(
                f"{len(maus)} pacote(s) divergem do lock:\n" + "\n".join(linhas)
            )
    return {"status": status, "conforme": bool(status["conforme"].all())}


PACOTES_CHAVE = [
    "pandas",
    "pyarrow",
    "numpy",
    "psycopg2",
    "networkx",
    "sqlalchemy",
    "python-dotenv",
]
"""Pacotes criticos do classificador. Usado por :func:`conferir_ambiente`."""

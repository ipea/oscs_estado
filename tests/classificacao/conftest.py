"""Configuração compartilhada dos testes do classificador.

Identifica a raiz do projeto para que os testes encontrem os dicionários em
``src/classificacao/dicionarios/``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

PROJETO_RAIZ = Path(__file__).resolve().parents[2]
DICIONARIOS_DIR = PROJETO_RAIZ / "src" / "classificacao" / "dicionarios"


@pytest.fixture
def dicionarios_dir() -> Path:
    """Diretório com os 4 dicionários CSV versionados."""
    return DICIONARIOS_DIR


@pytest.fixture
def mapa_nj_path(dicionarios_dir: Path) -> Path:
    return dicionarios_dir / "mapa_nj.csv"


@pytest.fixture
def cbo_funcao_path(dicionarios_dir: Path) -> Path:
    return dicionarios_dir / "cbo_funcao.csv"


@pytest.fixture
def cnae_funcao_path(dicionarios_dir: Path) -> Path:
    return dicionarios_dir / "cnae_funcao.csv"


@pytest.fixture
def padroes_path(dicionarios_dir: Path) -> Path:
    return dicionarios_dir / "padroes_razao_social.csv"

"""Validação de esquema das tabelas de entrada.

Bloco A do pipeline: funções que **falham alto e explicam onde está o problema**,
em vez de degradar em silêncio. Cada validador levanta uma exceção específica
com prefixo estruturado (``[ESQUEMA]``, ``[TIPO]``, ``[CHAVE]``, ``[VAZIO]``).

Princípios portados do código R auditado:

* Um filtro que devolve zero linhas faz ``all()``, ``stopifnot()`` e coberturas
  passarem **por vacuidade** — é o modo de falha mais caro do pipeline. Daí
  :func:`exigir_nao_vazio` existir como guarda explícita.
* Chaves com zero à esquerda lidas como número perdem o zero: ``0101`` vira
  ``1010`` em ``substr()``. Daí :func:`exigir_chave_texto` recusar tipos não
  texto por padrão, e oferecer ``corrigir=True`` para restaurar zeros via
  ``str.zfill`` (sem estourar em 14 dígitos, ao contrário de ``as.integer`` do R).
* Chaves duplicadas em uma junção multiplicariam linhas e o órgão apareceria
  duas vezes na base classificada. Daí :func:`exigir_chave_unica`.
"""

from __future__ import annotations

from typing import Optional

import pandas as pd

from src.classificacao.auditoria import AuditLog, registrar
from src.classificacao.erros import (
    ChaveUnicaError,
    EsquemaError,
    TipoChaveError,
    VazioError,
)


def exigir_colunas(d: pd.DataFrame, colunas: object, obj: str) -> None:
    """Exige que ``colunas`` (str ou iterable) existam em ``d``.

    Args:
        d: DataFrame a validar.
        colunas: nome de coluna (str) ou lista de nomes.
        obj: nome do objeto para a mensagem de erro (ex.: ``"rais"``).

    Raises:
        EsquemaError: se faltar alguma coluna; a mensagem lista as encontradas.
    """
    if isinstance(colunas, str):
        colunas = [colunas]
    colunas = list(colunas)
    falta = [c for c in colunas if c not in d.columns]
    if falta:
        raise EsquemaError(
            f"{obj}: faltam {falta}.\n  Encontradas: {list(d.columns)}"
        )


def exigir_nao_vazio(d: pd.DataFrame, obj: str) -> None:
    """Exige que ``d`` tenha ao menos uma linha.

    Um filtro que devolve 0 linha faz ``all()``/``stopifnot()`` passarem por
    vacuidade — e o pipeline seguia até o fim produzindo tabelas vazias. Esta
    guarda torna a falha explícita.

    Raises:
        VazioError: se ``d`` tiver 0 linhas.
    """
    if d.shape[0] == 0:
        raise VazioError(
            f"{obj} tem 0 linha. Confira o filtro, o caminho e o tipo das chaves."
        )


def exigir_chave_texto(
    d: pd.DataFrame,
    col: str,
    largura: int,
    obj: str,
    corrigir: bool = False,
    log: Optional[AuditLog] = None,
) -> None:
    """Exige que ``d[col]`` seja texto de ``largura`` fixa.

    Chaves com zero à esquerda lidas como número perdem o zero: o CBO ``0101``
    vira ``1010`` em qualquer ``substr``. Esta guarda recusa tipos não-texto por
    padrão; com ``corrigir=True``, reformata via ``str(int(float(x))).zfill()``
    — sem o estouro de 14 dígitos que ``as.integer`` do R tem (> 2³¹ → ``NA``).

    Args:
        d: DataFrame a validar (mutado em place quando ``corrigir=True``).
        col: nome da coluna-chave.
        largura: largura esperada (ex.: 14 para CNPJ, 6 para CBO, 7 para CNAE/IBGE).
        obj: nome do objeto para a mensagem.
        corrigir: se True e a coluna for numérica, restaura zeros à esquerda.
        log: se fornecido, registra a correção como passo de auditoria.

    Raises:
        TipoChaveError: se a coluna não é texto (e ``corrigir=False``) ou se,
            após correção, houver valores com largura errada ou em NA.
    """
    v = d[col]
    if not pd.api.types.is_string_dtype(v):
        if not corrigir:
            raise TipoChaveError(
                f"{obj}$%s e' %s, nao string.\n"
                f"  Chave com zero a esquerda lida como numero perde o zero:\n"
                f"  a familia de CBO 0101 vira 1010 em qualquer slice. Leia com\n"
                f"  dtype=str, ou passe corrigir=True." % (col, pd.api.types.pandas_dtype(v))
            )
        # Em Python int é arbitrário, mas se veio como float pode ter perda
        # (ex.: 1e15). Converte via int(float()) com cuidado.
        def _restaura(x):
            if pd.isna(x):
                return x
            try:
                return str(int(float(x))).zfill(largura)
            except (ValueError, TypeError):
                return str(x).zfill(largura)

        v = v.map(_restaura)
        d[col] = v
        if log is not None:
            registrar(
                log,
                f"{obj}$%s: zeros restaurados" % col,
                "valores",
                len(v),
                len(v),
                "igual",
            )
    # Rele para detectar largura errada (mesmo após correção).
    v = d[col]
    mau = v.isna() | (v.str.len() != largura)
    if mau.any():
        n_mau = int(mau.sum())
        exemplos = v[mau].head(5).tolist()
        raise TipoChaveError(
            f"{obj}$%s: %d de %d valores nao tem %d caracteres. Exemplos: %s"
            % (col, n_mau, len(v), largura, exemplos)
        )


def exigir_chave_unica(d: pd.DataFrame, col: str, obj: str) -> None:
    """Exige que ``d[col]`` não tenha valores repetidos.

    Uma junção com chave duplicada multiplicaria linhas e o órgão apareceria
    duas vezes na base classificada. Esta guarda torna a falha explícita antes
    de qualquer ``merge``.

    Raises:
        ChaveUnicaError: se houver duplicatas; a mensagem lista exemplos.
    """
    dup = d[col][d[col].duplicated()]
    if not dup.empty:
        unicos = dup.unique().tolist()
        raise ChaveUnicaError(
            f"{obj}$%s tem %d valor(es) repetido(s); a juncao multiplicaria linhas. "
            f"Exemplos: %s" % (col, len(unicos), unicos[:5])
        )

"""Auditoria das junções do classificador.

Bloco A do pipeline: um log estruturado em que cada passo declara a unidade
contada (vínculos, CNPJs, famílias) e o sinal esperado da variação (``igual``,
``reduz``, ``aumenta``, ``qualquer``). Ao final, :func:`validar_log` percorre o
log e interrompe se algum passo violou o que declarou.

Princípio portado do código R auditado: ``reduz`` é **não crescente** e
``aumenta`` é **não decrescente** — um filtro que legitimamente não remove nada
não pode derrubar o pipeline. O sinal ``igual`` exige conservação exata.

Exemplo::

    log = novo_log()
    registrar(log, "filtro de marcadoras", "vinculos", 1000, 800, "reduz")
    registrar(log, "conservação após junção", "cnpj", 800, 800, "igual")
    validar_log(log)            # passa
    relatorio(log)              # DataFrame com cada passo

A lista interna é ackumulada por efeito de mutação no objeto :class:`AuditLog`,
espelhando o comportamento ``registrar(log, ...)`` do R.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

import pandas as pd

from src.classificacao.erros import AuditoriaError

SinalDeclarado = Literal["igual", "reduz", "aumenta", "qualquer"]
_SINAIS_VALIDOS = {"igual", "reduz", "aumenta", "qualquer"}


@dataclass
class AuditLog:
    """Log de auditoria: lista de registros acumulados por mutação.

    Equivalente ao ``env`` do R que armazena ``log$itens``. Cada chamada de
    :func:`registrar` anexa um registro a :attr:`itens`.
    """

    itens: list[dict] = field(default_factory=list)


def novo_log() -> AuditLog:
    """Cria um log de auditoria vazio."""
    return AuditLog()


def _sinal_observado(antes: float, depois: float) -> str:
    """Classifica a variação observada (não-decisão por tolerância float)."""
    if abs(antes - depois) < 1e-9:
        return "igual"
    return "reduz" if depois < antes else "aumenta"


def _conforme(sinal_declarado: str, antes: float, depois: float) -> bool:
    """Aplica a regra não-estrita: ``reduz`` admite igual, ``aumenta`` idem."""
    if sinal_declarado == "igual":
        return _sinal_observado(antes, depois) == "igual"
    if sinal_declarado == "reduz":
        return depois <= antes + 1e-9
    if sinal_declarado == "aumenta":
        return depois >= antes - 1e-9
    if sinal_declarado == "qualquer":
        return True
    raise ValueError(f"sinal declarado desconhecido: {sinal_declarado!r}")


def registrar(
    log: AuditLog,
    passo: str,
    unidade: str,
    antes: float | int,
    depois: float | int,
    sinal: SinalDeclarado = "qualquer",
) -> AuditLog:
    """Anexa um registro de auditoria ao log.

    Args:
        log: log de auditoria (mutado em place).
        passo: nome do passo (ex.: ``"blocoB: leitura da RAIS publica"``).
        unidade: unidade contada (ex.: ``"vinculos"``, ``"cnpj"``).
        antes: contagem antes do passo.
        depois: contagem depois do passo.
        sinal: sinal declarado da variação esperada.

    Returns:
        O próprio ``log`` (para encadeamento), espelhando ``registrar()`` do R.
    """
    if sinal not in _SINAIS_VALIDOS:
        raise ValueError(
            f"sinal={sinal!r} invalido; esperado um de {sorted(_SINAIS_VALIDOS)}"
        )
    antes_f = float(antes)
    depois_f = float(depois)
    obs = _sinal_observado(antes_f, depois_f)
    log.itens.append(
        {
            "passo": passo,
            "unidade": unidade,
            "antes": antes_f,
            "depois": depois_f,
            "delta": depois_f - antes_f,
            "prop": (depois_f - antes_f) / antes_f if antes_f > 0 else float("nan"),
            "sinal_declarado": sinal,
            "sinal_observado": obs,
            "conforme": _conforme(sinal, antes_f, depois_f),
        }
    )
    return log


def relatorio(log: AuditLog) -> pd.DataFrame:
    """Devolve o log como DataFrame, um registro (passo) por linha.

    Lista vazia devolve DataFrame vazio (sem colunas), espelhando o R.
    """
    if not log.itens:
        return pd.DataFrame()
    return pd.DataFrame(log.itens)


def validar_log(log: AuditLog) -> pd.DataFrame:
    """Percorre o log e interrompe se algum passo violou o sinal declarado.

    Returns:
        O relatório completo (DataFrame) quando tudo está conforme.
    Raises:
        AuditoriaError: se algum passo tiver ``conforme=False``.
    """
    r = relatorio(log)
    if r.empty:
        return r
    if not r["conforme"].all():
        maus = r[~r["conforme"]]
        linhas = [
            f"  - {row['passo']}: declarou {row['sinal_declarado']!r}, "
            f"observou {row['sinal_observado']!r} "
            f"({row['unidade']}: {row['antes']:.0f} -> {row['depois']:.0f})"
            for _, row in maus.iterrows()
        ]
        raise AuditoriaError(
            f"{len(maus)} passo(s) violaram o sinal declarado:\n" + "\n".join(linhas)
        )
    return r


def limpar_log(log: Optional[AuditLog]) -> Optional[AuditLog]:
    """Reseta um log existente (espelha reutilização); ``None`` devolve ``None``."""
    if log is None:
        return None
    log.itens.clear()
    return log

"""Exceções do classificador temático de órgãos públicos.

Todas as exceções do pipeline são subclasses de :class:`ValueError` para que o
chamador possa capturá-las com ``except ValueError`` se quiser, mas cada uma
carrega um prefixo estruturado (``[ESQUEMA]``, ``[AUDITORIA]`` etc.) que
identifica a camada que interrompeu a execução.

O design segue o princípio do código R auditado: **falhar alto e dizer onde
está o problema**, em vez de degradar em silêncio. Nenhuma função do pipeline
deve devolver resultado parcial sem mensagem.
"""

from __future__ import annotations


class ClassificadorError(ValueError):
    """Base de todas as exceções do classificador."""

    prefixo = "[CLASSIFICADOR]"


class EsquemaError(ClassificadorError):
    """Validação de colunas, tipos, chaves e não-vazio."""

    prefixo = "[ESQUEMA]"


class TipoChaveError(EsquemaError):
    """Chave com zero à esquerda lida como número (perde o zero)."""

    prefixo = "[TIPO]"


class ChaveUnicaError(EsquemaError):
    """Chave com valores repetidos; a junção multiplicaria linhas."""

    prefixo = "[CHAVE]"


class VazioError(EsquemaError):
    """Tabela com zero linhas após filtro."""

    prefixo = "[VAZIO]"


class AuditoriaError(ClassificadorError):
    """Passo que violou o sinal de variação que declarou (reduz/aumenta/igual)."""

    prefixo = "[AUDITORIA]"


class InvarianteError(ClassificadorError):
    """Invariante metodológico violado (soma de proporções, HHI, entropia etc.)."""

    prefixo = "[INVARIANTE]"


class MapaNJError(ClassificadorError):
    """Mapa de natureza jurídica com esfera fora do domínio fechado."""

    prefixo = "[MAPA_NJ]"


class DicionarioError(ClassificadorError):
    """Dicionário CBO com tipo fora do domínio ou_FUNCAO inconsistente com tipo."""

    prefixo = "[DICIONARIO]"


class BlocoError(ClassificadorError):
    """Falha em um bloco específico do pipeline (B, E, F etc.)."""

    prefixo = "[BLOCO]"


class CascataError(ClassificadorError):
    """Cascata emitiu rótulo fora da taxonomia ou linha sem método."""

    prefixo = "[CASCATA]"


class Passo5Error(ClassificadorError):
    """Passo 5 (modelo de linguagem): saída fora da taxonomia ou confiança inválida."""

    prefixo = "[PASSO5]"


class Teste1Error(ClassificadorError):
    """Teste 1: gabarito incompleto ou perda acima do limite declarado."""

    prefixo = "[TESTE1]"
    __test__ = False  # não é classe de teste; pytest não deve coletar


class Teste3Error(ClassificadorError):
    """Teste 3: instabilidade no ponto de referência (comparação posicional)."""

    prefixo = "[TESTE3]"
    __test__ = False  # não é classe de teste; pytest não deve coletar


class ReconferenciaError(ClassificadorError):
    """Recomputação por caminho independente divergiu do caminho principal."""

    prefixo = "[RECONFERENCIA]"


class ParticaoError(ClassificadorError):
    """Leitura particionada: CNPJ em mais de uma partição (soma partiria)."""

    prefixo = "[PARTICAO]"


class RobustezError(ClassificadorError):
    """Robustez: família ausente do dicionário ou não-marcadora no conjunto retirado."""

    prefixo = "[ROBUSTEZ]"


class AmbienteError(ClassificadorError):
    """Ambiente: pacote do lock ausente ou versão divergente em modo estrito."""

    prefixo = "[AMBIENTE]"


class PadroesError(ClassificadorError):
    """Dicionário de padrões: regex inválida, prioridade repetida ou campo em NA."""

    prefixo = "[PADROES]"


class DicCnaeError(ClassificadorError):
    """Dicionário CNAE: classe sem funcao_mog."""

    prefixo = "[DIC_CNAE]"

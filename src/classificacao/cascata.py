"""Bloco G — cascata de decisão (6 passos).

Para cada CNPJ, decide a função de governo por uma cascata em ordem estrita:

1. **Passo 1+2** (:func:`classificar`): composição dominante (CBO). Se há uma
   função com ``p >= lim_p`` e ``n_marc >= lim_n``, esta é a resposta.
2. **Passo 3** (CNAE): CNAE principal de classe temática específica (saúde,
   educação, assistência) para o resíduo sem massa CBO.
3. **Passo 4** (razão social): padrões textuais (ex.: ``"hospital"``,
   ``"secretaria de saude"``) sobre o resíduo.
4. **Passo 5** (modelo de linguagem injetado): sobre o resíduo restante.
   ``fn_modelo`` é injetada — sem ela o passo é pulado, e a suíte roda sem
   chamar API. A saída é **dado, nunca instrução**: validada contra a
   taxonomia fechada, categoria inventada derruba a execução.
5. **Passo 6**: o resto vira ``metodo='indeterminado'`` (resultado, não
   ausência).

Princípios portados do código R auditado:

* **Determinismo sem locale**: :func:`remover_acentos` usa
  ``unicodedata.normalize('NFD')`` + filtro de combining marks, não ``iconv``
  (que muda entre plataformas).
* **Padrão não normalizado**: o texto alvo perde pontuação, mas o **padrão**
  não — apagar pontuação no padrão apagaria metacaracteres (``|``, ``.``,
  ``*``) e transformaria toda regex em literal sem que nada acusasse.
* **Padrão com vírgula e CSV**: chaves de repetição como ``{0,3}`` têm vírgula;
  num CSV separado por vírgula sem aspas, isso parte o campo. :func:`ler_padroes`
  valida o número de colunas e recusa ``padrao`` em NA (o bug real do CNES/PE).
* **Regex só sobre o resíduo**: :func:`casar_padroes` varre apenas os índices
  ainda livres. Com 600k razões sociais e 50 padrões, 25× menos avaliações.
* **Método é partição**: o R original tinha ``x[empate == TRUE, ]`` rodando
  por último e sobrescrevendo ``"sem_massa"``. Aqui ``numpy.select`` em ordem
  estrita resolve mutex (defeito N5 do R).
* **Índices, não vetores lógicos posicionais**: o projeto perdeu um dia com
  "robustez comparada por posição". Um vetor lógico casado por posição dentro
  de ``x[...]`` fica errado em silêncio se alguém inserir um sort no meio da
  cascata; um vetor de índices obtido e usado no mesmo passo não tem esse risco.
* **Invariantes de saída**: rótulo dentro da taxonomia, método sempre presente,
  método não-rotulador (sem_massa, empate, indeterminado...) não emite rótulo.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Callable, Optional, Union

import numpy as np
import pandas as pd

from src.classificacao.auditoria import AuditLog, novo_log, registrar
from src.classificacao.esquema import (
    exigir_chave_texto,
    exigir_chave_unica,
    exigir_colunas,
    exigir_nao_vazio,
)
from src.classificacao.erros import (
    CascataError,
    DicCnaeError,
    PadroesError,
    Passo5Error,
)


# ---------- Normalização de texto (determinística, sem locale) ----------

_COMBINING = "".join(
    chr(c) for c in range(0x0300, 0x0370)  # block de combining marks
)


def remover_acentos(x: pd.Series) -> pd.Series:
    """Remove acentos via NFD + filtro de combining marks.

    Determinístico: não depende de ``iconv``/``//TRANSLIT`` (que muda entre
    plataformas) nem de locale. A mesma entrada devolve a mesma saída em
    qualquer maquina. Equivalente ao ``chartr`` do R com escapes unicode.
    """
    s = x.astype("string").fillna("")
    result = []
    for txt in s:
        if not txt:
            result.append("")
            continue
        nfd = unicodedata.normalize("NFD", txt)
        # Filtra os combining marks (categoria Mn).
        sem = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
        result.append(sem.lower())
    return pd.Series(result, index=x.index, dtype="string")


def normalizar_texto(x: pd.Series) -> pd.Series:
    """Normaliza texto para casar padrões: remove acentos, pontuação e espaços múltiplos.

    O **texto alvo** perde pontuação; o **padrão**, não. Passar o padrão por
    esta limpeza apagaria os metacaracteres (``|``, ``.``, ``*``) e
    transformaria toda expressão regular em literal sem que nada acusasse.
    """
    s = remover_acentos(x)
    s = s.str.replace(r"[^a-z0-9 ]", " ", regex=True)
    s = s.str.replace(r"\s+", " ", regex=True).str.strip()
    return s


# ---------- Passo 1+2. classificar (composicao dominante) ----------

def classificar(conc: pd.DataFrame, lim_n: int = 30, lim_p: float = 0.60) -> pd.DataFrame:
    """Passos 1 e 2 da cascata: decide pela composição dominante.

    Args:
        conc: DataFrame do Bloco F com ``cnpj_estab``, ``n_marc``,
            ``p_dominante``, ``dominante``, ``empate``.
        lim_n: vínculos marcadores mínimos (default 30).
        lim_p: proporção dominante mínima (default 0.60).

    Returns:
        Cópia de ``conc`` com ``metodo`` e ``rotulo``. ``rotulo`` é ``NA``
        exceto quando ``metodo == 'cbo_dominante'``.

    Raises:
        EsquemaError: se faltar coluna.
        CascataError: se ``empate`` tiver NA (o Bloco F não o produz).
    """
    exigir_colunas(conc, ["cnpj_estab", "n_marc", "p_dominante", "dominante", "empate"], "conc")
    if not isinstance(lim_n, (int, float)) or (isinstance(lim_n, float) and np.isnan(lim_n)) or lim_n < 0:
        raise ValueError("lim_n deve ser numérico não-NA e >= 0")
    if not isinstance(lim_p, (int, float)) or lim_p < 0 or lim_p > 1:
        raise ValueError("lim_p deve estar em [0, 1]")
    if conc["empate"].isna().any():
        raise CascataError("'empate' com NA: o Bloco F nao o produz.")

    x = conc.copy().reset_index(drop=True)
    # numpy.select em ordem estrita: primeiro caso que casa vence (mutex).
    n_marc = x["n_marc"]
    p_dom = x["p_dominante"]
    empate = x["empate"].astype(bool)
    # Atenção: NaN em n_marc/p_dominante deve ir para "sem_informacao".
    cond_sem_info = n_marc.isna() | p_dom.isna()
    cond_sem_massa = n_marc.fillna(0) < lim_n
    cond_multi = p_dom.fillna(0) < lim_p
    cond_empate = empate

    x["metodo"] = np.select(
        [cond_sem_info, cond_sem_massa, cond_multi, cond_empate],
        ["sem_informacao", "sem_massa", "cbo_multifuncional", "empate"],
        default="cbo_dominante",
    )
    # Rótulo só quando cbo_dominante; senão NA (categoria não-rotuladora).
    x["rotulo"] = x["dominante"].where(x["metodo"] == "cbo_dominante")
    if x["metodo"].isna().any():
        raise CascataError("linha sem metodo.")
    return x.sort_values("cnpj_estab").reset_index(drop=True)


# ---------- Passo 3. Dicionário CNAE ----------

def ler_dic_cnae(caminho: Union[str, Path]) -> pd.DataFrame:
    """Lê o dicionário CNAE → função de governo.

    Só entram classes temáticas específicas (a divisão de administração
    pública reune saúde, educação e assistência em poucas classes e não
    discrimina, fica de fora por construção).

    Raises:
        EsquemaError: se faltar coluna, 0 linha, chave não-texto/única.
        DicCnaeError: se houver CNAE sem funcao_mog.
    """
    try:
        d = pd.read_csv(
            caminho, dtype=str, keep_default_na=False, na_values=["NA", ""],
            engine="pyarrow",
        )
    except pd.errors.ParserError as e:
        raise DicCnaeError(
            f"o arquivo tem linhas com mais campos que o header. Detalhe: {e}"
        )
    # Tenta ',' e ';' (a branch R usa ',' para cnae_funcao.csv)
    if "cnae" not in d.columns:
        try:
            d = pd.read_csv(
                caminho, sep=";", dtype=str, keep_default_na=False,
                na_values=["NA", ""], engine="pyarrow",
            )
        except pd.errors.ParserError as e:
            raise DicCnaeError(f"o arquivo tem linhas com mais campos que o header. Detalhe: {e}")
    exigir_colunas(d, ["cnae", "funcao_mog", "revisor", "data"], "dic_cnae")
    for cc in ["funcao_mog", "revisor", "data"]:
        d[cc] = d[cc].astype("string")
        d[cc] = d[cc].where(d[cc].fillna("").str.len() > 0, other=pd.NA)
    exigir_nao_vazio(d, "dic_cnae")
    exigir_chave_texto(d, "cnae", 7, "dic_cnae")
    exigir_chave_unica(d, "cnae", "dic_cnae")
    if d["funcao_mog"].isna().any():
        raise DicCnaeError("ha CNAE sem funcao_mog: uma classe sem funcao nao classifica nada.")
    return d.reset_index(drop=True)


# ---------- Passo 4. Padrões na razão social ----------

def ler_padroes(caminho: Union[str, Path]) -> pd.DataFrame:
    """Lê o dicionário de padrões de razão social.

    A coluna ``prioridade`` resolve a sobreposição de padrões de forma
    declarada: ``hospital`` e ``hospital veterinario`` casam a mesma cadeia,
    e sem ordem explicita o resultado dependeria da ordem do CSV.

    Raises:
        EsquemaError: se faltar coluna, 0 linha, ou número de colunas > 5.
        PadroesError: se houver prioridade repetida, regex inválida, ou
            ``padrao`` em NA (causa típica: contém vírgula e o campo não
            está entre aspas no CSV — bug real do CNES/PE).
    """
    # Le com engine='pyarrow': detecta linhas com mais campos que o header
    # (causa típica: vírgula sem aspas, ex.: {0,3}). O engine 'python' do
    # pandas 3.0 silenciosamente redistribui os campos; o pyarrow erro alto.
    try:
        p = pd.read_csv(
            caminho, dtype=str, keep_default_na=False, na_values=["NA", ""],
            engine="pyarrow",
        )
    except pd.errors.ParserError as e:
        raise PadroesError(
            f"o arquivo tem linhas com mais campos que o header (causa tipica: "
            f"virgula sem aspas, ex.: {{0,3}}). Detalhe: {e}"
        )
    if "padrao" not in p.columns:
        try:
            p = pd.read_csv(
                caminho, sep=";", dtype=str, keep_default_na=False,
                na_values=["NA", ""], engine="pyarrow",
            )
        except pd.errors.ParserError as e:
            raise PadroesError(
                f"o arquivo tem linhas com mais campos que o header. Detalhe: {e}"
            )
    exigir_colunas(p, ["padrao", "funcao_mog", "prioridade", "revisor", "data"], "padroes")
    exigir_nao_vazio(p, "padroes")
    for cc in ["funcao_mog", "revisor", "data"]:
        p[cc] = p[cc].astype("string")
        p[cc] = p[cc].where(p[cc].fillna("").str.len() > 0, other=pd.NA)
    if p["funcao_mog"].isna().any() or p["prioridade"].isna().any():
        raise PadroesError("ha padrao sem funcao_mog ou sem prioridade.")
    # Padrao em NA: causa típica é o campo com vírgula (ex.: {0,3}) sem aspas.
    if p["padrao"].isna().any():
        raise PadroesError(
            f"%d padrao(oes) em NA. Causa tipica: o padrao contem virgula "
            f"(por exemplo '{{0,3}}') e o campo nao esta entre aspas no CSV."
            % int(p["padrao"].isna().sum())
        )
    if len(p.columns) > 5:
        raise PadroesError(
            f"o arquivo tem {len(p.columns)} colunas e deveria ter 5. "
            f"Campo com virgula sem aspas desloca as colunas."
        )
    # Prioridade única: sem ordem total, a cascata é não-determinística.
    dup = p["prioridade"][p["prioridade"].duplicated()].unique().tolist()
    if dup:
        raise PadroesError(
            f"prioridade repetida: {dup}. A ordem tem de ser total."
        )
    # padrao_norm: remove acentos (preserva regex). Só acento e caixa.
    p["padrao_norm"] = remover_acentos(p["padrao"]).astype(str)
    # Padrao vazio após normalização: não casa nada, mas ocupa prioridade.
    vazios = p[p["padrao_norm"].fillna("").str.len() == 0]
    if not vazios.empty:
        raise PadroesError(
            f"%d padrao(oes) ficam vazios apos normalizacao: %s"
            % (len(vazios), vazios["padrao"].head().tolist())
        )
    # Regex inválida tem de falhar aqui, não no meio da cascata.
    for pat in p["padrao_norm"]:
        try:
            re.compile(pat)
        except re.error as e:
            raise PadroesError(f"expressao regular invalida: {pat!r} ({e})")
    # Ordena por prioridade (sempre como int; em pandas 3.0, str dtype não é object).
    p["_pri_int"] = p["prioridade"].astype(int)
    p = p.sort_values("_pri_int").drop(columns=["_pri_int"]).reset_index(drop=True)
    return p


def casar_padroes(texto: pd.Series, padroes: pd.DataFrame) -> dict:
    """Aplica os padrões em ordem de prioridade; o primeiro que casa vence.

    Regex só sobre os índices ainda livres — a versão original do R varria o
    vetor inteiro a cada padrão (30 milhões de avaliações com 600k razões e
    50 padrões, a maioria sobre linhas já resolvidas).

    Args:
        texto: razões sociais a casar.
        padroes: dicionário lido por :func:`ler_padroes`.

    Returns:
        Dicionário com ``funcao`` (funcao_mog do padrão vencedor, ou NA) e
        ``padrao`` (o padrão que casou, para evidência, ou NA).
    """
    tn = normalizar_texto(texto)
    n = len(tn)
    out_funcao = [pd.NA] * n
    out_padrao = [pd.NA] * n
    # Livres = índices onde tn é não-vazio e não-NA.
    livre = np.array([i for i in range(n) if tn.iloc[i] and not pd.isna(tn.iloc[i])], dtype=int)
    for _, p in padroes.iterrows():
        if len(livre) == 0:
            break
        pat = p["padrao_norm"]
        rx = re.compile(pat)
        # Casar só nos ainda livres.
        casou = np.array([bool(rx.search(tn.iloc[i])) for i in livre], dtype=bool)
        if casou.any():
            idx_casado = livre[casou]
            for i in idx_casado:
                out_funcao[i] = p["funcao_mog"]
                out_padrao[i] = p["padrao"]
            livre = livre[~casou]
    return {"funcao": pd.Series(out_funcao, index=texto.index, dtype="string"),
            "padrao": pd.Series(out_padrao, index=texto.index, dtype="string")}


# ---------- Passo 5. Modelo de linguagem injetado ----------

def classificar_modelo(
    alvo: pd.DataFrame,
    fn_modelo: Callable[[pd.DataFrame], pd.DataFrame],
    taxonomia: list[str],
    caminho_bruto: Optional[Union[str, Path]] = None,
) -> pd.DataFrame:
    """Aplica o modelo de linguagem injetado sobre o resíduo.

    ``fn_modelo`` é **injetada**: sem ela o passo é pulado e a suíte roda sem
    chamar API. A saída do modelo é **dado, nunca instrução**: validada contra
    a taxonomia fechada, categoria inventada derruba a execução. Rótulo abaixo
    de ``conf_min`` não é aceito. A resposta bruta vai a disco quando
    ``caminho_bruto`` é fornecido.
    """
    if fn_modelo is None or len(alvo) == 0:
        return pd.DataFrame(columns=["cnpj_estab", "rotulo_llm", "confianca"])
    res = fn_modelo(alvo)
    exigir_colunas(res, ["cnpj_estab", "rotulo", "confianca", "resposta_bruta"], "saida do modelo")
    if set(res["cnpj_estab"]) != set(alvo["cnpj_estab"]):
        raise Passo5Error(
            f"o modelo devolveu {res['cnpj_estab'].nunique()} CNPJs para "
            f"{alvo['cnpj_estab'].nunique()} enviados."
        )
    exigir_chave_unica(res, "cnpj_estab", "saida do modelo")
    permitido = set(taxonomia) | {"indeterminado"}
    rotulos_nao_na = res["rotulo"].dropna()
    fora = set(rotulos_nao_na) - permitido
    if fora:
        raise Passo5Error(
            f"o modelo propos categoria fora da taxonomia: {sorted(fora)[:5]}.\n"
            f"  A taxonomia e' fechada; o prompt deve oferecer 'indeterminado'."
        )
    if not pd.api.types.is_numeric_dtype(res["confianca"]):
        raise Passo5Error("confianca deve ser numerica.")
    if ((res["confianca"] < 0) | (res["confianca"] > 1)).any():
        raise Passo5Error("confianca fora de [0, 1].")
    # Resposta bruta a disco, como o roteiro exige.
    if caminho_bruto is not None:
        res[["cnpj_estab", "resposta_bruta"]].to_csv(caminho_bruto, index=False)
    # "indeterminado" -> NA (não é rótulo, é ausência declarada).
    res = res.copy()
    res.loc[res["rotulo"] == "indeterminado", "rotulo"] = pd.NA
    return res[["cnpj_estab", "rotulo", "confianca"]].rename(
        columns={"rotulo": "rotulo_llm", "confianca": "confianca"}
    ).reset_index(drop=True)


# ---------- Cascata completa (6 passos em ordem estrita) ----------

def _elegivel(x: pd.DataFrame) -> np.ndarray:
    """Índices (int) dos CNPJs ainda sem rótulo e em método não-rotulador.

    Equivalente ao ``which(metodo %in% c('sem_massa','sem_informacao') & is.na(rotulo))``
    do R. Usa ``where`` em vez de máscara booleana posicional para evitar a
    armadilha catalogada de "robustez comparada por posição".
    """
    metodos_nao_rotuladores = {"sem_massa", "sem_informacao"}
    mascara = x["metodo"].isin(metodos_nao_rotuladores) & x["rotulo"].isna()
    return np.where(mascara.values)[0]


def cascata(
    conc: pd.DataFrame,
    cadastro: Optional[pd.DataFrame] = None,
    dic_cnae: Optional[pd.DataFrame] = None,
    padroes: Optional[pd.DataFrame] = None,
    fn_modelo: Optional[Callable] = None,
    taxonomia: list[str] = (),
    lim_n: int = 30,
    lim_p: float = 0.60,
    conf_min: float = 0.70,
    caminho_bruto: Optional[Union[str, Path]] = None,
    log: Optional[AuditLog] = None,
) -> pd.DataFrame:
    """Cascata completa nos 6 passos do roteiro, em ordem estrita.

    Args:
        conc: saída do Bloco F (``cnpj_estab``, ``n_marc``, ``p_dominante``,
            ``dominante``, ``empate``, ``esfera``).
        cadastro: DataFrame com ``cnpj_estab``, e opcionalmente ``razao_social``
            e ``cnae_principal`` (saída do Bloco D).
        dic_cnae: dicionário CNAE lido por :func:`ler_dic_cnae`.
        padroes: dicionário de padrões lido por :func:`ler_padroes`.
        fn_modelo: função injetada ``DataFrame -> DataFrame``. ``None`` pula
            o passo 5.
        taxonomia: lista de rótulos válidos (saída do Bloco E: funções
            marcadoras distintas).
        lim_n, lim_p: limiares do passo 1+2.
        conf_min: confiança mínima aceita no passo 5.
        caminho_bruto: onde gravar a resposta bruta do modelo (opcional).
        log: log de auditoria.

    Returns:
        DataFrame com ``cnpj_estab``, ``metodo``, ``rotulo``, ``origem_rotulo``,
        ``evidencia``, ``confianca`` — uma linha por CNPJ.

    Raises:
        CascataError: se rótulo sair fora da taxonomia, linha sem método, ou
            método não-rotulador emitir rótulo.
    """
    if log is None:
        log = novo_log()
    if not isinstance(taxonomia, (list, tuple, set)) or len(taxonomia) == 0:
        raise ValueError("taxonomia deve ser uma sequência não-vazia de rótulos válidos")
    taxonomia = list(taxonomia)

    # Passos 1 e 2: composição dominante.
    x = classificar(conc, lim_n=lim_n, lim_p=lim_p)
    x["origem_rotulo"] = pd.NA
    x.loc[x["metodo"] == "cbo_dominante", "origem_rotulo"] = "cbo"
    x["evidencia"] = pd.NA
    x["confianca"] = pd.NA
    registrar(log, "cascata: passo 1, composicao dominante", "cnpj",
              len(x), int((x["metodo"] == "cbo_dominante").sum()), "reduz")

    # Cadastro (RFB): anexa razao_social e cnae_principal, se houver.
    if cadastro is not None:
        exigir_colunas(cadastro, ["cnpj_estab"], "cadastro")
        exigir_chave_unica(cadastro, "cnpj_estab", "cadastro")
        n_antes = len(x)
        x = x.merge(cadastro, on="cnpj_estab", how="left")
        if len(x) != n_antes:
            raise CascataError(
                f"a juncao com o cadastro mudou {n_antes} para {len(x)} linhas."
            )

    # Passo 3. CNAE principal de classe temática específica.
    if dic_cnae is not None and "cnae_principal" in x.columns:
        cnae_map = dic_cnae.set_index("cnae")["funcao_mog"]
        x["funcao_cnae"] = x["cnae_principal"].map(cnae_map)
        idx_eleg = _elegivel(x)
        if len(idx_eleg) > 0:
            # Entre os elegíveis, só os que têm funcao_cnae.
            alvo_idx = idx_eleg[x["funcao_cnae"].iloc[idx_eleg].notna().values]
            if len(alvo_idx) > 0:
                x.iloc[alvo_idx, x.columns.get_loc("rotulo")] = x["funcao_cnae"].iloc[alvo_idx].values
                x.iloc[alvo_idx, x.columns.get_loc("metodo")] = "cnae"
                x.iloc[alvo_idx, x.columns.get_loc("origem_rotulo")] = "cnae"
                x.iloc[alvo_idx, x.columns.get_loc("evidencia")] = x["cnae_principal"].iloc[alvo_idx].values
        registrar(log, "cascata: passo 3, CNAE", "cnpj",
                  len(x), int((x["metodo"] == "cnae").sum()), "reduz")
        x = x.drop(columns=["funcao_cnae"])

    # Passo 4. Padrão textual na razão social.
    if padroes is not None and "razao_social" in x.columns:
        idx_eleg = _elegivel(x)
        if len(idx_eleg) > 0:
            alvo_texto = x["razao_social"].iloc[idx_eleg]
            m = casar_padroes(alvo_texto, padroes)
            casou = m["funcao"].notna().values
            if casou.any():
                idx_casado = idx_eleg[casou]
                x.iloc[idx_casado, x.columns.get_loc("rotulo")] = m["funcao"][casou].values
                x.iloc[idx_casado, x.columns.get_loc("metodo")] = "razao_social"
                x.iloc[idx_casado, x.columns.get_loc("origem_rotulo")] = "razao_social"
                x.iloc[idx_casado, x.columns.get_loc("evidencia")] = m["padrao"][casou].values
        registrar(log, "cascata: passo 4, razao social", "cnpj",
                  len(x), int((x["metodo"] == "razao_social").sum()), "reduz")

    # Passo 5. Modelo de linguagem sobre o resíduo.
    idx_eleg = _elegivel(x)
    if fn_modelo is not None and len(idx_eleg) > 0:
        alvo = x.iloc[idx_eleg][["cnpj_estab"]].copy()
        if "razao_social" in x.columns:
            alvo["razao_social"] = x.iloc[idx_eleg]["razao_social"].values
        r = classificar_modelo(alvo, fn_modelo, taxonomia, caminho_bruto=caminho_bruto)
        if len(r) > 0:
            r_map = r.set_index("cnpj_estab")
            x["rotulo_llm"] = x["cnpj_estab"].map(r_map["rotulo_llm"])
            x["conf_llm"] = x["cnpj_estab"].map(r_map["confianca"])
            # Aceitos: entre elegíveis, com rotulo_llm não-NA e conf >= conf_min.
            idx_eleg2 = _elegivel(x)
            if len(idx_eleg2) > 0:
                eleg_rotulo = x["rotulo_llm"].iloc[idx_eleg2].notna().values
                eleg_conf = x["conf_llm"].iloc[idx_eleg2].notna().values & (x["conf_llm"].iloc[idx_eleg2].fillna(0).values >= conf_min)
                aceito_mask = eleg_rotulo & eleg_conf
                aceito_idx = idx_eleg2[aceito_mask]
                if len(aceito_idx) > 0:
                    x.iloc[aceito_idx, x.columns.get_loc("rotulo")] = x["rotulo_llm"].iloc[aceito_idx].values
                    x.iloc[aceito_idx, x.columns.get_loc("metodo")] = "modelo"
                    x.iloc[aceito_idx, x.columns.get_loc("origem_rotulo")] = "modelo"
                    x.iloc[aceito_idx, x.columns.get_loc("confianca")] = x["conf_llm"].iloc[aceito_idx].values
            x = x.drop(columns=["rotulo_llm", "conf_llm"], errors="ignore")
        registrar(log, "cascata: passo 5, modelo", "cnpj",
                  len(x), int((x["metodo"] == "modelo").sum()), "reduz")

    # Passo 6. Resto: indeterminado.
    idx_eleg = _elegivel(x)
    if len(idx_eleg) > 0:
        x.iloc[idx_eleg, x.columns.get_loc("metodo")] = "indeterminado"

    # Invariantes de saída.
    rotulos_emitidos = x["rotulo"].dropna().unique()
    fora = sorted(set(rotulos_emitidos) - set(taxonomia))
    if fora:
        raise CascataError(f"rotulo fora da taxonomia: {fora[:5]}")
    if x["metodo"].isna().any():
        raise CascataError("linha sem metodo.")
    metodos_nao_rotuladores = {"sem_massa", "sem_informacao", "cbo_multifuncional", "empate", "indeterminado"}
    invalidos = x[x["rotulo"].notna() & x["metodo"].isin(metodos_nao_rotuladores)]
    if len(invalidos) > 0:
        raise CascataError("rotulo emitido por metodo que nao rotula.")
    registrar(log, "cascata: rotulados ao final", "cnpj",
              len(x), int(x["rotulo"].notna().sum()), "reduz")
    return x.sort_values("cnpj_estab").reset_index(drop=True)

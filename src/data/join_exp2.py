"""Junção das bases RAIS/CNES/Escolar/SUAS para o Experimento 2.

Experimento não-diacrônico (anos mistos aceitos por decisão do projeto):
  - RAIS  ........ 2018  (Paraná, vínculos publico+osc)
  - CNES  ........ 2018  (snapshot dez/2018, contagem municipal)
  - Censo Escolar . 2018  (Paraná, docentes)
  - Censo SUAS .... 2022  (Paraná, trabalhadores CRAS — único ano disponível)

Este script entrega APENAS a junção + classificação por regras + vetor de
composição municipal. NÃO calibra o "fator de tradução" (Decisão A) nem mede
o trânsito de pessoas — esses são scripts seguintes.

Estágios:
  1. Carga e normalização das chaves municipais (IBGE 6 dígitos).
  2. Vetor de composição municipal — contagens de profissionais de saúde
     (CNES), educação (Escolar) e assistência social (SUAS) por município,
     convertidas em proporções p_saude, p_educacao, p_assist_social, p_outros.
  3. Flag single × multi-CNPJ — por município, contar id_estab públicos
     municipais distintos; ==1 => single (prefeitura em bloco único), >1 => multi.
  4. Classificador MOG 42 por regras (Decisão B/C — IA só em residual):
        a. razao_social (regex de padroes_razao_social.csv, por prioridade)
        b. clas_cnae20 (match exato com cnae_funcao.csv, normalizado a 5 dig.)
        c. sem_classificacao (residual — candidato a IA em etapa posterior)
     Sem uso de CBO (o CBO marca o trabalhador, não o estabelecimento).
  5. Atribuição por vínculo: anexa setor_mog (do estabelecimento), flag
     multicnpj do município e o vetor de composição p_* do município.
  6. Saídas em dados/join/

Alinhamento metodológico (docs/experimento_2.md):
  - Anti-circularidade (§3): a classificação usa só regras + fontes externas
    (CNES/Escolar/SUAS). O vínculo OSC do próprio indivíduo NÃO entra na
    classificação do setor público — o trânsito é etapa posterior.
  - Fator de tradução (§A): fora deste script. Aqui só entregamos a estrutura
    multi/single + vetores para a calibração usar.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

import argparse

import pandas as pd

_PROJETO_RAIZ = Path(__file__).resolve().parents[2]
DADOS = _PROJETO_RAIZ / "dados"
DADOS_JOIN = DADOS / "join"
DADOS_DICIONARIOS = DADOS / "dicionarios"

UF_PARANA = 41

# ---- Caminhos das bases ----
RAIS_CSV = DADOS / "rais" / "vinculos_exp2_2018_uf41.csv"
CNES_CONTAGEM_CSV = DADOS / "cnes" / "cnes_contagem_municipio_2018_uf41_201812.csv"
ESCOLAR_CSV = DADOS / "escolar" / "bquxjob_21204d65_19fe8f36540.csv"
SUAS_RH_CSV = DADOS / "suas" / "Censo_SUAS_2022_CRAS_RH.csv"

# ---- Caminhos dos dicionários ----
DIC_PADROES = DADOS_DICIONARIOS / "padroes_razao_social.csv"
DIC_CNAE = DADOS_DICIONARIOS / "cnae_funcao.csv"
DIC_NJ = DADOS_DICIONARIOS / "mapa_nj.csv"

SETOR_OUTROS = "outros"
SETOR_NAO_CLASSIFICADO = None  # residual -> vira NaN no CSV


# =========================================================================
# Carga e normalização das bases
# =========================================================================


def _ibge6(s: pd.Series) -> pd.Series:
    """Normaliza códigos municipais para IBGE 6 dígitos (com zfill à esquerda)."""
    return s.astype(str).str.strip().str.zfill(6).str[:6]


def carregar_rais() -> pd.DataFrame:
    """RAIS PR 2018 — vínculos publico+osc com campos relevantes ao experimento."""
    dtypes = {
        "ano": "int16",
        "cpf": str, "id_estab": str, "cnpj_raiz": str,
        "codemun": str, "uf_ipea": "int16",
        "cbo2002": str, "clas_cnae20": str, "natureza_juridica": str,
        "razao_social": str,
        "genero": "Int16", "raca_cor": "Int16", "grau_instr": "Int16",
        "idade": "Int16",
        "tipo_empregador": str, "esfera": str, "poder": str, "tipo_adm": str,
    }
    df = pd.read_csv(RAIS_CSV, dtype=dtypes, low_memory=False)
    df["codemun"] = _ibge6(df["codemun"])
    return df


def carregar_cnes_contagem() -> pd.DataFrame:
    """Contagem CNES por município -> n_prof_saude (todos do CNES são de saúde)."""
    df = pd.read_csv(
        CNES_CONTAGEM_CSV,
        usecols=["codufmun", "n_profissionais"],
        dtype={"codufmun": str},
    )
    df["codufmun"] = _ibge6(df["codufmun"])
    return (
        df.rename(columns={"codufmun": "codemun", "n_profissionais": "n_prof_saude"})
        [["codemun", "n_prof_saude"]]
    )


def carregar_escolar() -> pd.DataFrame:
    """Censo Escolar PR 2018 -> n_prof_educacao = docentes distintos por município.

    O arquivo tem linhas duplicadas (mesmo docente x escola aparece N vezes,
    uma por turma/disciplina). Dedup por id_docente dentro de cada município.
    id_municipio vem em IBGE 7 dígitos -> truncamos a 6.
    """
    df = pd.read_csv(
        ESCOLAR_CSV, dtype={"id_municipio": str, "id_docente": str}, usecols=["id_municipio", "id_docente"]
    )
    df["codemun"] = _ibge6(df["id_municipio"].str[:6])
    df = df.dropna(subset=["id_docente"])
    df = df[df["id_docente"].str.len() > 0]
    g = df.groupby("codemun", observed=True)["id_docente"].nunique().reset_index()
    g.columns = ["codemun", "n_prof_educacao"]
    return g


def carregar_suas() -> pd.DataFrame:
    """Censo SUAS RH 2022 PR -> n_prof_assist_social = trabalhadores por município.

    Cada linha da base RH é um trabalhador de CRAS. Sem ID individual único,
    contamos linhas (= vínculos-trabalhador) por IBGE 6. Base em latin-1.
    """
    df = pd.read_csv(SUAS_RH_CSV, sep=";", dtype=str, encoding="latin1", usecols=["IBGE"])
    df = df[df["IBGE"].notna() & df["IBGE"].str.match(r"^\d{6}$")]
    df = df[df["IBGE"].str.startswith(str(UF_PARANA))]
    df["codemun"] = _ibge6(df["IBGE"])
    g = df.groupby("codemun", observed=True).size().reset_index(name="n_prof_assist_social")
    return g


# =========================================================================
# Dicionários (regras auditáveis)
# =========================================================================


def carregar_padroes_regex() -> list[tuple[int, re.Pattern, str]]:
    """Lista de (prioridade, regex compilado, funcao_mog) ordenada por prioridade.

    menor prioridade = aplicada primeiro (first match wins).
    """
    df = pd.read_csv(DIC_PADROES)
    out = [
        (int(r.prioridade), re.compile(r.padrao, re.IGNORECASE), str(r.funcao_mog))
        for r in df.itertuples(index=False)
    ]
    out.sort(key=lambda x: x[0])
    return out


def carregar_cnae_dict() -> dict[str, str]:
    """Mapa {cnae_classe_5dig: funcao_mog}.

    O dicionário traz subclasses de 7 dígitos; a RAIS armazena a classe de 5.
    Normalizamos truncando ambos aos 5 primeiros dígitos SEM zfill (zfill
    quebraria o match: "86101".zfill(7)[:5] == "00861" != "86101").
    Havendo conflito (duas subclasses da mesma classe apontando setores
    diferentes), mantemos o primeiro encontrado (alerta no log).
    """
    df = pd.read_csv(DIC_CNAE, dtype=str)
    df["cnae5"] = df["cnae"].str.strip().str[:5]
    mapa: dict[str, str] = {}
    conflitos: list[str] = []
    for r in df.itertuples(index=False):
        c = str(r.cnae5)
        novo = str(r.funcao_mog)
        if c in mapa and mapa[c] != novo:
            conflitos.append(f"{c}: {mapa[c]} != {novo}")
            continue
        mapa[c] = novo
    if conflitos:
        print(f"  [aviso] conflitos CNAE resolvidos (manteve o primeiro): {conflitos}")
    return mapa


def carregar_esfera_nj() -> dict[str, str]:
    """Mapa {natureza_juridica: esfera} a partir de mapa_nj.csv."""
    df = pd.read_csv(DIC_NJ, dtype=str)
    return {str(r.natureza_juridica).strip(): str(r.esfera) for r in df.itertuples(index=False)}


# =========================================================================
# Estágio 2: Vetor de composição municipal
# =========================================================================


def compor_vetor_municipal(
    cnes: pd.DataFrame,
    escolar: pd.DataFrame,
    suas: pd.DataFrame,
) -> pd.DataFrame:
    """Merge das 3 contagens por município -> proporções p_*.

    Saídas por município:
      codemun, n_prof_saude, n_prof_educacao, n_prof_assist_social,
      p_saude, p_educacao, p_assist_social, p_outros
    onde p_* = n_prof_* / soma_total e p_outros = max(0, 1 - soma(p_setores)).
    Municípios sem contagem em uma base recebem 0 naquela base.
    """
    mun_base = (
        cnes[["codemun"]]
        .merge(escolar[["codemun"]], on="codemun", how="outer")
        .merge(suas[["codemun"]], on="codemun", how="outer")
        .drop_duplicates("codemun")
    )
    df = (
        mun_base
        .merge(cnes, on="codemun", how="left")
        .merge(escolar, on="codemun", how="left")
        .merge(suas, on="codemun", how="left")
    )
    for col in ["n_prof_saude", "n_prof_educacao", "n_prof_assist_social"]:
        df[col] = df[col].fillna(0).astype("int64")

    total = (
        df["n_prof_saude"]
        + df["n_prof_educacao"]
        + df["n_prof_assist_social"]
    )
    # Evitar divisão por zero (municípios sem nenhuma contagem).
    denom = total.where(total > 0, pd.Series([1] * len(total)))
    df["p_saude"] = (df["n_prof_saude"] / denom).astype("float64")
    df["p_educacao"] = (df["n_prof_educacao"] / denom).astype("float64")
    df["p_assist_social"] = (df["n_prof_assist_social"] / denom).astype("float64")
    # Para municípios sem nenhuma contagem (total==0), p_outros=1 (tudo residual).
    p_outros = 1.0 - (df["p_saude"] + df["p_educacao"] + df["p_assist_social"])
    df["p_outros"] = p_outros.clip(lower=0.0).astype("float64")
    # Garantir que municípios sem contagem tenham p_outros=1 e p_setores=0.
    mask_zero = total == 0
    if mask_zero.any():
        df.loc[mask_zero, ["p_saude", "p_educacao", "p_assist_social"]] = 0.0
        df.loc[mask_zero, "p_outros"] = 1.0

    # Arredondar para limpar ruído de float (ex.: 1.1e-16 que vira 0).
    for col in ["p_saude", "p_educacao", "p_assist_social", "p_outros"]:
        df[col] = df[col].round(10)

    df["uf_ipea"] = df["codemun"].str[:2].astype("int16")
    return df.sort_values("codemun").reset_index(drop=True)


# =========================================================================
# Estágio 3: Flag single × multi-CNPJ
# =========================================================================


def flag_multicnpj(rais: pd.DataFrame) -> pd.DataFrame:
    """Marca cada município como multi (True) ou single (False) CNPJ.

    Heurística: por codemun, contar id_estab distintos com
    tipo_empregador=publico AND esfera=M.
      ==1 -> single  (prefeitura em bloco único — Decisão A do experimento)
      >1  -> multi  (cada secretaria costuma ter CNPJ próprio)
    """
    pub_m = rais[(rais["tipo_empregador"] == "publico") & (rais["esfera"] == "M")].copy()
    g = pub_m.groupby("codemun", observed=True)["id_estab"].nunique().reset_index()
    g.columns = ["codemun", "n_estab_publicos_mun"]
    g["multicnpj"] = g["n_estab_publicos_mun"] > 1
    # Municípios sem nenhum estabelecimento público municipal (zero vínculos):
    # não há prefeitura na RAIS -> tratamos como single (multicnpj=False) por
    # conservadorismo (não vira "multi" sem evidência).
    return g


# =========================================================================
# Estágio 4: Classificador MOG 42 por regras
# =========================================================================


def classificar_estabelecimentos(
    estab: pd.DataFrame,
    padroes: list[tuple[int, re.Pattern, str]],
    cnae_dict: dict[str, str],
) -> pd.DataFrame:
    """Aplica as regras a cada estabelecimento.

    Ordem: (a) regex da razao_social por prioridade; (b) match exato
    clas_cnae20 -> cnae_dict; (c) sem_classificacao (residual).

    Args:
        estab: DataFrame com colunas id_estab, razao_social, clas_cnae20
               (uma linha por estabelecimento único).
        padroes: lista ordenada (prioridade, regex, funcao_mog).
        cnae_dict: mapa {cnae5: funcao_mog}.

    Returns:
        DataFrame com id_estab, setor_mog, fonte_setor.
        fonte_setor ∈ {'razao_social', 'cnae', 'sem_classificacao'}.
    """
    setores: list[str | None] = []
    fontes: list[str] = []

    razao = estab["razao_social"].fillna("").str.lower()
    # clas_cnae20 na RAIS já vem em 5 dígitos (classe). Apenas strip — não
    # usar zfill, senão "86101" viraria "00861" e quebraria o match.
    cnae = estab["clas_cnae20"].fillna("").astype(str).str.strip().str[:5]

    for i in range(len(estab)):
        rs = razao.iloc[i]
        cn = cnae.iloc[i]
        setor: str | None = None
        fonte = "sem_classificacao"

        # (a) razao_social — regras por prioridade
        if rs:
            for _prio, regex, funcao in padroes:
                if regex.search(rs):
                    setor = funcao
                    fonte = "razao_social"
                    break

        # (b) CNAE exato — só se a razao_social não casou
        if setor is None and cn and cn in cnae_dict:
            setor = cnae_dict[cn]
            fonte = "cnae"

        setores.append(setor)
        fontes.append(fonte)

    out = pd.DataFrame(
        {"id_estab": estab["id_estab"].values, "setor_mog": setores, "fonte_setor": fontes},
        index=pd.RangeIndex(len(estab)),
    )
    return out


def estabelecimentos_unicos(rais: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por id_estab com razao_social e clas_cnae20 (modo mais frequente)."""
    cols = ["id_estab", "razao_social", "clas_cnae20"]
    e = rais[cols].copy()
    e["razao_social"] = e["razao_social"].fillna("")
    e["clas_cnae20"] = e["clas_cnae20"].fillna("")
    # Agrega pelo valor mais frequente (moda) por id_estab, para tolerar
    # inconsistências eventuais entre vínculos do mesmo estabelecimento.
    def _mode(s: pd.Series) -> str:
        m = s.mode()
        return m.iloc[0] if not m.empty else ""

    agg = (
        e.groupby("id_estab", observed=True)
        .agg(
            razao_social=pd.NamedAgg(column="razao_social", aggfunc=_mode),
            clas_cnae20=pd.NamedAgg(column="clas_cnae20", aggfunc=_mode),
        )
        .reset_index()
    )
    return agg


# =========================================================================
# Estágio 5: Junção final nos vínculos
# =========================================================================


def juntar(
    rais: pd.DataFrame,
    composicao: pd.DataFrame,
    flag_mun: pd.DataFrame,
    classif_estab: pd.DataFrame,
) -> pd.DataFrame:
    """Anexa ao DataFrame de vínculos: multicnpj, setor_mog, fonte_setor, p_*.

    - setor_mog/fonte_setor: classificação do estabelecimento (None se residual).
    - multicnpj/n_estab_publicos_mun: flag do município (originada da RAIS).
    - p_saude/p_educacao/p_assist_social/p_outros e n_prof_*: do município.
    """
    df = rais.merge(classif_estab, on="id_estab", how="left")
    df = df.merge(flag_mun, on="codemun", how="left")
    df["multicnpj"] = df["multicnpj"].fillna(False).astype("boolean")
    df["n_estab_publicos_mun"] = df["n_estab_publicos_mun"].fillna(0).astype("int32")
    df = df.merge(
        composicao.drop(columns=["uf_ipea"], errors="ignore"),
        on="codemun",
        how="left",
    )
    # Reconhecer setor_mog como category para economizar memória.
    df["setor_mog"] = df["setor_mog"].astype("category")
    df["fonte_setor"] = df["fonte_setor"].astype("category")
    return df


# =========================================================================
# Estágio 6: Diagnóstico da classificação
# =========================================================================


def diagnostico(df: pd.DataFrame) -> pd.DataFrame:
    """Resumo da cobertura da taxonomia para direcionar a etapa de IA.

    Crosstab fonte_setor × (multicnpj, tipo_empregador) + distribuição de
    setor_mog. Insumo direto para medir a % residual que precisará de IA.
    """
    rows: list[dict] = []

    def add(dim: str, val: str, sub: pd.DataFrame) -> None:
        n = len(sub)
        if n == 0:
            return
        rec = {"dimensao": dim, "valor": val, "n_vinculos": int(n)}
        fonte_counts = sub["fonte_setor"].value_counts(dropna=False)
        for f in ["razao_social", "cnae", "sem_classificacao"]:
            rec[f"n_{f}"] = int(fonte_counts.get(f, 0))
            rec[f"pct_{f}"] = round(100 * rec[f"n_{f}"] / n, 2)
        rows.append(rec)

    add("total", "todos", df)
    for tipo in sorted(df["tipo_empregador"].dropna().unique()):
        add("tipo_empregador", str(tipo), df[df["tipo_empregador"] == tipo])
    for mc in [True, False]:
        sub = df[df["multicnpj"] == mc]
        if len(sub):
            add("multicnpj", "multi" if mc else "single", sub)
    # Quebra combinada mais útil para a etapa de IA:
    for tipo in sorted(df["tipo_empregador"].dropna().unique()):
        for mc in [True, False]:
            sub = df[(df["tipo_empregador"] == tipo) & (df["multicnpj"] == mc)]
            if len(sub):
                add("tipo_x_multicnpj", f"{tipo}/{'multi' if mc else 'single'}", sub)

    diag = pd.DataFrame(rows)

    # Distribuição do setor_mog (apenas classificados)
    classif = df[df["setor_mog"].notna()]
    setores = (
        classif.groupby("setor_mog", observed=True)
        .size()
        .reset_index(name="n_vinculos")
        .rename(columns={"setor_mog": "setor_mog"})
    )
    setores["pct"] = round(100 * setores["n_vinculos"] / len(classif), 2) if len(classif) else 0
    return diag, setores


# =========================================================================
# Orquestração
# =========================================================================


def salvar_csv(df: pd.DataFrame, caminho: Path) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(caminho, index=False, encoding="utf-8")
    return caminho


def executar(escrever_parquet: bool = True) -> dict[str, Path]:
    """Executa todos os estágios e grava as saídas em dados/join/.

    Returns: mapa {nome: caminho} dos arquivos gerados.
    """
    DADOS_JOIN.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}

    print("[1/6] Carregando bases...")
    rais = carregar_rais()
    cnes = carregar_cnes_contagem()
    escolar = carregar_escolar()
    suas = carregar_suas()
    print(
        f"  RAIS: {len(rais):,} vínculos | CNES: {len(cnes):,} mun | "
        f"Escolar: {len(escolar):,} mun | SUAS: {len(suas):,} mun"
    )

    print("[2/6] Compondo vetor municipal...")
    composicao = compor_vetor_municipal(cnes, escolar, suas)
    out["composicao"] = salvar_csv(
        composicao, DADOS_JOIN / f"composicao_municipal_uf{UF_PARANA}.csv"
    )
    print(
        f"  municípios: {len(composicao):,} | "
        f"com SUAS faltantes (n_prof_assist_social=0): "
        f"{(composicao['n_prof_assist_social'] == 0).sum()}"
    )

    print("[3/6] Detectando single/multi-CNPJ...")
    flag_mun = flag_multicnpj(rais)
    n_single = (~flag_mun["multicnpj"]).sum()
    n_multi = flag_mun["multicnpj"].sum()
    print(f"  single-CNPJ: {n_single} mun | multi-CNPJ: {n_multi} mun")

    print("[4/6] Carregando dicionários e classificando estabelecimentos...")
    padroes = carregar_padroes_regex()
    cnae_dict = carregar_cnae_dict()
    estab = estabelecimentos_unicos(rais)
    print(f"  estabelecimentos únicos: {len(estab):,}")
    classif = classificar_estabelecimentos(estab, padroes, cnae_dict)
    fe = classif["fonte_setor"].value_counts(dropna=False).to_dict()
    print(
        f"  classificação: razao_social={fe.get('razao_social', 0):,} | "
        f"cnae={fe.get('cnae', 0):,} | "
        f"sem_classificacao={fe.get('sem_classificacao', 0):,}"
    )

    print("[5/6] Juntando tudo nos vínculos...")
    df = juntar(rais, composicao, flag_mun, classif)
    out["vinculos"] = salvar_csv(
        df, DADOS_JOIN / f"vinculos_exp2_join_uf{UF_PARANA}.csv"
    )
    if escrever_parquet:
        pq = DADOS_JOIN / f"vinculos_exp2_join_uf{UF_PARANA}.parquet"
        df.to_parquet(pq, index=False)
        out["vinculos_parquet"] = pq
    print(f"  vínculos enriquecidos: {len(df):,}")

    print("[6/6] Diagnóstico da classificação...")
    diag, setores = diagnostico(df)
    out["diagnostico"] = salvar_csv(
        diag, DADOS_JOIN / f"diagnostico_classificacao_uf{UF_PARANA}.csv"
    )
    out["setores"] = salvar_csv(
        setores, DADOS_JOIN / f"diagnostico_setores_uf{UF_PARANA}.csv"
    )
    print("  cobertura da taxonomia (% por fonte):")
    print(diag[diag["dimensao"] == "total"][
        ["n_vinculos", "n_razao_social", "pct_razao_social", "n_cnae", "pct_cnae",
         "n_sem_classificacao", "pct_sem_classificacao"]
    ].to_string(index=False))
    print("\n  distribuição do setor_mog (classificados):")
    print(setores.to_string(index=False))

    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--no-parquet",
        action="store_true",
        help="Não gravar versão parquet do join (apenas CSV).",
    )
    args = parser.parse_args()

    arquivos = executar(escrever_parquet=not args.no_parquet)
    print("\nSaídas:")
    for nome, caminho in arquivos.items():
        print(f"  {nome:18} -> {caminho}")

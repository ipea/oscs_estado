"""Visualização de redes socioestatais para o Experimento 2 (Paraná 2018).

Parte de `dados/join/vinculos_exp2_join_uf41.csv` (RAIS enriquecida com
setor_mog e vetor de composição p_*) e constrói duas redes centradas na
circulação de pessoas entre OSCs e órgãos públicos:

  1. Bipartida Pessoa <-> Empregador (circulantes)
  2. Projeção OSC <-> Órgão Público (aresta = pessoas compartilhadas)

A dimensão setorial (Decisão B do experimento_2.md) é o diferencial: os nós
são coloridos por setor (saude / educacao / assistencia_social / outros),
permitindo visualizar a homofilia — circulação dentro do mesmo setor — que é
a questão central do experimento.

Atribuição setorial híbrida por estabelecimento (Decisão A + B):
  - setor_mog não-nulo (classificado por razao_social/CNAE) -> usar.
  - residual em órgão público MUNICIPAL -> argmax(p_saude, p_educacao,
    p_assist_social) do município (vetor de composição). Empate ou tudo zero
    -> 'outros'. Aplica o "vetor em vez de rótulo único" às prefeituras.
  - demais residual (OSC, público federal/estadual) -> 'outros'.

Anti-circularidade (§3 do experimento_2.md): setor_no de cada nó é derivado
só de atributos do próprio estabelecimento / do próprio município — nunca do
vínculo OSC do indivíduo. A assortatividade mede a homofilia observada sem
contaminar a classificação.

Saídas (em outputs/, gitignored):
  - rede_bipartida_PR_2018.html        :: visualização interativa (plotly)
  - rede_osc_publico_PR_2018.html      :: visualização interativa (plotly)
  - rede_bipartida_PR_2018.graphml     :: grafo anonimizado (CPF em hash)
  - rede_osc_publico_PR_2018.graphml   :: grafo da projeção
  - medidas_redes_exp2.csv             :: medidas por nó (degree, betweenness,
                                          setor_no, comunidade)
  - resumo_redes_exp2.csv              :: medidas globais (densidade,
                                          componentes, assortatividade por setor)
"""

from __future__ import annotations

from pathlib import Path

import argparse

import networkx as nx
import pandas as pd
import plotly.graph_objects as go

from src.data.redes import anonimizar_grafo, medidas_resumo, projetar_osc_publico

_PROJETO_RAIZ = Path(__file__).resolve().parents[2]
DADOS = _PROJETO_RAIZ / "dados"
OUTPUTS = _PROJETO_RAIZ / "outputs"

JOIN_CSV = DADOS / "join" / "vinculos_exp2_join_uf41.csv"
UF_PARANA = 41

SETORES_CORE = ["saude", "educacao", "assistencia_social", "outros"]
# Paleta fixa por setor (consistente entre as duas redes).
COR_SETOR = {
    "saude": "#1f77b4",
    "educacao": "#2ca02c",
    "assistencia_social": "#9467bd",
    "outros": "#7f7f7f",
}
COR_PESSOA = "#d62728"


# =========================================================================
# Carga e preparação
# =========================================================================


def carregar_join() -> pd.DataFrame:
    """Lê o join, descarta CPFs vazios e normaliza tipos para redes."""
    dtypes = {
        "cpf": str, "id_estab": str, "codemun": str,
        "razao_social": str, "tipo_empregador": str, "esfera": str,
        "setor_mog": str,
    }
    df = pd.read_csv(JOIN_CSV, dtype=dtypes, low_memory=False)
    df = df[df["cpf"].notna() & (df["cpf"] != "")].copy()
    df["id_estab"] = df["id_estab"].astype(str)
    return df


def atributos_estabelecimentos(df: pd.DataFrame) -> pd.DataFrame:
    """Um registro por id_estab com setor_no (atribuição híbrida) + metadados.

    setor_no é a cor setorial do nó na rede. Agregamos por id_estab tomando a
    moda dos atributos (são constantes por estabelecimento, exceto possíveis
    inconsistências) e aplicamos a regra híbrida sobre o residual.
    """
    def _mode(s: pd.Series) -> object:
        m = s.mode(dropna=True)
        return m.iloc[0] if not m.empty else None

    g = (
        df.groupby("id_estab", observed=True)
        .agg(
            razao_social=pd.NamedAgg(column="razao_social", aggfunc=_mode),
            tipo_empregador=pd.NamedAgg(column="tipo_empregador", aggfunc=_mode),
            esfera=pd.NamedAgg(column="esfera", aggfunc=_mode),
            setores=pd.NamedAgg(column="setor_mog", aggfunc=_mode),
            p_saude=pd.NamedAgg(column="p_saude", aggfunc="first"),
            p_educacao=pd.NamedAgg(column="p_educacao", aggfunc="first"),
            p_assist_social=pd.NamedAgg(column="p_assist_social", aggfunc="first"),
        )
        .reset_index()
    )

    cols_p = ["p_saude", "p_educacao", "p_assist_social"]
    g[cols_p] = g[cols_p].fillna(0.0)

    def _setor_no(row: pd.Series) -> str:
        s = row["setores"]
        if isinstance(s, str) and s in SETORES_CORE and s != "outros":
            return s
        # Residual: vetor de composição só faz sentido para público municipal
        # (Decisão A — prefeitura em bloco único).
        if row["tipo_empregador"] == "publico" and str(row["esfera"]) == "M":
            vals = {"saude": row["p_saude"], "educacao": row["p_educacao"],
                    "assistencia_social": row["p_assist_social"]}
            mx = max(vals.values())
            if mx <= 0:
                return "outros"
            # Desempate por ordem canônica (saude > educacao > assist_social).
            for k in ["saude", "educacao", "assistencia_social"]:
                if vals[k] == mx:
                    return k
            return "outros"
        return "outros"

    g["setor_no"] = g.apply(_setor_no, axis=1)
    return g[["id_estab", "razao_social", "tipo_empregador", "esfera", "setor_no"]]


def circuantes(df: pd.DataFrame) -> set:
    """Conjunto de CPFs com vínculo em OSC E em público (mesmo ano)."""
    is_osc = df["tipo_empregador"] == "osc"
    is_pub = df["tipo_empregador"] == "publico"
    g = (
        df.assign(is_osc=is_osc.astype("int8"), is_pub=is_pub.astype("int8"))
        .groupby("cpf", observed=True)
        .agg(osc=("is_osc", "max"), pub=("is_pub", "max"))
    )
    return set(g.index[(g["osc"] == 1) & (g["pub"] == 1)])


# =========================================================================
# Construção das redes
# =========================================================================


def construir_bipartida(
    df: pd.DataFrame, cpfs: set, attrs_estab: pd.DataFrame
) -> nx.Graph:
    """Bipartida Pessoa <-> Empregador (circulantes) com setor_no nos estabs.

    implementação local (não a de redes.py) para anexar setor_no e razao_social
    como atributos dos nós-empregador. CPFs já estão anonimizados no CSV.
    """
    mapa = attrs_estab.set_index("id_estab").to_dict("index")
    sub = df[df["cpf"].isin(cpfs) & df["tipo_empregador"].isin(["osc", "publico"])]
    G = nx.Graph()
    # Nós-pessoa
    for cpf in sub["cpf"].unique():
        G.add_node(cpf, bipartite="pessoa", tipo="pessoa")
    # Nós-empregador + arestas
    for row in sub.itertuples(index=False):
        estab = str(row.id_estab)
        if not G.has_node(estab):
            a = mapa.get(estab, {})
            G.add_node(
                estab,
                bipartite=str(row.tipo_empregador),
                tipo=str(row.tipo_empregador),
                razao_social=str(a.get("razao_social", "") or ""),
                esfera=str(a.get("esfera", "") or ""),
                setor_no=str(a.get("setor_no", "outros")),
            )
        cpf = row.cpf
        if G.has_edge(cpf, estab):
            G[cpf][estab]["weight"] += 1
        else:
            G.add_edge(cpf, estab, weight=1)
    return G


def medir_projecao(P: nx.Graph) -> tuple[pd.DataFrame, dict]:
    """Medidas por nó (degree, betweenness, comunidade) + globais da projeção.

    Betweenness aproximado (k=500) para PerformanceMovies; comunidades via
    Louvain. Assortatividade por setor_no (homofilia) é a métrica-chave do exp2.
    """
    nos = list(P.nodes())
    deg = dict(P.degree())
    # Betweenness com amostragem se a rede for grande.
    n = len(nos)
    bet = nx.betweenness_centrality(P, weight="weight", k=min(n, 500)) if n > 1 else {}
    coms = nx.community.louvain_communities(P, weight="weight", seed=42) if n > 1 else []
    com_map: dict[str, int] = {}
    for i, c in enumerate(coms):
        for no in c:
            com_map[no] = i

    rows = []
    for no in nos:
        d = P.nodes[no]
        rows.append({
            "no": no,
            "tipo": d.get("bipartite", ""),
            "razao_social": d.get("razao_social", ""),
            "esfera": d.get("esfera", ""),
            "setor_no": d.get("setor_no", "outros"),
            "degree": deg.get(no, 0),
            "betweenness": bet.get(no, 0.0),
            "comunidade": com_map.get(no, -1),
        })
    nos_df = pd.DataFrame(rows)

    # Globais + assortatividade por setor (homofilia).
    resumo = medidas_resumo(P)
    try:
        resumo["assortatividade_setor"] = nx.attribute_assortativity_coefficient(P, "setor_no")
    except Exception:
        resumo["assortatividade_setor"] = float("nan")
    resumo["n_comunidades"] = len(coms)
    return nos_df, resumo


# =========================================================================
# Visualização plotly
# =========================================================================


def _edge_trace(G: nx.Graph, pos: dict, cor: str = "rgba(150,150,150,0.18)") -> go.Scatter:
    """Trace único de arestas com separadores None (performance para muitos edges)."""
    ex, ey = [], []
    for u, v in G.edges():
        x0, y0 = pos[u]
        x1, y1 = pos[v]
        ex += [x0, x1, None]
        ey += [y0, y1, None]
    return go.Scatter(
        x=ex, y=ey, mode="lines",
        line=dict(width=0.4, color=cor),
        hoverinfo="none", showlegend=False,
    )


def _node_trace(G: nx.Graph, pos: dict, nos_df: pd.DataFrame, titulo: str) -> go.Scatter:
    """Trace de nós coloridos por setor_no, tamanho por degree, hover rico."""
    nos = list(G.nodes())
    xs = [pos[n][0] for n in nos]
    ys = [pos[n][1] for n in nos]
    setor = [str(G.nodes[n].get("setor_no", "pessoa") if G.nodes[n].get("bipartite") != "pessoa" else "pessoa") for n in nos]
    tipo = [str(G.nodes[n].get("tipo", G.nodes[n].get("bipartite", ""))) for n in nos]
    razao = [str(G.nodes[n].get("razao_social", "") or "") for n in nos]
    # nos_df traz degree/betweenness/comunidade da projeção; para a bipartida
    # (nos_df vazio) fazemos fallback ao degree do próprio grafo.
    deg_map = nos_df.set_index("no")["degree"].to_dict() if not nos_df.empty else {}
    bet = nos_df.set_index("no")["betweenness"].to_dict() if not nos_df.empty else {}
    com = nos_df.set_index("no")["comunidade"].to_dict() if not nos_df.empty else {}
    deg_g = dict(G.degree()) if nos_df.empty else {}

    def _deg(n: object) -> int:
        if n in deg_map:
            return int(deg_map[n])
        return int(deg_g.get(n, 1))

    cor = []
    for s in setor:
        if s == "pessoa":
            cor.append(COR_PESSOA)
        else:
            cor.append(COR_SETOR.get(s, COR_SETOR["outros"]))
    tam = [6 + min(_deg(n), 60) * 0.8 for n in nos]

    hover = [
        f"<b>{razao[i][:40] if razao[i] else ('Pessoa ' + str(nos[i])[:10])}</b><br>"
        f"Tipo: {tipo[i]}<br>Setor: {setor[i]}<br>Degree: {_deg(nos[i])}<br>"
        f"Betweenness: {bet.get(nos[i],0):.4f}<br>Comunidade: {com.get(nos[i],-1)}"
        for i in range(len(nos))
    ]

    return go.Scatter(
        x=xs, y=ys, mode="markers",
        marker=dict(size=tam, color=cor, line=dict(width=0.3, color="white"),
                    opacity=0.85),
        text=hover, hoverinfo="text", hovertemplate="%{text}<extra></extra>",
        showlegend=False, name=titulo,
    )


def _legenda_setor() -> list[go.Scatter]:
    """Traces invisíveis só para montar a legenda por setor."""
    traces = []
    def _add(nome, cor):
        traces.append(go.Scatter(
            x=[None], y=[None], mode="markers",
            marker=dict(size=10, color=cor),
            legendgroup=nome, showlegend=True, name=nome,
        ))
    _add("Pessoa", COR_PESSOA)
    for s in SETORES_CORE:
        _add(s, COR_SETOR[s])
    return traces


def _layout(G: nx.Graph, kind: str, seed: int = 42) -> dict:
    """Calcula posições dos nós.

    - 'spring'      : force-directed (projeção, ~2k nós). Requer scipy.
    - 'bipartite'   : duas colunas (pessoas | estabelecimentos), instantâneo e
                      semântico para a bipartida (evita spring em 14k nós).
    """
    if kind == "spring":
        return nx.spring_layout(G, seed=seed, k=0.5, iterations=50)
    if kind == "bipartite":
        pessoas = {n for n, d in G.nodes(data=True) if d.get("bipartite") == "pessoa"}
        return nx.bipartite_layout(G, pessoas, align="vertical")
    return nx.random_layout(G, seed=seed)


def plotar_html(
    G: nx.Graph, nos_df: pd.DataFrame, arquivo: Path, titulo: str,
    layout: str = "spring", usar_maior_componente: bool = True, seed: int = 42,
) -> None:
    """Renderiza o grafo em HTML interativo (plotly)."""
    H = G
    if usar_maior_componente and G.number_of_nodes() > 0:
        cc = max(nx.connected_components(G), key=len)
        H = G.subgraph(cc).copy()
        # nos_df alinha-se ao subgrafo (quando aplicável — bipartida passa vazio)
        if "no" in nos_df.columns:
            nos_df = nos_df[nos_df["no"].isin(cc)].copy()

    print(f"    layout {layout} ({H.number_of_nodes()} nós)...")
    pos = _layout(H, layout, seed=seed)

    fig = go.Figure()
    fig.add_trace(_edge_trace(H, pos))
    fig.add_trace(_node_trace(H, pos, nos_df, titulo))
    for t in _legenda_setor():
        fig.add_trace(t)

    fig.update_layout(
        title=dict(text=titulo, font=dict(size=14)),
        showlegend=True,
        legend=dict(itemsizing="constant", bgcolor="rgba(0,0,0,0)"),
        hovermode="closest",
        margin=dict(b=20, l=5, r=5, t=50),
        xaxis=dict(visible=False), yaxis=dict(visible=False),
        plot_bgcolor="white",
        annotations=[dict(
            text=f"{H.number_of_nodes()} nós · {H.number_of_edges()} arestas (maior componente)",
            showarrow=False, xref="paper", yref="paper", x=0.01, y=0.01,
        )],
    )
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    fig.write_html(str(arquivo), include_plotlyjs="cdn")
    print(f"    HTML: {arquivo}")


# =========================================================================
# Orquestração
# =========================================================================


def salvar_csv(df: pd.DataFrame, caminho: Path) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(caminho, index=False, encoding="utf-8")
    return caminho


def executar() -> dict[str, Path]:
    """Executa todos os estágios e grava as saídas em outputs/."""
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}

    print("[1/6] Carregando join...")
    df = carregar_join()
    print(f"  vínculos (com cpf): {len(df):,}")

    print("[2/6] Atribuindo setor híbrido por estabelecimento...")
    attrs = atributos_estabelecimentos(df)
    print("  distribuição setor_no (estabelecimentos):")
    print(attrs["setor_no"].value_counts().to_string())

    print("[3/6] Identificando pessoas em circulação (OSC+público)...")
    cpfs = circuantes(df)
    print(f"  circulantes: {len(cpfs):,}")

    print("[4/6] Construindo bipartida Pessoa<->Empregador...")
    G_bip = construir_bipartida(df, cpfs, attrs)
    print(f"  bipartida: {G_bip.number_of_nodes()} nós, {G_bip.number_of_edges()} arestas")

    print("[5/6] Projetando OSC<->Órgão Público e medindo...")
    P_op = projetar_osc_publico(G_bip)
    # projetar_osc_publico (redes.py) descarta atributos dos nós além de
    # 'bipartite'. Reanexamos setor_no/razao_social/esfera/tipo a partir da
    # bipartida — necessários para colorir por setor e medir assortatividade.
    for no, d in P_op.nodes(data=True):
        if G_bip.has_node(no):
            src = G_bip.nodes[no]
            d["setor_no"] = src.get("setor_no", "outros")
            d["razao_social"] = src.get("razao_social", "")
            d["esfera"] = src.get("esfera", "")
            d["tipo"] = src.get("tipo", d.get("bipartite", ""))
    print(f"  projeção: {P_op.number_of_nodes()} nós, {P_op.number_of_edges()} arestas")
    nos_df, resumo = medir_projecao(P_op)
    out["medidas_nos"] = salvar_csv(nos_df, OUTPUTS / "medidas_redes_exp2.csv")
    out["resumo"] = salvar_csv(
        pd.DataFrame([resumo]), OUTPUTS / "resumo_redes_exp2.csv"
    )
    print("  resumo global:")
    for k in ["nos", "arestas", "componentes", "maior_componente", "densidade",
              "grau_medio", "grau_max", "assortatividade_setor", "n_comunidades"]:
        if k in resumo:
            v = resumo[k]
            print(f"    {k}: {v:.4f}" if isinstance(v, float) else f"    {k}: {v}")

    print("[6/6] Visualizando e exportando...")
    plotar_html(
        G_bip, pd.DataFrame(),
        OUTPUTS / "rede_bipartida_PR_2018.html",
        "Bipartida Pessoa↔Empregador (circulantes OSC↔público) — PR 2018",
        layout="bipartite",
        usar_maior_componente=True,
    )
    plotar_html(
        P_op, nos_df,
        OUTPUTS / "rede_osc_publico_PR_2018.html",
        "Projeção OSC↔Órgão Público (pessoas compartilhadas) — PR 2018",
        layout="spring",
        usar_maior_componente=True,
    )
    nx.write_graphml(anonimizar_grafo(G_bip), OUTPUTS / "rede_bipartida_PR_2018.graphml")
    nx.write_graphml(P_op, OUTPUTS / "rede_osc_publico_PR_2018.graphml")
    out["bipartida_html"] = OUTPUTS / "rede_bipartida_PR_2018.html"
    out["bipartida_graphml"] = OUTPUTS / "rede_bipartida_PR_2018.graphml"
    out["projecao_html"] = OUTPUTS / "rede_osc_publico_PR_2018.html"
    out["projecao_graphml"] = OUTPUTS / "rede_osc_publico_PR_2018.graphml"
    print("  graphml (anonimizado) exportados.")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.parse_args()
    arquivos = executar()
    print("\nSaídas:")
    for nome, caminho in arquivos.items():
        print(f"  {nome:20} -> {caminho}")

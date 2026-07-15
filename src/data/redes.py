"""Construção de redes socioestatais a partir dos vínculos classificados.

Redes produzidas (recorte: pessoas em circulação OSC<->público):
- Bipartida pessoa <-> empregador (OSC e órgão público)
- Projeção OSC <-> OSC (copresença de pessoas)
- Projeção OSC <-> órgão público (copresença de pessoas)

Identificadores individuais (CPF) são anonimizados via hash antes de qualquer
exportação, conforme política do projeto (README): identificadores individuais
não são armazenados no repositório.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import networkx as nx
import pandas as pd

_PROJETO_RAIZ = Path(__file__).resolve().parents[2]
OUTPUTS = _PROJETO_RAIZ / "outputs"


def cpfs_circulacao(df: pd.DataFrame) -> set:
    """Conjunto de CPFs com vínculo em OSC E em público (mesmo ano)."""
    is_osc = df["tipo_empregador"] == "osc"
    is_pub = df["tipo_empregador"] == "publico"
    g = df.assign(
        is_osc=is_osc.astype("int8"), is_pub=is_pub.astype("int8")
    ).groupby("cpf").agg(osc=("is_osc", "max"), pub=("is_pub", "max"))
    mask = (g["osc"] == 1) & (g["pub"] == 1)
    return set(g[mask].index)


def construir_bipartida(df: pd.DataFrame, cpfs: set) -> nx.Graph:
    """Grafo bipartido: pessoas em circulação <-> suas OSCs e órgãos públicos."""
    subset = df[df["cpf"].isin(cpfs) & df["tipo_empregador"].isin(["osc", "publico"])]
    G = nx.Graph()
    for _, row in subset.iterrows():
        cpf = row["cpf"]
        estab = str(row["id_estab"])
        tipo = str(row["tipo_empregador"])
        if not G.has_node(cpf):
            G.add_node(cpf, bipartite="pessoa")
        if not G.has_node(estab):
            G.add_node(
                estab,
                bipartite=tipo,
                esfera=str(row.get("esfera", "")),
                poder=str(row.get("poder", "")),
            )
        if G.has_edge(cpf, estab):
            G[cpf][estab]["weight"] += 1
        else:
            G.add_edge(cpf, estab, weight=1)
    return G


def projetar_osc_osc(G: nx.Graph) -> nx.Graph:
    """Projeção OSC <-> OSC por copresença de pessoas (peso = pessoas compartilhadas)."""
    osc_nodes = {n for n, d in G.nodes(data=True) if d.get("bipartite") == "osc"}
    pessoas = {n for n, d in G.nodes(data=True) if d.get("bipartite") == "pessoa"}
    P = nx.Graph()
    P.add_nodes_from(osc_nodes, bipartite="osc")
    for p in pessoas:
        vizinhos = [n for n in G.neighbors(p) if n in osc_nodes]
        for i in range(len(vizinhos)):
            for j in range(i + 1, len(vizinhos)):
                a, b = vizinhos[i], vizinhos[j]
                if P.has_edge(a, b):
                    P[a][b]["weight"] += 1
                else:
                    P.add_edge(a, b, weight=1)
    return P


def projetar_osc_publico(G: nx.Graph) -> nx.Graph:
    """Projeção bipartida OSC <-> órgão público por copresença de pessoas."""
    osc_nodes = {n for n, d in G.nodes(data=True) if d.get("bipartite") == "osc"}
    pub_nodes = {n for n, d in G.nodes(data=True) if d.get("bipartite") == "publico"}
    pessoas = {n for n, d in G.nodes(data=True) if d.get("bipartite") == "pessoa"}
    P = nx.Graph()
    P.add_nodes_from(osc_nodes, bipartite="osc")
    P.add_nodes_from(pub_nodes, bipartite="publico")
    for p in pessoas:
        viz_osc = [n for n in G.neighbors(p) if n in osc_nodes]
        viz_pub = [n for n in G.neighbors(p) if n in pub_nodes]
        for a in viz_osc:
            for b in viz_pub:
                if P.has_edge(a, b):
                    P[a][b]["weight"] += 1
                else:
                    P.add_edge(a, b, weight=1)
    return P


def anonimizar_grafo(G: nx.Graph) -> nx.Graph:
    """Copia o grafo substituindo CPFs por hashes (para exportação segura)."""
    H = nx.Graph()
    for n, d in G.nodes(data=True):
        if d.get("bipartite") == "pessoa":
            nid = hashlib.sha256(str(n).encode()).hexdigest()[:16]
            H.add_node(nid, **d)
        else:
            H.add_node(n, **d)
    for u, v, d in G.edges(data=True):
        nu = hashlib.sha256(str(u).encode()).hexdigest()[:16] if G.nodes[u].get("bipartite") == "pessoa" else u
        nv = hashlib.sha256(str(v).encode()).hexdigest()[:16] if G.nodes[v].get("bipartite") == "pessoa" else v
        H.add_edge(nu, nv, **d)
    return H


def medidas_resumo(G: nx.Graph) -> dict:
    """Medidas estruturais básicas de um grafo."""
    componentes = list(nx.connected_components(G))
    maiores = sorted(componentes, key=len, reverse=True)
    graus = dict(G.degree())
    return {
        "nos": G.number_of_nodes(),
        "arestas": G.number_of_edges(),
        "componentes": len(componentes),
        "maior_componente": len(maiores[0]) if maiores else 0,
        "densidade": nx.density(G),
        "grau_medio": sum(graus.values()) / max(len(graus), 1),
        "grau_max": max(graus.values()) if graus else 0,
    }


def top_nos_centralidade(G: nx.Graph, metrica: str = "degree", k: int = 10) -> pd.DataFrame:
    """Top-k nós por centralidade (degree ou betweenness)."""
    if metrica == "degree":
        cent = dict(G.degree())
    elif metrica == "betweenness":
        cent = nx.betweenness_centrality(G, weight="weight")
    else:
        raise ValueError(f"Métrica desconhecida: {metrica}")
    df = pd.DataFrame(cent.items(), columns=["no", "centralidade"]).sort_values(
        "centralidade", ascending=False
    ).head(k)
    df["bipartite"] = df["no"].map(lambda n: G.nodes[n].get("bipartite", ""))
    return df.reset_index(drop=True)

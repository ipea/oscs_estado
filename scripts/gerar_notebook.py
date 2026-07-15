"""Gera o notebook notebooks/experimento_inicial.ipynb (sem outputs)."""
from pathlib import Path

import nbformat as nbf

PROJETO = Path(__file__).resolve().parents[1]
nb = nbf.v4.new_notebook()
cells = []


def md(text):
    cells.append(nbf.v4.new_markdown_cell(text))


def code(src):
    cells.append(nbf.v4.new_code_cell(src))


md("""# Experimento Inicial — Conexões entre OSCs e o Estado (DF, 2018)

**Projeto**: Conexões entre as Organizações da Sociedade Civil e o Estado — Ipea

**Objetivo do experimento**: identificar, na RAIS 2018 para o Distrito Federal, pessoas
com vínculo simultâneo em **OSCs** e em **organizações públicas**, produzindo um recorte
descritivo e um esboço de rede socioestatal (prova de conceito do pipeline).

**Recorte**: ano 2018 · UF = DF (código IBGE 53) · fontes = RAIS (`vinculos_v6`) +
lista de OSCs (`mapa_osc.tb_osc_2026`) + identificação de públicos (`rfb.tb_ipea_rfb_publicos`).

**Estratégia (MVP single-source)**: classificam-se os empregadores da RAIS em
`publico` / `osc` / `outro_privado` por junção com as tabelas de referência
(sempre no banco, agregando estabelecimentos antes de cruzar com vínculos para
aproveitar índices). A circulação é definida como a copresença, no mesmo ano, de
uma mesma pessoa em ≥1 OSC e ≥1 órgão público.

> **Atenção — dados sensíveis**: a coluna `cpf` contém identificadores individuais.
> Conforme o README do projeto, identificadores individuais não são armazenados no
> repositório. Os CPFs são usados apenas em memória para identificar circulação e
> são **anonimizados via hash** antes de qualquer exportação de rede (GraphML).""")

md("""## Etapa 0 — Configuração e acesso seguro

Credenciais carregadas de `.env` (gitignored). O módulo `src.data.db` encapsula a
conexão com o PostgreSQL do Atlas (`psql10-df` / `rais_2019`).""")

code("""import sys
from pathlib import Path

# Localizar a raiz do projeto (onde está pyproject.toml) — funciona independente do cwd
_raiz = Path.cwd()
while _raiz != _raiz.parent and not (_raiz / "pyproject.toml").exists():
    _raiz = _raiz.parent
sys.path.insert(0, str(_raiz))

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import networkx as nx

from src.data.db import list_schemas, list_tables, describe_table, query, get_connection
from src.data.extracao import extrair_vinculos, buscar_nomes_estabelecimentos, OUTPUTS
from src.data.redes import (
    cpfs_circulacao, construir_bipartida, projetar_osc_osc,
    projetar_osc_publico, medidas_resumo, top_nos_centralidade, anonimizar_grafo,
)

pd.set_option("display.width", 200)
pd.set_option("display.max_colwidth", 50)
plt.rcParams["figure.figsize"] = (10, 5)
OUTPUTS.mkdir(parents=True, exist_ok=True)

ANO, UF_IPEA = 2018, 53  # DF
print(f"Experimento: RAIS {ANO} · UF={UF_IPEA} (DF)")
print(f"Raiz do projeto: {_raiz}")""")

md("""## Etapa 1 — Prospecção do banco

Introspecção via `information_schema` para descrever as tabelas-chave e confirmar
as chaves de junção.

**Schemas relevantes encontrados**:
- `vinculos_v6` — vínculos (CPF) da RAIS por ano (`tb_vinculos_{ano}`)
- `rfb` — `tb_ipea_rfb_publicos` identifica estabelecimentos públicos (com `esfera`, `poder`)
- `mapa_osc` — `tb_osc_2026` (~1,1 mi de OSCs; 946 mil ativas)
- `ibge` — `dicionario_natureza_juridica`
- `estabelecimentos` — `tb_estabelecimentos_{ano}` (nomes dos empregadores)
- `public` — `tb_cbo` (dicionário de ocupações)

**Chaves de junção** (todas varchar 14 com zeros à esquerda):
- `vinculos_v6.tb_vinculos_2018.id_estab`
- `rfb.tb_ipea_rfb_publicos.cnpj_texto`
- `mapa_osc.tb_osc_2026.cnpj_completo`""")

code("""# Schemas disponíveis no banco rais_2019
schemas = list_schemas()
print(f"{len(schemas)} schemas:")
print(schemas.to_string(index=False))""")

code("""# Descrição das colunas-chave
print("=== mapa_osc.tb_osc_2026 ===")
print(describe_table("mapa_osc", "tb_osc_2026").to_string(index=False))
print("\\n=== rfb.tb_ipea_rfb_publicos (relevantes) ===")
print(describe_table("rfb", "tb_ipea_rfb_publicos").to_string(index=False))""")

code("""# Valores de esfera (nível federativo) e poder em rfb
print(query(\"\"\"
SELECT esfera, poder, count(*) AS n_estab
FROM rfb.tb_ipea_rfb_publicos
GROUP BY esfera, poder
ORDER BY n_estab DESC
\"\"\").to_string(index=False))""")

code("""# Contagem de OSCs (ativa vs. total) e amostra
print(query("SELECT count(*) AS total, count(*) FILTER (WHERE bo_osc_ativa) AS ativas FROM mapa_osc.tb_osc_2026"))
print(query("SELECT * FROM mapa_osc.tb_osc_2026 LIMIT 4").to_string(index=False))""")

code("""# Cobertura dos joins em DF 2018: quantos estabelecimentos casam com público/OSC
print(query(\"\"\"
WITH df_estab AS (
  SELECT DISTINCT id_estab FROM vinculos_v6.tb_vinculos_2018 WHERE uf_ipea = 53
)
SELECT count(*) AS total_estab,
       count(*) FILTER (WHERE r.cnpj_texto IS NOT NULL) AS estab_publico,
       count(*) FILTER (WHERE o.cnpj_completo IS NOT NULL) AS estab_osc,
       count(*) FILTER (WHERE r.cnpj_texto IS NULL AND o.cnpj_completo IS NULL) AS estab_outro
FROM df_estab e
LEFT JOIN rfb.tb_ipea_rfb_publicos r ON r.cnpj_texto = e.id_estab
LEFT JOIN mapa_osc.tb_osc_2026 o ON o.cnpj_completo = e.id_estab
\"\"\").to_string(index=False))""")

md("""## Etapa 2–3 — Classificação e extração controlada

Classificação por prioridade: `publico` > `osc` > `outro_privado`. A query agrega
primeiro os estabelecimentos de DF 2018 (63.730), classifica-os, e só então junta
aos vínculos via índice em `id_estab` — evita o join direto na tabela de OSCs
(sem índice). Resultado é cacheado em parquet (`outputs/`, gitignored).""")

code("""%%time
df = extrair_vinculos(ano=ANO, uf_ipea=UF_IPEA, usar_cache=True)
print(f"Shape: {df.shape}")
print(f"Memória: {df.memory_usage(deep=True).sum()/1e6:.1f} MB")
# exibe estrutura sem expor CPF (dado sensível)
df.drop(columns='cpf').head()""")

code("""# Distribuição por tipo de empregador
print(df['tipo_empregador'].value_counts().to_string())""")

md("""## Etapa 4 — Análise descritiva e circulação

**Circulação** = pessoas com vínculo em OSC **e** em público no mesmo ano (2018).""")

code("""# T1 — Vínculos, pessoas e estabelecimentos por tipo de empregador
resumo = df.groupby('tipo_empregador', observed=True).agg(
    vinculos=('cpf', 'size'),
    pessoas=('cpf', 'nunique'),
    estabelecimentos=('id_estab', 'nunique'),
    rem_media=('rem_ipea', 'mean'),
    rem_mediana=('rem_ipea', 'median'),
).round(2)
resumo""")

code("""# T1 — gráfico de barras: vínculos e pessoas por tipo
fig, ax = plt.subplots(1, 2, figsize=(12, 4))
resumo[['vinculos', 'pessoas']].plot.bar(ax=ax[0], rot=0)
ax[0].set_title('Vínculos e pessoas por tipo de empregador (DF 2018)')
ax[0].set_ylabel('Total')
resumo[['estabelecimentos']].plot.bar(ax=ax[1], rot=0, color=['#2ca02c'])
ax[1].set_title('Estabelecimentos por tipo')
plt.tight_layout(); plt.show()""")

code("""# T2 — Circulação (vetorizado: indicadores + groupby max)
is_osc = (df['tipo_empregador'] == 'osc')
is_pub = (df['tipo_empregador'] == 'publico')
g = df.assign(is_osc=is_osc.astype('int8'), is_pub=is_pub.astype('int8')) \\
     .groupby('cpf').agg(osc=('is_osc', 'max'), pub=('is_pub', 'max'))
circ = (g['osc'] == 1) & (g['pub'] == 1)
print(f"Pessoas em OSC:                   {(g['osc']==1).sum():>10,}")
print(f"Pessoas em público:               {(g['pub']==1).sum():>10,}")
print(f"Pessoas em OSC E público (circ.): {circ.sum():>10,}")
print(f"Pessoas em OSC e/ou público:      {((g['osc']==1)|(g['pub']==1)).sum():>10,}")
print(f"Taxa de circulação / (OSC∪público): {circ.sum()/((g['osc']==1)|(g['pub']==1)).sum()*100:.2f}%")
cpfs_circ = set(g[circ].index)""")

code("""# T3 — OSCs e órgãos com pessoas em circulação
df_osc = df[df['tipo_empregador'] == 'osc']
df_pub = df[df['tipo_empregador'] == 'publico']
osc_circ = df_osc[df_osc['cpf'].isin(cpfs_circ)]
pub_circ = df_pub[df_pub['cpf'].isin(cpfs_circ)]
print(f"OSCs com ≥1 pessoa em circulação: {osc_circ['id_estab'].nunique():,}"
      f" / {df_osc['id_estab'].nunique():,}"
      f" ({osc_circ['id_estab'].nunique()/df_osc['id_estab'].nunique()*100:.1f}%)")
print(f"Órgãos com ≥1 pessoa em circulação: {pub_circ['id_estab'].nunique():,}"
      f" / {df_pub['id_estab'].nunique():,}"
      f" ({pub_circ['id_estab'].nunique()/df_pub['id_estab'].nunique()*100:.1f}%)")""")

code("""# T5 — Vínculos públicos das pessoas em circulação, por esfera x poder
tab_ep = pub_circ.groupby(['esfera', 'poder'], observed=True).agg(
    vinculos=('cpf', 'size'), pessoas=('cpf', 'nunique'), orgaos=('id_estab', 'nunique')
)
tab_ep""")

code("""# T6 — Top 15 CBOs das pessoas em circulação (com descrição)
top_cbo_pub = pub_circ['cbo2002'].value_counts().head(15).reset_index()
top_cbo_pub.columns = ['cbo2002', 'n_publico']
top_cbo_pub = top_cbo_pub.merge(
    query("SELECT cbo2002, descricao_cbo2002 FROM public.tb_cbo"), on='cbo2002', how='left'
)
top_cbo_pub""")

code("""# T6b — Top 15 CBOs no lado OSC
top_cbo_osc = osc_circ['cbo2002'].value_counts().head(15).reset_index()
top_cbo_osc.columns = ['cbo2002', 'n_osc']
top_cbo_osc = top_cbo_osc.merge(
    query("SELECT cbo2002, descricao_cbo2002 FROM public.tb_cbo"), on='cbo2002', how='left'
)
top_cbo_osc""")

code("""# T7 — Perfil socio-demográfico das pessoas em circulação
perfil = df[df['cpf'].isin(cpfs_circ)].drop_duplicates('cpf')
print(f"Pessoas em circulação: {len(perfil):,}")
print("\\nGênero (1=M, 2=F):")
print(perfil['genero'].value_counts().sort_index().to_string())
print("\\nRaça/cor (2=Branca, 4=Preta, 6=Amarela, 8=Parda, 9=Ignorado):")
print(perfil['raca_cor'].value_counts().sort_index().to_string())""")

md("""## Etapa 5 — Redes socioestatais

Construção de três redes a partir das pessoas em circulação:
1. **Bipartida** pessoa ↔ empregador (OSCs e órgãos públicos)
2. **Projeção OSC–OSC** (copresença de pessoas)
3. **Projeção OSC–Órgão público** (copresença de pessoas)

Os CPFs são anonimizados via hash antes de qualquer exportação.""")

code("""# Construção das redes
G = construir_bipartida(df, cpfs_circ)
P_osc = projetar_osc_osc(G)
P_op = projetar_osc_publico(G)

print("Bipartida:", G.number_of_nodes(), "nós,", G.number_of_edges(), "arestas")
print("  nós por tipo:", pd.Series(dict(G.nodes(data='bipartite'))).value_counts().to_dict())
print("OSC-OSC:", P_osc.number_of_nodes(), "nós,", P_osc.number_of_edges(), "arestas")
print("OSC-Público:", P_op.number_of_nodes(), "nós,", P_op.number_of_edges(), "arestas")""")

code("""# Medidas estruturais
for nome, Gx in [("Bipartida", G), ("OSC-OSC", P_osc), ("OSC-Público", P_op)]:
    m = medidas_resumo(Gx)
    print(f"\\n=== {nome} ===")
    for k, v in m.items():
        print(f"  {k}: {v:.4f}" if isinstance(v, float) else f"  {k}: {v}")""")

code("""# Top nós por centralidade (grau e intermediação) na projeção OSC-Público
top_deg = top_nos_centralidade(P_op, 'degree', 10)
top_bt = top_nos_centralidade(P_op, 'betweenness', 10)

# buscar nomes
ids = list(set(top_deg['no']) | set(top_bt['no']))
nomes = buscar_nomes_estabelecimentos(ids)
for t in (top_deg, top_bt):
    t['nome'] = t['no'].map(nomes).fillna('')

print("=== Top 10 por GRAU ===")
print(top_deg.to_string(index=False))
print("\\n=== Top 10 por INTERMEDIAÇÃO (betweenness) ===")
print(top_bt.to_string(index=False))""")

code("""# Visualização: maior componente da projeção OSC-Público
maior_cc = max(nx.connected_components(P_op), key=len)
sub = P_op.subgraph(maior_cc).copy()

pos = nx.spring_layout(sub, seed=42, k=0.5)
osc_n = [n for n in sub if sub.nodes[n].get('bipartite') == 'osc']
pub_n = [n for n in sub if sub.nodes[n].get('bipartite') == 'publico']

plt.figure(figsize=(13, 9))
nx.draw_networkx_nodes(sub, pos, nodelist=osc_n, node_color='#1f77b4', node_size=40, label='OSC')
nx.draw_networkx_nodes(sub, pos, nodelist=pub_n, node_color='#d62728', node_size=80, label='Público')
pesos = [sub[u][v]['weight'] for u, v in sub.edges()]
nx.draw_networkx_edges(sub, pos, width=[0.3 + w * 0.3 for w in pesos], alpha=0.3)

# rotular os hubs (top 5 por grau)
hubs = dict(sub.degree())
top5 = sorted(hubs, key=hubs.get, reverse=True)[:5]
labels = {n: (nomes.get(n, n)[:25]) for n in top5}
nx.draw_networkx_labels(sub, pos, labels, font_size=7)
plt.legend(scatterpoints=1)
plt.title(f'Projeção OSC–Órgão Público (maior componente: {len(sub)} nós) — DF 2018')
plt.axis('off')
plt.tight_layout()
plt.savefig(OUTPUTS / 'rede_osc_publico_DF_2018.png', dpi=150, bbox_inches='tight')
plt.show()""")

code("""# Visualização: projeção OSC-OSC (maior componente)
maior_cc_osc = max(nx.connected_components(P_osc), key=len)
sub_osc = P_osc.subgraph(maior_cc_osc).copy()
pos_osc = nx.spring_layout(sub_osc, seed=42, k=0.8)

plt.figure(figsize=(10, 8))
graus = dict(sub_osc.degree())
nx.draw_networkx_nodes(sub_osc, pos_osc, node_size=[v*120+50 for v in graus.values()],
                       node_color='#1f77b4')
pesos_o = [sub_osc[u][v]['weight'] for u, v in sub_osc.edges()]
nx.draw_networkx_edges(sub_osc, pos_osc, width=[0.5+w*0.5 for w in pesos_o], alpha=0.4)
hubs_o = sorted(graus, key=graus.get, reverse=True)[:5]
labels_o = {n: nomes.get(n, n)[:18] for n in hubs_o}
nx.draw_networkx_labels(sub_osc, pos_osc, labels_o, font_size=7)
plt.title(f'Projeção OSC–OSC por copresença de pessoas (maior componente: {len(sub_osc)} OSCs) — DF 2018')
plt.axis('off'); plt.tight_layout()
plt.savefig(OUTPUTS / 'rede_osc_osc_DF_2018.png', dpi=150, bbox_inches='tight')
plt.show()""")

code("""# Exportação segura da rede (CPFs anonimizados) — GraphML em outputs/
nx.write_graphml(anonimizar_grafo(G), OUTPUTS / 'rede_bipartida_DF_2018.graphml')
nx.write_graphml(P_op, OUTPUTS / 'rede_osc_publico_DF_2018.graphml')
nx.write_graphml(P_osc, OUTPUTS / 'rede_osc_osc_DF_2018.graphml')
print("Redes exportadas (graphml) em outputs/ — CPFs anonimizados na bipartida.")""")

md("""## Etapa 6 — Síntese e próximos passos

### Principais achados (DF · RAIS 2018)

- **População**: 1.563.592 vínculos em 63.730 estabelecimentos — 257 públicos,
  2.211 OSCs e 61.262 outros privados.
- **Circulação**: 2.535 pessoas (0,50% do conjunto OSC∪público) com vínculo
  simultâneo em OSC e em órgão público em 2018.
- **Alcance**: 337 OSCs (15,2%) e 171 órgãos (66,5%) participam dessa circulação.
- **Setores dominantes**: educação e saúde — professores e profissionais de saúde
  que transitam entre OSCs (escolas/universidades privadas sem fins lucrativos,
  hospitais) e o setor público.
- **Hubs estatais**: a **Secretaria de Estado de Educação do DF** é o nó de maior
  grau (187) e intermediação (0,38), seguida das secretarias de Trabalho/
  Desenvolvimento Social e de Políticas para Crianças e Adolescentes, do Comando
  do Exército e da Câmara dos Deputados.
- **Hubs da sociedade civil**: instituições de ensino (CEUB, União Pioneira, União
  Brasileira de Educação Católica, ASSOBES, SOEBRAS) e o Instituto do Câncer
  Infantil.
- **Estrutura**: a projeção OSC–Público é pouco densa (0,009) mas quase toda
  conectada (maior componente = 492 nós); a projeção OSC–OSC é fragmentada
  (259 componentes, maior = 34 OSCs) — as pessoas circulam mais entre OSC e
  Estado do que entre OSCs.

### Limitações do MVP
- Recorte de um único ano (2018) e uma UF (DF); sem dimensão temporal.
- `raca_cor` com 57% de "ignorado" entre as pessoas em circulação (a imputação
  do Atlas cobre apenas o setor público — ver Guia, seção 5.4).
- Fonte única (RAIS); não captura vínculos não-formais nem filiação partidária.
- Nomes de OSCs obtidos via RAIS (raiz do CNPJ); podem estar ausentes para alguns.

### Próximas iterações (fora do escopo deste experimento)
- Incorporar **Siape** (`siape_bd_rais_2019`) e **TSE** (`filiados`) para captar
  burocracias federais e filiação/diretórios partidários.
- Expandir para **multi-ano** e construir redes temporais / multicamada.
- Cruzar com o **Mapa das OSCs** (áreas de atuação, certificações, parcerias).
- Modelagem: centralidade, comunidades, brokerage e análise longitudinal.""")

nb["cells"] = cells
nb["metadata"] = {
    "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
    "language_info": {"name": "python", "version": "3.12"},
}
out = PROJETO / "notebooks" / "experimento_inicial.ipynb"
out.parent.mkdir(parents=True, exist_ok=True)
nbf.write(nb, out)
print(f"Notebook gerado: {out}  ({len(cells)} células)")

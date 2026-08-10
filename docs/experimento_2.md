# Experimento 2 — Trânsito de profissionais entre OSCs e setor público (Paraná, 2018)

Mapear a movimentação de profissionais (atores) entre Organizações da Sociedade
Civil (OSCs) e o setor público, verificando se as pessoas transitam apenas dentro
da sua área de atuação (ex.: saúde→saúde, *homofilia*) ou entre áreas distintas
(ex.: educação→assistência social), e como isso impacta a relação Estado/terceiro
setor.

> Documentação do processamento efetivamente implementado. O fluxo é executável e
> reprodutível pelos scripts em `src/data/`: `extracao_exp2.py` → `join_exp2.py` →
> `visualizacao_exp2.py`.

---

## 1. Contexto metodológico

### 1.1 O problema
Para mapear o trânsito é preciso saber a qual setor (saúde, educação, etc.) cada
órgão público pertence. Há um obstáculo metodológico: **municípios pequenos possuem
um único CNPJ para todas as secretarias**. Se a prefeitura inteira receber um
rótulo único, é impossível distinguir se um profissional trabalha no posto de
saúde ou na escola municipal, e tratar a prefeitura como "bloco único" distorce
comparações com cidades maiores (multi-CNPJ).

### 1.2 Decisões estratégicas (originais)
- **A. Vetor de composição em vez de rótulo único** — em vez de classificar a
  prefeitura como "Saúde" ou "Administração", atribui-se uma **proporção** de cada
  setor (ex.: 40% saúde, 35% educação, 25% assistência social). As proporções vêm
  de bases oficiais locais: **CNES** (saúde), **Censo Escolar** (educação) e
  **Censo SUAS** (assistência social). O "fator de tradução" é calibrado com
  municípios grandes (multi-CNPJ), onde o setor de cada funcionário é conhecido.
- **B. Taxonomia unificada** — adotada a classificação orçamentária oficial
  (Portaria MOG 42), compatível com o Mapa das OSCs, para que setor público e
  OSCs "falem a mesma língua".
- **C. Uso controlado de IA** — modelos de linguagem só nos casos residuais (o
  que as regras pré-definidas e auditáveis não resolverem), com **taxa de erro
  obrigatoriamente medida**.

### 1.3 Cuidados estatísticos
- **Matriz de confusão para corrigir vieses** — sem ajustar o erro, a tendência de
  trânsito intra-setor (homofilia) seria subestimada.
- **Anti-circularidade** — o histórico de outros vínculos públicos do indivíduo
  pode refinar seu setor, mas o **vínculo na OSC é estritamente ignorado** nesse
  cálculo. Usar a OSC para prever o setor no Estado e depois medir a semelhança
  entre ambos criaria resultado artificial.

> **Limites deste estágio da implementação:** a junção + classificação por regras
> + vetor de composição aqui entregues **não** incluem a calibração do fator de
> tradução (Decisão A), a etapa de IA (Decisão C), a matriz de confusão nem a
> medição do trânsito. Essas são etapas de modelagem posteriores; este conjunto
> de scripts prepara a estrutura de dados de que elas precisam.

---

## 2. Fluxo de processamento

```text
                      ┌───────────────────────────┐
   RAIS (PostgreSQL)  │  src/data/extracao_exp2.py │  →  dados/rais/
                      └─────────────┬─────────────┘
                                    │
   CNES/Escolar/SUAS (csv, 2018)     │  (extraídos via extracao_exp2_cnes.py
   em dados/cnes / dados/escolar /   │   e arquivos do Censo Escolar/SUAS)
   dados/suas                        ▼
                      ┌───────────────────────────┐
                      │  src/data/join_exp2.py     │  →  dados/join/
                      └─────────────┬─────────────┘
                                    │
                                    ▼
                      ┌───────────────────────────┐
                      │ src/data/visualizacao_exp2 │  →  outputs/
                      │          .py               │
                      └───────────────────────────┘
```

Recorte: ** Paraná (uf_ipea = 41), ano 2018**. Experimento **não-diacrônico**: anos
mistos são aceitos por decisão do projeto (RAIS e CNES de 2018; Censo Escolar de
2018; Censo SUAS de 2022, único disponível).

---

## 3. Extração RAIS — `src/data/extracao_exp2.py`

### 3.1 Fonte e recorte
Consulta ao banco `psql10-df` (PostgreSQL, schema `vinculos_v6.tb_vinculos_2018`),
filtrando Paraná (`uf_ipea = 41`). Mantém apenas vínculos cujo empregador é
classificado como **`publico`** ou **`osc`** — a população relevante ao trânsito
OSC↔Estado. A classificação `publico > osc > outro_privado` é a mesma do
experimento 1 (joins com `rfb.tb_ipea_rfb_publicos` e `mapa_osc.tb_osc_2026`).

### 3.2 Decisões de implementação
- **`razao_social` enriquecida via `COALESCE`** — o campo vem vazio na tabela de
  vínculos; é obtido, em prioridade, de `rfb.tb_ipea_rfb_publicos` (órgãos públicos)
  e, em fallback, de `estabelecimentos.tb_estabelecimentos_2018`, agregado com
  `MAX ... GROUP BY cnpj_raiz` para **não multiplicar** os vínculos no JOIN.
- **Anonimização determinística do CPF** — política do README: identificadores
  individuais não entram no repositório. O cache em parquet (gitignored) mantém o
  CPF bruto para uso em ambiente controlado; o CSV exportado substitui o CPF por um
  hash **SHA-256 estável de 16 hex** (mesma pessoa → mesmo hash em todos os anos),
  preservando o rastreamento de trânsito sem expor o CPF real.
- **Retentativa com backoff** — o `psql10-df` é instável (TCP trava ~60s antes de
  falhar); `_query_com_retry` tenta conectar até 8 vezes.

### 3.3 Campos selecionados (25 colunas)
- Identificação: `cpf`, `id_estab`, `cnpj_raiz`
- Classificação setorial (ligam aos dicionários em `dados/dicionarios/`):
  `cbo2002`, `clas_cnae20`, `razao_social`, `natureza_juridica`
- Localização (cruzamento com CNES/Escolar/SUAS): `codemun`, `uf_ipea`
- Rastreamento do vínculo no tempo: `ano`, `data_adm`, `data_deslig`,
  `tipo_vinculo`, `sit_vinculo`, `temp_empr`, `emp_31dez`
- Socioeconômicas: `rem_ipea`, `genero`, `raca_cor`, `grau_instr`, `idade`
- Rótulo do empregador: `tipo_empregador`, `esfera`, `poder`, `tipo_adm`

### 3.4 Saídas
| Arquivo | Conteúdo |
|---|---|
| `dados/rais/vinculos_exp2_2018_uf41.csv` | 770.847 vínculos × 25 colunas (CPF anonimizado) |
| `dados/rais/vinculos_exp2_anos2018_uf41_publico-osc.parquet` | Cache (gitignored), CPF bruto |

**Volume:** 770.847 vínculos · 677.578 pessoas · 8.037 estabelecimentos · 6.144 razões sociais.
**Composição:** `publico` 589.719 (M 352.250 · E 206.211 · F 31.258) + `osc` 181.128.

### 3.5 Como executar
```bash
python -m src.data.extracao_exp2 --anos 2018
# múltiplos anos para rastrear trânsito temporal: --anos 2017 2018 2019
```

> **Insumos setoriais adicionais** (alimentam a etapa 4): a contagem de
> profissionais de saúde por município vem do CNES, extraído por
> `src/data/extracao_exp2_cnes.py` (snapshot de dezembro/2018) em
> `dados/cnes/cnes_contagem_municipio_2018_uf41_201812.csv`. As contagens de
> educação e assistência social vêm de `dados/escolar/` (Censo Escolar PR 2018) e
> `dados/suas/` (Censo SUAS 2022).

---

## 4. Junção das bases — `src/data/join_exp2.py`

Junta RAIS + CNES + Censo Escolar + Censo SUAS e produz a estrutura de dados
que sustenta o experimento: vetor de composição municipal, flag single/multi-CNPJ
e classificação setorial por regras auditáveis. **Não calibra o fator de tradução
nem mede o trânsito** — entrega apenas a estrutura para as etapas seguintes.

### 4.1 Entradas
- `dados/rais/vinculos_exp2_2018_uf41.csv` — 770.847 vínculos (399 municípios)
- `dados/cnes/cnes_contagem_municipio_2018_uf41_201812.csv` — n_prof_saude por mun (399 mun)
- `dados/escolar/bquxjob_21204d65_19fe8f36540.csv` — Censo Escolar PR 2018
- `dados/suas/Censo_SUAS_2022_CRAS_RH.csv` — trabalhadores CRAS por mun (396/399 mun)
- Dicionários (`dados/dicionarios/`): `padroes_razao_social.csv`, `cnae_funcao.csv`, `mapa_nj.csv`

Chave municipal padronizada em **IBGE 6 dígitos** (Censo Escolar vem em 7 e é
truncado).

### 4.2 Estágios
1. **Carga e normalização** — chaves municipais em IBGE 6, dtypes otimizados.
2. **Vetor de composição municipal** — merge das 3 contagens por `codemun` →
   `p_saude`, `p_educacao`, `p_assist_social`, `p_outros = max(0, 1−soma)`.
3. **Flag single × multi-CNPJ** — por `codemun`, contar `id_estab` distintos com
   `tipo_empregador=publico AND esfera=M`; `==1` → single, `>1` → multi.
4. **Classificador MOG 42 por regras** (Decisão B/C — IA só em residual), em ordem:
   - (a) regex da `razao_social` (dicionário `padroes_razao_social.csv`, por prioridade);
   - (b) match exato `clas_cnae20` (5 dígitos) → `cnae_funcao.csv`;
   - (c) `sem_classificacao` (residual → candidato a IA).
   Sem uso de CBO (o CBO marca o trabalhador, não o estabelecimento).
5. **Atribuição por vínculo** — anexa `setor_mog`/`fonte_setor` do estabelecimento,
   `multicnpj` e o vetor `p_*`/`n_prof_*` do município.
6. **Diagnóstico** — cobertura da taxonomia por fonte × {tipo_empregador,
   multicnpj}, para direcionar a etapa de IA.

### 4.3 Saídas (em `dados/join/`, gitignored)
| Arquivo | Conteúdo |
|---|---|
| `composicao_municipal_uf41.csv` | 399 mun × {n_prof_saude/educ/assist, p_saude/educ/assist/outros} |
| `vinculos_exp2_join_uf41.csv` (+`.parquet`) | 770.847 vínculos × 36 colunas (multicnpj, setor_mog, fonte_setor, p_*, n_prof_*) |
| `diagnostico_classificacao_uf41.csv` | Cobertura da taxonomia por fonte × {tipo_empregador, multicnpj} |
| `diagnostico_setores_uf41.csv` | Distribuição do `setor_mog` entre os classificados |

### 4.4 Como executar
```bash
python -m src.data.join_exp2
# --no-parquet para não gravar a versão parquet
```

---

## 5. Visualização de redes — `src/data/visualizacao_exp2.py`

Constrói, a partir do join, redes centradas na circulação de pessoas entre OSCs e
órgãos públicos, coloridas por **setor** (Decisão B) — permitindo visualizar a
homofilia, que é a questão central do experimento.

### 5.1 População analisada
**12.338 pessoas em circulação** (vínculo em OSC **e** em público no mesmo ano),
com 27.093 vínculos em 2.126 estabelecimentos (1.577 OSCs + 549 órgãos públicos).

### 5.2 Atribuição setorial híbrida por nó (Decisão A + B)
- `setor_mog` não-nulo (classificado por razao_social/CNAE) → usar;
- residual em **órgão público municipal** → `argmax(p_saude, p_educacao, p_assist_social)`
  do município (aplica o "vetor em vez de rótulo único" às prefeituras);
- demais residual → `outros`.

Atributos calculados **só do próprio estabelecimento/município** — anti-circularidade
(§1.3) preservada: a assortatividade mede a homofilia observada sem contaminar a
classificação.

### 5.3 Redes construídas
- **Bipartida Pessoa ↔ Empregador** (circulantes) — implementação local para anexar
  `setor_no`/`razao_social`; layout bipartido em duas colunas.
- **Projeção OSC ↔ Órgão Público** (aresta = pessoas compartilhadas) — reusa
  `projetar_osc_publico` de `src/data/redes.py`, com reanexação dos atributos
  setoriais perdidos na projeção. Layout force-directed (`spring`).

### 5.4 Medidas calculadas
Assortatividade por setor (`nx.attribute_assortativity_coefficient`) — quantifica a
homofilia; betweenness (brokerage, com amostragem `k=500`) e degree por nó;
comunidades via Louvain; densidade, componentes e maior componente.

### 5.5 Saídas (em `outputs/`, gitignored)
| Arquivo | Conteúdo |
|---|---|
| `rede_bipartida_PR_2018.html` | Bipartida interativa (plotly, hover rico) |
| `rede_osc_publico_PR_2018.html` | Projeção interativa (plotly, hover + comunidades) |
| `rede_bipartida_PR_2018.graphml` | Grafo bipartido anonimizado (CPF em SHA-256) |
| `rede_osc_publico_PR_2018.graphml` | Grafo da projeção (para Gephi/igraph) |
| `medidas_redes_exp2.csv` | Por nó: degree, betweenness, setor_no, comunidade |
| `resumo_redes_exp2.csv` | Globais: densidade, componentes, assortatividade por setor |

### 5.6 Como executar
```bash
python -m src.data.visualizacao_exp2
```
Para abrir os HTMLs: `xdg-open outputs/rede_osc_publico_PR_2018.html` (interativos,
com zoom/pan/hover). Os GraphMLs abrem em Gephi/Cytoscape para análise externa.

---

## 6. Panorama dos resultados

### 6.1 Estrutura municipal do Paraná
- **14 municípios single-CNPJ** (muito pequenos — ex.: Bom Jesus do Sul, Marquinho,
  Amapora) contra **385 multi-CNPJ**. O vetor `p_*` nessas prefeituras é bem
  comportado (p_saude entre 0,69 e 0,91), confirmando a viabilidade da Decisão A.
- Vetor de composição (médias): p_saude domina (~0,80), seguido de p_educacao
  (~0,12) e p_assist_social (~0,07). 3 municípios sem dado do SUAS (n_prof_assist_social=0).

### 6.2 Cobertura da taxonomia (Decisão B — regras antes de IA)
| Recorte | n_vínculos | razao_social | CNAE | sem_classificação |
|---|---:|---:|---:|---:|
| **Total** | 770.847 | 1,80% | 9,07% | **89,14%** |
| OSC | 181.128 | 7,25% | 33,67% | 59,09% |
| Público | 589.719 | 0,12% | 1,51% | **98,37%** |
| Público / single-CNPJ | 6.001 | 0,00% | 0,00% | **100,00%** |
| Público / multi-CNPJ | 583.718 | 0,12% | 1,53% | 98,35% |

- Entre os **classificados** (83.739 vínculos): **saúde 65,98%**, educação 25,53%,
  assistência social 8,49%.
- **Público: 98,4% residual** — o CNAE dominante é `84116` ("Administração pública
  em geral"), genérico das prefeituras. Esse é exatamente o problema que motiva o
  experimento: só o vetor `p_*` (Decisão A) e a IA residual (Decisão C) conseguem
  resolver o setor do público municipal.
- **Público single-CNPJ: 100% residual** — a única informação setorial vem do vetor
  de composição.
- Esse residual de **89% é o insumo direto para a etapa de IA**, com a taxa de erro
  a ser medida em amostra manual (matriz de confusão, §1.3).

### 6.3 Redes socioestatais
| Medida | Valor |
|---|---:|
| Pessoas em circulação (OSC+público) | 12.338 |
| Nós da projeção OSC↔Público | 2.126 (1.577 OSCs + 549 órgãos) |
| Arestas da projeção | 4.423 |
| Componentes / maior componente | 8 / 2.111 |
| Densidade | 0,00196 |
| Grau médio / máximo | 4,16 / 1.005 |
| Comunidades (Louvain) | 44 (maior = 665 nós) |
| **Assortatividade por setor** | **−0,0416** |

### 6.4 Achado principal — heterofilia (não homofilia)
A assortatividade por setor = **−0,0416** indica uma **leve heterofilia**: as
conexões OSC↔público tendem (muito fracamente) a **cruzar setores diferentes** em
vez de permanecer no mesmo setor. Isso **contraria a hipótese ingênua de homofilia**
e reforça a preocupação do §1.3: sem corrigir o erro de classificação, a
subestimação do trânsito intra-setor é um risco real e precisa ser tratada com a
matriz de confusão.

### 6.5 Hubs e intermediação (brokerage)
- **Maior hub/broker**: "Parana Secretaria De Estado Da Educacao" — degree **1.005**,
  betweenness **0,61** (maior intermediação da rede, conecta centenas de OSCs).
  Demais hubs são grandes municípios (Curitiba, São José dos Pinhais, Ponta Grossa,
  Maringá) e organismos de saúde (Consórcio SAMU Oeste, FEAES).
- As 44 comunidades (Louvain) revelam os "domínios de agência" formados na
  interação entre agentes públicos e não estatais (conceito central do projeto).

### 6.6 ⚠️ Gap identificado para correção
O maior hub da rede ficou classificado como `outros` (não `educacao`) porque o
regex `secretaria( [a-z]+){0,3} de educacao` **não casa** com "Secretaria De Estado
**Da** Educacao" (preposição "Da" vs "de"). Consequentemente a assortatividade está
**subestimada** — órgãos educacionais do estado são contados como `outros`.

**Ação recomendada:** ampliar os padrões de `dados/dicionarios/padroes_razao_social.csv`
(ex.: `secretaria( [a-z]+){0,4} (de |da )?educacao`) e reexecutar `join_exp2` →
`visualizacao_exp2`. Isso deve (a) elevar a cobertura da taxonomia no setor público
e (b) tornar a assortatividade mais robusta.

### 6.7 Próximos passos (fora do escopo deste conjunto de scripts)
1. **Ampliar os dicionários de regras** ( PADRÕES/CNAE/CBO ) para reduzir o residual.
2. **Calibrar o fator de tradução** (Decisão A) usando os municípios multi-CNPJ.
3. **Etapa de IA** (Decisão C) sobre o residual, com taxa de erro obrigatória.
4. **Matriz de confusão** em amostra manual para corrigir vieses da classificação.
5. **Medir o trânsito** pessoa a pessoa (intra-setor vs inter-setor), respeitando a
   anti-circularidade, e testar a homofilia com o erro de classificação corrigido.

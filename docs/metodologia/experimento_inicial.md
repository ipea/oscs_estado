# Experimento Inicial — Conexões entre OSCs e o Estado (DF, 2018)

**Data**: 14/07/2026
**Recorte**: RAIS 2018 · Distrito Federal (uf_ipea = 53)
**Notebook**: `notebooks/experimento_inicial.ipynb`

## 1. Objetivo

Prova de conceito (MVP) do pipeline relacional: identificar pessoas com vínculo
simultâneo em OSCs e em organizações públicas, produzindo um recorte descritivo e
um esboço de rede socioestatal. O experimento valida o fluxo ponta-a-ponta sobre
uma única fonte (RAIS) antes de partir para integração multi-fonte.

## 2. Fontes de dados

Todas no banco `rais_2019` (servidor `psql10-df`):

| Schema.Tabela | Papel | Chave |
|---|---|---|
| `vinculos_v6.tb_vinculos_2018` | Vínculos (CPF) da RAIS 2018 | `id_estab` (varchar 14) |
| `mapa_osc.tb_osc_2026` | ~1,1 mi de OSCs (946 mil ativas) | `cnpj_completo` (varchar 14) |
| `rfb.tb_ipea_rfb_publicos` | Estabelecimentos públicos (com esfera/poder) | `cnpj_texto` (varchar 14) |
| `ibge.dicionario_natureza_juridica` | Dicionário de natureza jurídica | — |
| `public.tb_cbo` | Dicionário de ocupações (CBO 2002) | `cbo2002` |
| `estabelecimentos.tb_estabelecimentos_2018` | Nomes dos empregadores | `cnpj_raiz` (int 8) |

## 3. Metodologia

### 3.1 Classificação de empregadores

Prioridade: `publico` > `osc` > `outro_privado`.

- **publico**: estabelecimento presente em `rfb.tb_ipea_rfb_publicos` (traz `esfera`
  = F/E/M e `poder` = E/L/J).
- **osc**: estabelecimento presente em `mapa_osc.tb_osc_2026`.
- **outro_privado**: demais (privado não-OSC).

A query agrega primeiro os estabelecimentos distintos de DF 2018 (63.730),
classifica-os, e só então junta aos 1,56 mi de vínculos via índice em `id_estab`.
Isto evita um join direto com a tabela de OSCs (que não possui índice).

### 3.2 Definição de circulação

Pessoa com vínculo em **OSC** e em **órgão público** no mesmo ano (2018).
Computada de forma vetorizada (indicadores `is_osc`/`is_pub` + `groupby('cpf').max()`).

### 3.3 Redes

Construídas apenas sobre as pessoas em circulação (2.535):

1. **Bipartida** pessoa ↔ empregador (OSCs e órgãos públicos).
2. **Projeção OSC–OSC**: duas OSCs ligadas se compartilham ≥1 pessoa (peso = pessoas
   compartilhadas).
3. **Projeção OSC–Órgão público**: OSC ligada a órgão público se compartilham ≥1 pessoa.

Medidas: nós, arestas, componentes, maior componente, densidade, grau médio/máximo,
centralidade de grau e intermediação (betweenness).

### 3.4 Proteção de dados

- Credenciais em `.env` (gitignored); módulo `src/data/db.py` carrega via `python-dotenv`.
- CPFs usados apenas em memória; **anonimizados via SHA-256** (16 chars) antes de
  qualquer exportação (GraphML).
- Outputs (parquet, PNG, GraphML) gitignored; notebook versionado sem outputs.

## 4. Resultados

### 4.1 População (DF 2018)

| Tipo | Vínculos | Pessoas | Estabelecimentos | Rem. mediana |
|---|---:|---:|---:|---:|
| publico | 459.628 | 437.743 | 257 | 8.564 |
| osc | 71.774 | 68.757 | 2.211 | 2.454 |
| outro_privado | 1.032.190 | 902.929 | 61.262 | 2.045 |

### 4.2 Circulação

- **2.535 pessoas** com vínculo em OSC e em público (0,50% do conjunto OSC∪público;
  3,7% das pessoas em OSC).
- **337 OSCs** (15,2%) e **171 órgãos** (66,5%) participam da circulação.
- Concentração no **Executivo** (Estadual e Federal); sem nível municipal (esperado no DF).

### 4.3 Setores dominantes

Educação e saúde — professores (ensino fundamental, médio, superior; EJA) e
profissionais de saúde (enfermeiros, técnicos de enfermagem, médicos) que transitam
entre OSCs (instituições de ensino privadas sem fins lucrativos, hospitais) e o
setor público.

### 4.4 Hubs (projeção OSC–Público)

**Lado estatal** (top betweenness):

| Órgão | Esfera | Poder | Grau | Betw. |
|---|---|---|---:|---:|
| Secretaria de Estado de Educação do DF | E | E | 187 | 0,380 |
| Sec. de Estado de Trabalho, Desenv. Social, Mulheres… (DF) | E | E | — | 0,068 |
| Sec. de Estado de Políticas para Crianças, Adolescentes e Juventude | E | E | — | 0,058 |
| Comando do Exército | F | E | 32 | — |
| Câmara dos Deputados | F | L | 32 | 0,067 |

**Lado OSC** (top betweenness): CEUB (Centro de Ensino Unificado de Brasília), União
Pioneira de Integração Social, União Brasileira de Educação Católica, ASSOBES,
SOEBRAS, Instituto do Câncer Infantil e Pediatria Especializada.

### 4.5 Estrutura das redes

| Rede | Nós | Arestas | Componentes | Maior comp. | Densidade |
|---|---:|---:|---:|---:|---:|
| Bipartida | 3.043 | 5.400 | 8 | 3.015 | 0,0012 |
| OSC–OSC | 337 | 115 | 259 | 34 | 0,0020 |
| OSC–Público | 508 | 1.200 | 8 | 492 | 0,0093 |

A projeção OSC–Público é pouco densa mas quase toda conectada; a OSC–OSC é
fragmentada (maioria das OSCs isoladas) — as pessoas circulam mais entre OSC e
Estado do que entre OSCs.

## 5. Limitações

- Recorte de um único ano (2018) e uma UF (DF); sem dimensão temporal.
- `raca_cor` com 57% de "ignorado" entre pessoas em circulação (a imputação do Atlas
  cobre apenas o setor público — Guia, seção 5.4).
- Fonte única (RAIS); não captura vínculos não-formais nem filiação partidária.
- Nomes de OSCs obtidos via RAIS (raiz do CNPJ); podem estar ausentes para alguns.
- 1 estabelecimento classificado simultaneamente como público e OSC (resolvido pela
  prioridade `publico`).

## 6. Próximas iterações

- Incorporar **Siape** (`siape_bd_rais_2019`) e **TSE** (`filiados`) para burocracias
  federais e filiação/diretórios partidários.
- Expandir para **multi-ano** e construir redes temporais / multicamada.
- Cruzar com o **Mapa das OSCs** (áreas de atuação, certificações, parcerias).
- Modelagem: comunidades, brokerage, análise longitudinal.

## 7. Reprodutibilidade

1. Ativar o ambiente: `uv sync` (deps no `pyproject.toml`).
2. Criar `.env` a partir de `.env.example` com credenciais do banco.
3. Executar `notebooks/experimento_inicial.ipynb` (Jupyter). A primeira execução
   consulta o banco (~3 min) e gera cache em `outputs/`; exec subsequentes leem o
   cache (~1 s).
4. Código modular em `src/data/`: `db.py` (acesso), `extracao.py` (extração+cache),
   `redes.py` (construção de redes).

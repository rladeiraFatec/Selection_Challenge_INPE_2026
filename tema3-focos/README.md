# Tema 3 — Serviço de consulta de ocorrências de fogo

MVP em Flask + Leaflet que agrega os focos de calor do INPE em **eventos de
fogo** e os apresenta em um mapa interativo.

- **Dados**: focos de calor de abril/2026 (CSV mensal do INPE)
- **Persistência**: **SQLite puro** (`data/focos.db`), com geometrias em **WKT**
- **Análise em grade**: **Xarray** (cubo dia × célula de 1 km)
- **Demonstração**: Caracaraí / RR (1.452 focos, 152 eventos e 322 km² em abril/2026)

Documentação UML (componentes, domínio, atividade, sequência e bootstrap):
[`docs/uml.md`](docs/uml.md).

## Representação

O evento de fogo é uma **componente conexa de um grafo espaço-temporal**:

- vértices: células de 1 km por dia ocupadas por ao menos um foco;
- aresta: nós a até **1,5 km** e com detecções a até **24 h** de distância;
- evento: componente conexa obtida por **BFS**;
- geometria: união das células de 1 km ocupadas (cada célula distinta = 1 km²).

Atributos do evento: início, fim, duração, número de focos, área, FRP máximo,
FRP acumulado, risco máximo, município, estado, bioma e satélites.

## Etapas do pipeline

O app executa a pipeline automaticamente na primeira execução. Cada etapa é um
módulo independente e também pode ser rodada sozinha.

### 1. Ingestão — `pipeline/ingest.py`

**O que faz:** lê o CSV mensal do INPE, normaliza os tipos, valida as
coordenadas (Brasil), remove duplicatas e grava os dados no SQLite.

- normaliza campos numéricos (o CSV traz espaço à esquerda) e datas;
- descarta registros sem coordenada ou fora da área do Brasil;
- grava as tabelas `municipios`, `satelites` e `focos`, com a geometria em WKT;
- mantém `frp` ausente como `-1` e trata os sentinelas negativos.

**Resultado (abril/2026):** 31.736 focos, 2.550 municípios, 11 satélites (~1 s).

### 2. Eventos — `pipeline/eventos.py`

**O que faz:** transforma focos em eventos de fogo.

- projeta lat/lon para **EPSG:5880** (metros), para medir distância de verdade;
- consolida os focos em **nós (célula de 1 km, dia)**: 31.736 focos → 15.827 nós;
- constrói o grafo com **STRtree**: aresta se ≤ **1,5 km** e ≤ **24 h** → 13.900 arestas;
- guarda a lista de adjacências em **CSR** e roda **BFS** → componentes conexas;
- geometria = união das células de 1 km; área = número de células distintas;
- grava a tabela `eventos` e atualiza `focos.evento_id`.

**Resultado:** 9.408 eventos (4.143 agregados, 5.265 isolados), 14.288 km² (~2 s).

### 3. Cubo espaço-temporal — `pipeline/cubo.py`

**O que faz:** monta uma grade de 1 km por dia com Xarray e reduz os dados.

- grade de **1 km em EPSG:5880**, processada **dia a dia** (não mantém 30 dias
  densos em memória);
- calcula série diária, mapa mensal, top células, pico e série por bioma;
- grava os resumos em `cubo_resumo` (JSON), sem persistir o cubo.

**Resultado:** 30 dias, 18.055.800 células por dia, 12.819 ocupadas, pico de
2.515 focos em 23/04, densidade máxima de 127 focos/célula (~4 s).

### 4. Contornos municipais — `pipeline/contornos.py` 

**O que faz:** gera os limites dos municípios para o mapa.

- lê a malha municipal do IBGE (shapefile em zip);
- mantém os municípios com ≥ 100 focos (incluindo Caracaraí);
- converte para EPSG:4326, simplifica e grava `data/municipios.geojson`.

### 5. Serviço — `app.py`

**O que faz:** expõe os dados para o mapa.

- Flask lê o SQLite e serve GeoJSON;
- **bootstrap**: se o banco não existe, roda as etapas 1–3 antes de subir;
- rotas: municípios, eventos, evento, estatísticas e contorno;
- front em Leaflet: seletor de município, eventos coloridos por FRP, legenda e
  faixa de resumo.

## Estrutura

```
tema3-focos/
├── app.py                 # Flask + API + bootstrap da base
├── pipeline/
│   ├── db.py              # conexão e esquema SQLite
│   ├── ingest.py          # CSV -> tabela focos (WKT)
│   ├── eventos.py         # grafo -> tabela eventos (WKT)
│   ├── cubo.py            # cubo Xarray (dia x célula de 1 km)
│   └── contornos.py       # contornos municipais (malha do IBGE)
├── data/
│   ├── focos_mensal_br_202604.csv
│   ├── focos.db           # gerado
│   └── municipios.geojson # contornos (opcional)
├── templates/index.html
├── static/css/style.css
├── static/js/mapa.js
└── docs/
    ├── db.png               # diagrama ER
    ├── modelo_conceitual.md
    ├── modelo_logico.sql
    └── uml.md
```

## Como executar

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python app.py
```

Na primeira execução o app popula a base automaticamente:

```
[app] Banco não encontrado. Populando a base de dados...
[app] (1/3) Lendo o CSV do INPE e gravando os focos...
[app] (2/3) Agrupando focos em eventos de fogo...
[app] (3/3) Gerando cubo espaço-temporal com Xarray...
```

Etapas isoladas:

```bash
python -m pipeline.ingest
python -m pipeline.eventos
python -m pipeline.cubo
python -m pipeline.contornos caminho/para/BR_Municipios_2025.zip
```

## Modelo de dados

Quatro tabelas, com chaves estrangeiras declaradas e `PRAGMA foreign_keys = ON`:

| Tabela | Papel |
|---|---|
| `municipios` | município, UF e bioma predominante |
| `satelites` | catálogo dos sensores |
| `focos` | uma linha por detecção (FK para município, satélite e evento) |
| `eventos` | uma linha por evento agregado (FK para município) |

Relação central: **1 evento → N focos** (`focos.evento_id`).

Documentação completa em `docs/modelo_conceitual.md` (critérios), diagrama ER em
[`docs/db.png`](docs/db.png) e `docs/modelo_logico.sql` (DDL e consultas de referência).

## Cubo espaço-temporal (Xarray)

O módulo `pipeline/cubo.py` monta uma grade de **1 km em EPSG:5880** — a mesma
dos eventos — e a processa **dia a dia**, reduzindo imediatamente para não
manter 30 dias densos em memória:

- série diária (soma no espaço);
- mapa mensal (soma no tempo);
- top células de densidade;
- pico diário.

O resultado é gravado em `cubo_resumo` e exposto em `/api/estatisticas` no
campo `cubo`. O cubo em si não é persistido: apenas os resumos.

## API

| Rota | Descrição |
|---|---|
| `GET /api/municipios` | municípios com contagem de focos |
| `GET /api/eventos?municipio_id=` | GeoJSON dos eventos |
| `GET /api/evento/<id>` | evento e seus focos |
| `GET /api/estatisticas?municipio_id=` | totais e série diária |
| `GET /api/contorno/<id>` | contorno do município (se disponível) |

## Interface

Uma única página: seletor de município, mapa, legenda de FRP e uma faixa de
resumo. O mapa abre centralizado em Caracaraí/RR e se ajusta aos
eventos do município selecionado.

## Dados

Fonte: Programa Queimadas / INPE — <https://data.inpe.br/queimadas/>.
Contornos: IBGE, Malhas Territoriais 2025.

## Vídeo de Apresentação da Aplicação

[https://youtu.be/2bC4kY_r1IM](https://youtu.be/2bC4kY_r1IM)

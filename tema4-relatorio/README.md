# Relatório automatizado e parametrizado de focos de calor (INPE) + qualidade do ar (SISAM)

**Tema 4 — Geração de relatórios automatizados e parametrizados em PLN para usuário final e tomada de decisão.**

Notebook Jupyter que lê o CSV mensal de focos de calor do INPE
([data.inpe.br/queimadas](https://data.inpe.br/queimadas)) e gera um **relatório descritivo em
linguagem natural** (pt-BR) sobre uma região (município ou estado) e um período. O produto é um
**HTML autocontido** — CSS embutido, figuras em base64 — que abre sozinho em qualquer navegador,
offline. O texto é gerado por **NLG determinístico (templates + regras, sem LLM externo)**: cada
frase deriva dos números calculados em tempo de execução.

Documentação UML (componentes, módulos, sequência e fallback do SISAM): [`docs/uml.md`](docs/uml.md).

## Destaques

- **Parametrizado**: região, período, poluente e arquivo de entrada vivem em uma única célula
  `CONFIG`. Trocar os parâmetros e rodar *Restart & Run All* gera outro relatório — nenhuma outra
  célula é tocada.
- **Diferencial SISAM**: série diária de **PM2.5** da reanálise do SISAM
  ([data.inpe.br/queimadas/sisam](https://data.inpe.br/queimadas/sisam)), **tabela das faixas de
  qualidade do ar** (N1 Boa a N5 Péssima), **correlação de Pearson** com os focos (mesmo dia e
  **defasagem de 1 dia**) e gráfico de dupla escala. Download com **cache local**: se a rede falhar,
  usa o cache e registra a data da última atualização. Período fora da cobertura → seção explicativa,
  descrevendo o motivo pela falta de informação.
- **Mapa** com contornos municipais (geopandas): município em destaque com pontos coloridos por FRP;
  estado em choropleth com ranking dos municípios líderes.
- **Validação rigorosa**: região inexistente, UF inválida, datas inválidas/invertidas, período fora
  do arquivo ou recorte vazio falham com mensagem clara — o relatório nunca sai vazio.
- **Redação prudente e enxuta**: formatação pt-BR (`1.234,5`, `12/04/2026`, `km²`); associações nunca
  viram causalidade; resumo executivo orientado a pontos de atenção para decisão.

## Estrutura

```
tema4-relatorio/
├── relatorio_focos.ipynb      # notebook principal (célula CONFIG no topo)
├── relatorio/                 # módulos auxiliares
│   ├── carregamento.py        #   leitura e validação do CSV
│   ├── agregacoes.py          #   séries, rankings, intensidade, área, correlações
│   ├── graficos.py            #   figuras matplotlib (PNG)
│   ├── mapa.py                #   mapa geopandas + contornos (API SISAM, com cache)
│   ├── texto.py               #   NLG determinístico (templates + regras)
│   ├── sisam.py               #   download/cache da reanálise SISAM
│   ├── relatorio.py           #   montagem do HTML autocontido
│   └── templates/relatorio.html.j2
├── data/
│   └── cache/                 # caches SISAM e de geometrias (versionados, p/ offline)
├── docs/
│   └── uml.md                 # diagramas de componentes, módulos, sequência e estado
├── saidas/                    # 2 relatórios HTML + figuras PNG + notebooks executados
├── requirements.txt
└── README.md
```

## Instalação e execução

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

jupyter notebook relatorio_focos.ipynb
```

No notebook: edite **apenas a célula `CONFIG`** e use **Restart & Run All**.

```python
REGIAO = {"tipo": "municipio", "nome": "Mineiros", "uf": "GO"}   # ou {"tipo": "estado", "uf": "MT"}
PERIODO = {"inicio": "2024-08-17", "fim": "2024-08-31"}
POLUENTE = "pm2.5"          # também: pm10, o3, no2, so2, co
ARQUIVO_CSV = "../focos_mensal_br_202408.csv"
DIR_SAIDA = "saidas"
```

Saída: `saidas/relatorio_<regiao>_<periodo>.html` (+ PNGs em `saidas/figuras/`) 

**Importante** Antes de usar a aplicação, acesse o portal [https://data.inpe.br/queimadas/](https://data.inpe.br/queimadas/) e utilize os focos disponíveis na seção **Focos de Queimadas e Incêndios → CSV → Mensais** da página de Dados Abertos do Programa Queimadas do INPE.

Nesta aplicação, esses dados devem estar **fora da pasta raiz do repositório** (para que possam ser reutilizados no Tema 2). Para utilizar a aplicação sem modificação, baixe os dados disponíveis em **focos_mensal_br_202408.csv** deixando fora da pasta raiz. Caso queira utilizar outro arquivo ou outro caminho, modifique a célula `CONFIG` citada acima.

### Dados

- CSV mensal de focos do INPE (colunas `lat, lon, data_hora_gmt, satelite, municipio, estado,
  municipio_id, ... frp, risco_fogo, numero_dias_sem_chuva, precipitacao, bioma`).
  Download: portal de dados do Programa Queimadas (menu de download de dados, série mensal por
  satélite de referência).
- Os exemplos usam `../focos_mensal_br_202408.csv` (ago/2024, ~2,26 milhões de focos), na pasta pai
  `Selection_challenge/`. Qualquer outro CSV mensal do mesmo formato funciona via `ARQUIVO_CSV`.

### Cobertura do SISAM (importante)

A reanálise de PM2.5 do SISAM cobre **01/01/2010 a 31/12/2025** — limite lido da configuração
publicada pelo próprio sistema em tempo de execução. Os dois exemplos versionados usam **ago/2024**,
dentro da cobertura, então a seção 7 vem completa (série, faixas, correlações, dupla escala). Para
um período fora da cobertura (ex.: 2026), a seção 7 explica a indisponibilidade com a cobertura real
e a data da consulta/cache, quando offline.

## Exemplos versionados (2 regiões, mesmo notebook)

Gerados executando **o mesmo `relatorio_focos.ipynb`** com o `CONFIG` indicado — apenas os
parâmetros mudam, nenhuma célula de lógica é alterada. Os notebooks executados ficam em
`saidas/notebooks/` e são a prova da parametricidade:

| # | Região | Período | Arquivo | Seção 7 (SISAM) |
|---|--------|---------|---------|------------------|
| 1 | Mineiros/GO (município) | 17–31/08/2024 | `../focos_mensal_br_202408.csv` | com dados + comparação com período anterior |
| 2 | Mato Grosso (estado) | 01–31/08/2024 | `../focos_mensal_br_202408.csv` | com dados; correlação forte e defasagem de 1 dia |

Para reproduzir a segunda região: troque o `CONFIG` para `{"tipo": "estado", "uf": "MT"}` e
`PERIODO = {"inicio": "2024-08-01", "fim": "2024-08-31"}` e rode *Restart & Run All*.

Os HTMLs ficam em `saidas/`, os notebooks executados em `saidas/notebooks/` e o notebook principal
é versionado com as saídas do exemplo 1.

## Estrutura do relatório (9 seções)

1. **Resumo executivo** — pontos de atenção para decisão (total, pico, comparativo/ranking e
   qualidade do ar com dias em faixa Ruim ou pior).
2. **Parâmetros e método** — região, período, fontes, satélites, cobertura SISAM, data do cache.
3. **Panorama** — total, dias com foco, dia de pico, média/mediana, sequência de dias e rankings.
4. **Distribuição temporal** — barras diárias + metades e melhor janela de 7 dias.
5. **Distribuição espacial** — mapa + área de abrangência (km²) e líderes municipais.
6. **Intensidade** — FRP (potência radiativa do fogo) máx/médio/mediano, risco de fogo, dias sem
   chuva, precipitação, biomas.
7. **Qualidade do ar** — série PM2.5, média/extremos, **tabela das faixas do SISAM (N1–N5)**,
   Pearson contemporâneo e com defasagem de 1 dia, dupla escala e interpretação prudente (ou
   explicação de indisponibilidade).
8. **Alertas e limitações** — cobertura de satélites, nuvens, GMT, FRP ausente, modelo × medição,
   amostra pequena, causalidade.
9. **Tabela final** — principais números.

## Como o SISAM é consultado (`relatorio/sisam.py`)

1. GET na página de reanálise com `scope/estado/municipio/data_inicio/data_fim/poluente`; a página
   embute JSON (`reanalise-page-data`) com a **série diária exatamente como exibida pelo SISAM**,
   as faixas de qualidade e (`reanalise-config`) os limites de cobertura.
2. Conferência do código IBGE do município (vindo do CSV de focos); fallback para a API
   `/api/reanalise/map` (diário por município) se a página não devolver o município esperado.
3. Cache JSON por região/período/poluente em `data/cache/sisam/`; falha de rede → cache + data de
   atualização registrada no relatório; sem rede e sem cache → indisponibilidade explicada.
4. Contornos do mapa: API `/api/geom/municipios/{uf}` com cache em `data/cache/geom/`.

## NLG (PLN) — regras

- Templates + regras sobre os agregados; **sem LLM externo**, offline e reproduzível.
- Nenhum número fixo no texto: tudo vem de `agregacoes`/`sisam`.
- Força da correlação (regra documentada no método): |r| < 0,2 desprezível; 0,2–0,4 fraca;
  0,4–0,6 moderada; 0,6–0,8 forte; ≥ 0,8 muito forte.
- Comparações com período anterior só quando a janela está coberta pelo arquivo; caso contrário,
  o relatório diz isso explicitamente.
- Causalidade nunca afirmada; associações e coincidências são descritas como tal.
- A escala de qualidade do ar exibida é a **do SISAM/INPE** (N1 Boa a N5 Péssima), distinta das
  referências CONAMA/OMS.

## Limitações (registradas no próprio relatório)

Detecção por satélite subestima queimas pequenas/curtas/sob nuvens; datas em GMT; FRP ausente em
parte dos registros (ex.: satélites geoestacionários); a reanálise SISAM é estimativa de modelo, não
medição em estação de solo; área de abrangência é envoltória dos pontos (não é área queimada);
correlação não implica causalidade.

## Video de apresentação da aplicação

[youtu.be/fSg2dO4YpFM](https://youtu.be/fSg2dO4YpFM)

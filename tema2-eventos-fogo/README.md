# Tema 2 — Eventos de fogo a partir de focos de calor e validação com AQ1km

**Região:** Colniza/MT (IBGE `5103254`) · **Período:** agosto/2024

Notebook que agrupa focos de calor em eventos, gera um polígono por evento e valida
a concordância espacial com as cicatrizes de área queimada do AQ1km. O relatório de
apresentação é gerado em [`saidas/relatorio.html`](saidas/relatorio.html).

Documentação UML (pipeline, domínio, atividade e sequência): [`docs/uml.md`](docs/uml.md).

---

## 1. Resumo dos resultados

| Indicador | Valor |
|---|---|
| Focos válidos | **43.246** |
| Eventos | **267** (76 com 1 foco) |
| Área modelada | **2.158,0 km²** |
| AQ1km no município | **1.384,8 km²** (118 feições) |
| TP / FP / FN | **1.261 / 897 / 138 km²** |
| Precisão | **58,4%** |
| Recall | **90,1%** |
| F1 | **0,709** |
| IoU raster | **0,549** |
| IoU vetorial | **0,533** |

---

## 2. Estrutura do projeto

```
tema2-eventos-fogo/
├── tema2_eventos_fogo.ipynb
├── README.md
├── requirements.txt
├── .gitignore
├── docs/
│   └── uml.md
├── data/
│   ├── raw/
│   └── processed/
└── saidas/
    ├── figuras/
    ├── geometrias/
    ├── tabelas/
    └── relatorio.html
```

---

## 3. Dados e fontes

| Dado | Fonte | Uso |
|---|---|---|
| Focos mensais, agosto/2024 | [Programa Queimadas/INPE](https://dataserver-coids.inpe.br/queimadas/queimadas/focos/csv/mensal/Brasil/focos_mensal_br_202408.csv) | detecções pontuais |
| AQ1km Coleção 2, V6, agosto/2024 | [INPE](https://dataserver-coids.inpe.br/queimadas/queimadas/area_queimada/colecao2/shp/2024_08_01_aq1km_V6.zip) | cicatrizes de área queimada (1 km) |
| Limite municipal de Colniza/MT | [IBGE](https://servicodados.ibge.gov.br/api/v3/malhas/municipios/5103254?formato=application/vnd.geo+json&qualidade=intermediaria) | recorte e área municipal |
| Referência do AQ1km | [INPE](https://data.inpe.br/queimadas/aq1km/) | metodologia e limitações |

- **Filtro por identificador:** `municipio_id == 5103254` e
  `estado_id == 51`; o nome do município não é usado como chave.
- **Período coberto (GMT):** 2024-08-01 00:15:59 a 2024-08-31 23:55:59.
- **FRP ausente:** 1.887 focos (4,4%);
  os registros foram **mantidos**, pois o FRP não entra na regra de agrupamento.
- O AQ1km é um produto **mensal** derivado de MODIS/Terra e MODIS/Aqua, em maturidade
  provisória; ele é usado como referência espacial, não como verdade de campo.

---

## 4. Como reproduzir

Requisitos: Python 3.11+ e as bibliotecas de [`requirements.txt`](requirements.txt).

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m ipykernel install --user --name tema2 --display-name "Python 3 (tema2)"
jupyter lab tema2_eventos_fogo.ipynb
```

No Jupyter, selecione o kernel `tema2` e use **Kernel → Restart & Run All**. O notebook:

1. lê a célula `CONFIG` (região, período, parâmetros, URLs e diretórios);
2. usa cache local quando existe e baixa o que falta;
3. grava as figuras, tabelas e geometrias em `saidas/`;
4. grava `saidas/tabelas/resumo.json`;
5. gera `saidas/relatorio.html` e exibe um link clicável para abri-lo no notebook.

Também é possível executar de forma não interativa:

```bash
jupyter nbconvert --to notebook --execute --inplace \
  --ExecutePreprocessor.kernel_name=tema2 tema2_eventos_fogo.ipynb
```

Tempo típico com cache local: alguns minutos, dominados pela leitura do CSV nacional e pelo
agrupamento dos ~43.246 focos.

### 4.1 Como trocar de região ou mês

Altere **apenas** `REGIAO` e `PERIODO` na célula `CONFIG`:

- `REGIAO`: `nome`, `uf`, `municipio_id` (7 dígitos) e `estado_id` (2 dígitos);
- `PERIODO`: `ano`, `mes` e `rotulo`.

O restante é derivado automaticamente (malha IBGE, CSV de focos, AQ1km, nomes de saída).
A malha baixada é conferida contra o `municipio_id`; se o cache estiver errado, o notebook
interrompe com mensagem clara.

Atenção: municípios com poucos focos ou sem cobertura AQ1km não são adequados ao Tema 2.
Nesta execução de referência, Colniza/MT tem 43.246 focos
válidos e 118 feições AQ1km.

---

## 5. Metodologia

### 5.1 Região e limpeza

- O CSV nacional é lido em **chunks** e filtrado por `municipio_id` + `estado_id`.
- Datas e coordenadas inválidas são removidas; também é feita uma checagem de borda contra o
  limite municipal do IBGE.
- FRP ausente é preservado como `NaN` e **não** é usado para descartar focos.

### 5.2 Eventos de fogo

Cada foco é um nó. Dois focos são conectados quando **as duas condições** valem:

- distância espacial ≤ **2,0 km** em EPSG:5880 (metros);
- |Δt| ≤ **48,0 h** entre detecções (GMT).

Os eventos são os **componentes conexos** desse grafo espaço-temporal (single-linkage). A
regra **não usa satélite nem FRP**: o mesmo incêndio é observado por vários sensores, e o FRP é
intensidade instantânea, não extensão. Eventos com uma única detecção são mantidos.

### 5.3 Polígonos dos eventos

Para cada evento, as detecções são projetadas em **EPSG:5880** e convertidas em células de
**1,0 km × 1,0 km** ancoradas na origem da grade. O polígono é a
**união das células ocupadas**, recortada pelo limite municipal, validada com `make_valid` e
simplificada em 50,0 m.

- **Não é convex hull:** evita preencher grandes vazios entre focos distantes.
- **Buffer zero:** a célula de 1 km já é a unidade de representação.
- **Saída em EPSG:4326** (GeoPackage e GeoJSON); áreas e distâncias calculadas em EPSG:5880.

### 5.4 Validação com o AQ1km

- O shapefile é lido sem presumir campos; schema, CRS e geometrias são inspecionados.
- Geometrias inválidas são corrigidas com `make_valid` e o produto é recortado pelo município.
- Modelo e AQ1km são rasterizados em uma **grade comum de 1 km** alinhada à origem.
- Calculam-se TP, FP, FN, precisão, recall, F1 e IoU, além de interseção/união **vetoriais**
  como verificação independente.
- O notebook exibe o mapa geral e um painel de exemplos; o mapa de concordância e a série
  diária ficam em `saidas/figuras/` e no relatório HTML.

---

## 6. Resultados

### 6.1 Concordância global (grade de 1 km)

| Métrica | Valor |
|---|---|
| TP (km²) | 1.261 |
| FP (km²) | 897 |
| FN (km²) | 138 |
| Precisão | 58,4% |
| Recall | 90,1% |
| F1 | 0,709 |
| IoU | 0,549 |

Verificação vetorial: modelo **2.158,0 km²**, AQ1km
**1.384,8 km²**, interseção **1.231,4 km²**,
união **2.311,4 km²**, IoU **0,533**.

O modelo cobre **88,9%** do AQ1km, e
**57,1%** da área modelada tem cicatriz correspondente no
produto. A razão entre área modelada e área do AQ1km é
**1,56**.

### 6.2 Exemplos

| Exemplo | Evento | Focos | Área (km²) | FP (km²) | FN (km²) | IoU |
|---|---|---:|---:|---:|---:|---:|
| Boa concordância | `EVT_0001` | 7.501 | 331,0 | 104,0 | 25,0 | 0,638 |
| Superestimação (FP) | `EVT_0247` | 26 | 25,6 | 26,0 | 0,0 | 0,000 |
| Omissão (FN) | maior componente | — | — | — | 4,0 | — |

- **Boa concordância:** `EVT_0001`, com 7.501 focos,
  área de 331,0 km² e IoU 0,638.
- **FP:** `EVT_0247`, com 26 focos e
  26,0 km² sem cicatriz correspondente.
- **FN:** maior componente de AQ1km sem cobertura do modelo, com
  **4,0 km²** em **4 células** de 1 km
  (104 componentes FN no total).

### 6.3 Mapas

- `saidas/figuras/02_mapa_eventos_aq1km.png` — eventos + AQ1km + focos.
- `saidas/figuras/03_mapa_concordancia_1km.png` — TP/FP/FN em grade de 1 km.
- `saidas/figuras/04_exemplos_zoom.png` — painel-resumo de boa concordância, FP e FN.
- `saidas/figuras/04_zoom_boa_concordancia.png` — mapa do exemplo de boa concordância.
- `saidas/figuras/05_zoom_divergencia_fp.png` — mapa do exemplo de superestimação (FP).
- `saidas/figuras/06_zoom_divergencia_fn.png` — mapa da maior omissão (FN).
- `saidas/figuras/08_serie_diaria.png` — série diária e distribuição de FRP.

O relatório [`saidas/relatorio.html`](saidas/relatorio.html) está organizado nas três etapas
do enunciado: modelagem dos eventos, validação com o AQ1km e análise dos resultados. A etapa 3
inclui os três mapas de exemplo (boa concordância, FP e FN). As imagens são embutidas
no HTML em base64, então o arquivo abre com os mapas mesmo fora da pasta do projeto.

---

## 7. Discussão

- O **recall alto** (90,1%) mostra que os polígonos recuperam a maior parte das
  cicatrizes grandes do AQ1km. O evento `EVT_0001` é um exemplo compacto e contínuo,
  com IoU 0,638.
- A **precisão menor** (58,4%) concentra-se em eventos pequenos e dispersos.
  Uma única detecção já cria 1 km² de área modelada, mas o AQ1km pode não mapear uma cicatriz
  sub-pixel, transitória ou encoberta por nuvem/fumaça.
- As **omissões** (FN = 138 km²) são menores que as áreas FP
  (897 km²). Elas podem ocorrer quando o fogo não gera detecções suficientes ou
  quando as detecções ficam a mais de 2,0 km / 48,0 h umas das
  outras.
- A **partição** dos focos é a maior fonte de incerteza: single-linkage pode encadear
  detecções próximas e formar complexos maiores que um incêndio individual. A validação mede
  a concordância da pegada agregada, não a divisão exata em eventos.
- A discussão é **espacial e descritiva**. "FP" significa área modelada sem cicatriz no AQ1km,
  não necessariamente área que não queimou; "FN" significa cicatriz sem cobertura do modelo,
  não necessariamente fogo não detectado. Não se afirma causalidade.

---

## 8. Limitações

- **Single-linkage:** pode encadear detecções ao longo de estradas, bordas de fazenda ou
  frentes de fogo próximas, formando complexos maiores que um incêndio individual.
- **Unidade mínima de 1 km²:** um único foco ocupa uma célula inteira. Fogos menores que 1 km
  ou com cicatriz sub-pixel são superestimados em área; o AQ1km também tem limite de 1 km.
- **Buffer zero:** não foi adicionado buffer. A escolha evita inflar a área, mas pode
  subestimar a borda real do fogo; o raio de 2 km atua apenas na conexão.
- **Sem convex hull:** a união de células preserva descontinuidades, mas ainda pode
  superestimar a continuidade quando as detecções são dispersas.
- **Cobertura de detecções:** satélites diferentes têm horários, resoluções e limiares
  distintos; nuvens, fumaça e ângulo de visão afetam a detecção.
- **AQ1km como referência:** produto mensal de 1 km, derivado de MODIS/Terra e Aqua, em
  maturidade provisória. Pode ter omissões, inclusões e erros de borda. A comparação mede
  concordância espacial, não acurácia de campo.
- **Janela mensal:** o AQ1km pode incluir cicatrizes de queimas fora da janela exata de um
  evento.
- **Projeção:** EPSG:5880 é equal-area para o Brasil; pequenas distorções e a simplificação de
  50,0 m podem alterar áreas em nível sub-kilométrico.
- **Sem causalidade:** as diferenças não permitem atribuir causa sem dados adicionais.

---

## 9. Reprodutibilidade

- Todos os caminhos são relativos à pasta do notebook; a célula `CONFIG` concentra região,
  período, parâmetros, URLs e diretórios.
- O CSV nacional de centenas de MB **não é versionado**. O notebook procura primeiro
  `../focos_mensal_br_AAAAMM.csv` e `data/raw/focos_mensal_br_AAAAMM.csv`; se não encontrar,
  baixa da URL oficial.
- O AQ1km e o limite IBGE também usam cache local e download com verificação de tamanho.
- A ordem dos eventos é definida por início, centroide e ID sequencial.
- As versões de Python e bibliotecas são registradas em `saidas/tabelas/resumo.json`; os
  resultados versionados foram gerados com *Restart & Run All*.
- O notebook gera `saidas/relatorio.html` ao final e exibe um link `FileLink` para abri-lo. O HTML é autossuficiente (imagens embutidas em base64) e é um complemento de apresentação;
  a implementação e a fonte dos números continuam no notebook.

---

## 10. Saídas geradas

- `saidas/relatorio.html` — relatório de apresentação.
- `saidas/tabelas/resumo.json` — configuração, fontes, métricas, exemplos e versões.
- `saidas/tabelas/eventos.csv` — atributos dos eventos.
- `saidas/tabelas/discussao.md` — texto da discussão.
- `saidas/tabelas/focos_*.csv` — focos filtrados.
- `saidas/geometrias/eventos_fogo.gpkg` e `.geojson` — polígonos dos eventos.
- `saidas/geometrias/aq1km_*.gpkg` — AQ1km recortado.
- `saidas/geometrias/concordancia_1km.tif` — raster TP/FP/FN.
- `saidas/geometrias/fn_componente_maior.gpkg` — maior componente FN.
- `saidas/figuras/*.png` — mapas e série diária.

---

## 11. Referências

- Programa Queimadas/INPE — focos de calor: <https://data.inpe.br/queimadas/>
- AQ1km Coleção 2, V6: <https://data.inpe.br/queimadas/aq1km/>
- IBGE — malhas municipais: <https://servicodados.ibge.gov.br/api/v3/malhas/municipios>
- Documentação do produto AQ1km e limitações: página de referência do INPE.

---

## Video de Apresentação da Solução Apresentada
[https://youtu.be/e526KLINFKY](https://youtu.be/e526KLINFKY)

# UML — Tema 2: modelagem e validação de eventos de fogo



## 1. Visão geral do pipeline

```mermaid
flowchart TD
    CSV["CSV mensal de focos<br/>INPE/Queimadas"]
    MALHA["Malha municipal<br/>IBGE"]
    AQ["Cicatrizes AQ1km<br/>shapefile mensal"]

    CSV --> LER["ler_focos()<br/>chunks + filtro municipio_id"]
    MALHA --> LIMPEZA["Limpeza e recorte<br/>municipal"]
    LER --> LIMPEZA

    LIMPEZA --> CLUSTER["clusterizar_eventos()<br/>grafo espaço-temporal"]
    CLUSTER --> TABELA["construir_tabela_eventos()<br/>atributos agregados"]
    TABELA --> POLI["construir_poligonos_eventos()<br/>união de células de 1 km"]
    POLI --> GEO["eventos_fogo.gpkg<br/>eventos_fogo.geojson"]

    AQ --> PREP["Recorte municipal<br/>make_valid()"]
    GEO --> GRADE["Grade comum de 1 km"]
    PREP --> GRADE
    GRADE --> METRICAS["TP / FP / FN<br/>precisão, recall, F1, IoU"]

    METRICAS --> SAIDAS["Mapas + relatório HTML<br/>resumo.json + eventos.csv"]
    GEO --> SAIDAS
```

## 2. Modelo de domínio

```mermaid
classDiagram
    class Foco {
        +String id
        +datetime data_hora_gmt
        +float lat
        +float lon
        +String satelite
        +float frp
        +String municipio_id
    }

    class Evento {
        +String evento_id
        +datetime inicio
        +datetime fim
        +float duracao_h
        +int n_focos
        +String satelites
        +float area_celulas_km2
        +float area_poligono_km2
    }

    class CicatrizAQ1km {
        +Geometry geometry
        +float area_km2
        +String data_referencia
    }

    class GradeValidacao {
        +float resolucao_m
        +int largura
        +int altura
        +rasterizar(camada)
    }

    class MetricasConcordancia {
        +int tp
        +int fp
        +int fn
        +float precisao
        +float recall
        +float f1
        +float iou
    }

    Foco "*" --> "1" Evento : agrupado em
    Evento "1" --> "1" GradeValidacao : rasterizado
    CicatrizAQ1km "1" --> "1" GradeValidacao : rasterizada
    GradeValidacao --> MetricasConcordancia : calcula
```

## 3. Atividade: agrupamento dos focos

```mermaid
flowchart TD
    INICIO([Início]) --> LER["Ler focos do município"]
    LER --> PROJ["Projetar em EPSG:5880<br/>(metros)"]
    PROJ --> CELULAS["Indexar focos em células<br/>de lado igual a eps_km"]
    CELULAS --> PARES["Pares candidatos<br/>célula e vizinhas"]
    PARES --> COND{"distância ≤ 2 km<br/>e |Δt| ≤ 48 h?"}
    COND -- Sim --> UNIAO["Unir focos no Union-Find"]
    COND -- Não --> IGNORA["Descartar par"]
    UNIAO --> COMPONENTES["Componentes conexas"]
    IGNORA --> COMPONENTES
    COMPONENTES --> ATRIBUTOS["Calcular início, fim,<br/>focos, FRP e satélites"]
    ATRIBUTOS --> AREA["Unir células de 1 km<br/>ocupadas pelo evento"]
    AREA --> RECORTE["Recortar no limite municipal<br/>e simplificar em 50 m"]
    RECORTE --> FIM([Eventos com polígono])
```

## 4. Sequência: execução do notebook

```mermaid
sequenceDiagram
    participant NB as Notebook
    participant CSV as CSV de focos
    participant IBGE as Malha IBGE
    participant AQ as AQ1km
    participant GEO as Shapely/rasterio
    participant SAIDA as saidas/

    NB->>CSV: ler_focos()
    CSV-->>NB: focos de Colniza/MT
    NB->>IBGE: garantir_malha_ibge()
    IBGE-->>NB: limite municipal
    NB->>NB: clusterizar_eventos()
    NB->>NB: construir_poligonos_eventos()
    NB->>AQ: garantir_aq1km()
    AQ-->>NB: cicatrizes de agosto/2024
    NB->>GEO: rasterizar modelo e AQ1km<br/>na grade de 1 km
    GEO-->>NB: máscaras TP/FP/FN
    NB->>NB: calcular_metricas_raster()<br/>e métricas por evento
    NB->>SAIDA: figuras, geometrias, tabelas
    NB->>SAIDA: relatorio.html e resumo.json
```

## 5. Como ler os diagramas

- **Visão geral:** mostra a ordem real do notebook, do CSV bruto até as
  métricas e o relatório.
- **Modelo de domínio:** resume as entidades que participam da análise:
  foco, evento, cicatriz do AQ1km, grade de validação e métricas.
- **Atividade:** detalha a regra de agrupamento (2 km e 48 h) e a geração
  dos polígonos por união de células de 1 km.
- **Sequência:** mostra a interação entre o notebook, os arquivos de entrada
  e as saídas geradas em `saidas/`.

# UML — Tema 3: serviço de consulta de ocorrências de fogo

O projeto representa focos de calor como **eventos de fogo** e os consulta por uma API Flask
consumida por um mapa Leaflet.

## 1. Componentes da solução

```mermaid
flowchart LR
    CSV["CSV mensal<br/>INPE/Queimadas"] --> ING["pipeline/ingest.py"]
    ING --> DB[("SQLite<br/>data/focos.db")]

    DB --> EV["pipeline/eventos.py<br/>grafo + BFS"]
    EV --> DB

    DB --> CUBO["pipeline/cubo.py<br/>Xarray"]
    CUBO --> DB

    IBGE["Malha municipal<br/>IBGE"] --> CONT["pipeline/contornos.py"]
    CONT --> GEO["data/municipios.geojson"]

    DB --> APP["app.py<br/>Flask"]
    GEO --> APP
    APP --> API["API JSON/GeoJSON"]
    API --> WEB["templates/index.html<br/>Leaflet + JS"]
```

## 2. Modelo de domínio

```mermaid
classDiagram
    class Municipio {
        +int municipio_id
        +String nome
        +String estado
        +String bioma_predominante
    }

    class Satelite {
        +String codigo
    }

    class Foco {
        +String id
        +datetime data_hora_gmt
        +String bioma
        +float frp
        +float risco_fogo
        +float numero_dias_sem_chuva
        +float precipitacao
        +String geom_wkt
        +int evento_id
    }

    class Evento {
        +int evento_id
        +String tipo
        +datetime inicio
        +datetime fim
        +float duracao_h
        +int n_focos
        +float area_km2
        +float frp_max
        +float frp_soma
        +float risco_fogo_max
        +String geom_wkt
    }

    class CuboResumo {
        +String chave
        +String valor_json
    }

    Municipio "1" --> "*" Foco : contém
    Satelite "1" --> "*" Foco : detecta
    Evento "1" --> "*" Foco : agrega
    Municipio "1" --> "*" Evento : sedia
    CuboResumo ..> Evento : resumo derivado
```

> `CuboResumo` não é uma entidade de negócio: é o cache dos resumos do cubo
> espaço-temporal calculado com Xarray.

## 3. Atividade: focos para eventos

```mermaid
flowchart TD
    INICIO([Início]) --> LER["Ler focos do SQLite<br/>geometria WKT"]
    LER --> PROJ["Projetar em EPSG:5880"]
    PROJ --> NOS["Consolidar nós<br/>célula de 1 km + dia"]
    NOS --> VIZ["STRtree:<br/>vizinhos a até 1,5 km"]
    VIZ --> TEMPO{"Lacuna temporal<br/>≤ 24 h?"}
    TEMPO -- Sim --> ARESTA["Criar aresta"]
    TEMPO -- Não --> SEM["Sem conexão"]
    ARESTA --> CSR["Montar lista de<br/>adjacências CSR"]
    SEM --> CSR
    CSR --> BFS["BFS nas componentes<br/>conexas"]
    BFS --> GEOM["Geometria = união<br/>das células de 1 km"]
    GEOM --> ATRIB["Calcular atributos<br/>do evento"]
    ATRIB --> PERSIST["Gravar tabela eventos<br/>e atualizar focos.evento_id"]
    PERSIST --> FIM([Eventos consultáveis])
```

## 4. Sequência: consulta pelo mapa

```mermaid
sequenceDiagram
    participant U as Navegador/Leaflet
    participant F as Flask app.py
    participant DB as SQLite
    participant GEO as municipios.geojson

    U->>F: GET /
    F-->>U: index.html + parâmetros do período

    U->>F: GET /api/municipios
    F->>DB: SELECT municipios + COUNT(focos)
    DB-->>F: lista de municípios
    F-->>U: JSON

    U->>F: GET /api/eventos?municipio_id=...
    F->>DB: SELECT eventos + foco do município
    DB-->>F: linhas com WKT
    F-->>U: FeatureCollection GeoJSON

    U->>F: GET /api/estatisticas?municipio_id=...
    F->>DB: totais, série diária e cubo_resumo
    DB-->>F: agregados
    F-->>U: JSON para a faixa de resumo

    U->>F: GET /api/contorno/...
    F->>GEO: ler contorno municipal
    GEO-->>F: FeatureCollection
    F-->>U: GeoJSON do contorno
```

## 5. Estado: bootstrap da base

```mermaid
stateDiagram-v2
    [*] --> VerificaBanco
    VerificaBanco --> Ingestao: banco ausente ou sem eventos
    Ingestao --> Eventos: focos gravados
    Eventos --> Cubo: eventos gravados
    VerificaBanco --> Cubo: eventos prontos e cubo ausente
    VerificaBanco --> Pronto: banco e cubo prontos
    Cubo --> Pronto
    Pronto --> [*]
```

## 6. Como ler os diagramas

- **Componentes:** mostra a pipeline e o caminho até o navegador.
- **Modelo de domínio:** resume as tabelas e as cardinalidades principais
  (`1 evento -> N focos`).
- **Atividade:** explica por que dois focos viram o mesmo evento (até 1,5 km
  e até 24 h) e como a geometria é construída.
- **Sequência:** mostra o que cada rota da API consulta no SQLite e devolve
  ao Leaflet.
- **Estado:** resume o bootstrap automático executado pelo `app.py`.

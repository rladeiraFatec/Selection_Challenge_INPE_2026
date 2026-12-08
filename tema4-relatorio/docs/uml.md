# UML — Tema 4: relatório automatizado e parametrizado

O notebook é apenas a camada de orquestração; a lógica está nos módulos de
`relatorio/`.

## 1. Componentes da solução

```mermaid
flowchart TD
    CFG["CONFIG<br/>REGIAO, PERIODO, POLUENTE,<br/>ARQUIVO_CSV, DIR_SAIDA"]
    CSV["CSV mensal de focos<br/>INPE/Queimadas"]
    SISAM["SISAM/INPE<br/>reanálise PM2.5"]
    IBGE["API de malhas<br/>IBGE"]

    CFG --> CAR["carregamento.py<br/>leitura e validação"]
    CSV --> CAR
    CAR --> AGG["agregacoes.py<br/>séries, rankings, correlação"]
    CAR --> MAP["mapa.py<br/>mapa e contornos"]
    CAR --> SIS["sisam.py<br/>série diária + faixas"]
    IBGE --> MAP
    SISAM --> SIS

    AGG --> GRA["graficos.py<br/>PNG matplotlib"]
    MAP --> GRA
    SIS --> GRA

    AGG --> TXT["texto.py<br/>NLG determinístico"]
    SIS --> TXT

    GRA --> REL["relatorio.py<br/>Jinja2"]
    TXT --> REL
    REL --> HTML["HTML autocontido<br/>CSS + figuras base64"]
```

## 2. Modelo de módulos e responsabilidades

```mermaid
classDiagram
    class CONFIG {
        +dict REGIAO
        +dict PERIODO
        +String POLUENTE
        +String ARQUIVO_CSV
        +String DIR_SAIDA
    }

    class Carregamento {
        +carregar_focos()
        +validar_regiao()
        +validar_periodo()
        +filtrar_focos()
        +recorte_regiao_completo()
    }

    class Agregacoes {
        +serie_diaria()
        +panorama()
        +ranking_municipios()
        +ranking_estados()
        +intensidade()
        +correlacao()
        +dias_por_faixa()
    }

    class SISAM {
        +obter_serie()
        +estatisticas_pm()
    }

    class Mapas {
        +obter_geometrias()
        +mapa_focos()
    }

    class Graficos {
        +barras_diarias()
        +dupla_escala()
        +barras_ranking()
    }

    class Texto {
        +resumo_executivo()
        +texto_metodo()
        +texto_panorama()
        +texto_temporal()
        +texto_espacial()
        +texto_intensidade()
        +texto_qualidade_ar()
        +texto_alertas()
        +tabela_final()
    }

    class Relatorio {
        +nome_saida()
        +montar_html()
    }

    CONFIG --> Carregamento
    Carregamento --> Agregacoes
    Carregamento --> Mapas
    SISAM --> Agregacoes
    Agregacoes --> Texto
    SISAM --> Texto
    Agregacoes --> Graficos
    Mapas --> Graficos
    SISAM --> Graficos
    Texto --> Relatorio
    Graficos --> Relatorio
```

## 3. Sequência: execução do notebook

```mermaid
sequenceDiagram
    participant NB as Notebook
    participant C as carregamento
    participant A as agregacoes
    participant S as sisam
    participant M as mapa
    participant G as graficos
    participant T as texto
    participant R as relatorio

    NB->>C: carregar_focos(ARQUIVO_CSV)
    C-->>NB: DataFrame validado
    NB->>C: validar_regiao(), validar_periodo(), filtrar_focos()
    C-->>NB: focos + região + período

    NB->>A: série, panorama, rankings, intensidade
    A-->>NB: agregados e contexto
    NB->>S: obter_serie(região, período, poluente)
    alt SISAM disponível
        S-->>NB: série diária + faixas
        NB->>A: correlação e dias por faixa
    else SISAM indisponível
        S-->>NB: motivo e cobertura
    end

    NB->>M: mapa_focos()
    M-->>NB: PNG do mapa
    NB->>G: barras_diarias() / dupla_escala()
    G-->>NB: PNGs
    NB->>T: funções de texto NLG
    T-->>NB: parágrafos e tabelas
    NB->>R: montar_html(ctx, figuras)
    R-->>NB: relatório HTML autocontido
```

## 4. Estado: obtenção dos dados do SISAM

```mermaid
stateDiagram-v2
    [*] --> ConsultaPagina
    ConsultaPagina --> SerieObtida: página com série do município
    ConsultaPagina --> FallbackAPI: município divergente ou série vazia
    FallbackAPI --> SerieObtida: API retorna série
    ConsultaPagina --> CacheLocal: falha de rede
    CacheLocal --> SerieObtida: cache disponível
    ConsultaPagina --> Indisponivel: sem rede e sem cache
    CacheLocal --> Indisponivel: cache inválido
    SerieObtida --> RelatorioCompleto
    Indisponivel --> RelatorioComExplicacao
    RelatorioCompleto --> [*]
    RelatorioComExplicacao --> [*]
```

## 5. Como ler os diagramas

- **Componentes:** mostra a separação entre entrada, agregação, mapas,
  qualidade do ar e geração do HTML.
- **Módulos:** resume as responsabilidades de cada arquivo de `relatorio/`.
- **Sequência:** acompanha a ordem real do notebook: carregar, validar,
  agregar, consultar o SISAM, gerar figuras e montar o HTML.
- **Estado:** explica o comportamento do SISAM quando a página não responde,
  quando o município não confere ou quando não há cache.

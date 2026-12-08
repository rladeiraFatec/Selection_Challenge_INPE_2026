# Modelo conceitual

## Entidades

| Entidade | Descrição | Atributos |
|---|---|---|
| **Municipio** | Unidade territorial de consulta | `municipio_id` (PK), `nome`, `estado`, `bioma_predominante` |
| **Satelite** | Sensor que gerou a detecção | `codigo` (PK) |
| **Foco** | Detecção pontual de fogo ativo | `id` (PK), `data_hora_gmt`, `bioma`, `frp`, `risco_fogo`, `numero_dias_sem_chuva`, `precipitacao`, `municipio_id` (FK), `satelite` (FK), `evento_id` (FK), `geom` |
| **Evento** | Componente conexa de focos no espaço-tempo | `evento_id` (PK), `tipo`, `inicio`, `fim`, `duracao_h`, `n_focos`, `area_km2`, `frp_max`, `frp_soma`, `risco_fogo_max`, `municipio_id` (FK), `bioma`, `satelites`, `lat_centro`, `lon_centro`, `geom` |

## Relacionamentos

```mermaid
erDiagram
    MUNICIPIO ||--o{ FOCO : "contém"
    MUNICIPIO ||--o{ EVENTO : "sede"
    SATELITE  ||--o{ FOCO : "detecta"
    EVENTO    ||--o{ FOCO : "agrega"

    MUNICIPIO {
        int municipio_id PK
        string nome
        string estado
        string bioma_predominante
    }

    SATELITE {
        string codigo PK
    }

    FOCO {
        string id PK
        datetime data_hora_gmt
        string bioma
        float frp
        float risco_fogo
        float numero_dias_sem_chuva
        float precipitacao
        int municipio_id FK
        string satelite FK
        int evento_id FK
        string geom "POINT (WKT)"
    }

    EVENTO {
        int evento_id PK
        string tipo
        datetime inicio
        datetime fim
        float duracao_h
        int n_focos
        float area_km2
        float frp_max
        float frp_soma
        float risco_fogo_max
        int municipio_id FK
        string bioma
        string satelites
        float lat_centro
        float lon_centro
        string geom "MULTIPOLYGON (WKT)"
    }
```

Cardinalidades:

- **Municipio 1 — N Foco**: cada foco ocorre em um município.
- **Satelite 1 — N Foco**: cada foco é detectado por um sensor.
- **Evento 1 — N Foco**: um evento agrega um ou mais focos.
- **Municipio 1 — N Evento**: o município registrado é o do primeiro foco do evento (eventos podem cruzar divisas).

## Tabela auxiliar (derivada)

`cubo_resumo` **não é entidade do domínio** — é o cache dos resumos do cubo
espaço-temporal calculado com Xarray. Fica fora do diagrama ER de propósito.

| Tabela | Colunas | Papel |
|---|---|---|
| `cubo_resumo` | `chave` (PK), `valor` (JSON) | série diária, picos, top células e contagens por bioma |

Ela é reconstruída pela pipeline (`pipeline/cubo.py`) a cada carga e não
participa das relações de negócio.

## Critérios da representação

1. **Evento como unidade** — a contagem de focos não descreve extensão, duração nem intensidade de um incêndio.
2. **Grafo espaço-temporal** — dois focos se conectam a até 1,5 km e 24 h; o evento é a componente conexa.
3. **Vértices célula/dia** — detecções na mesma célula de 1 km no mesmo dia estão necessariamente dentro do limiar e podem ser consolidadas sem alterar a conectividade.
4. **Geometria por células de 1 km** — área comparável ao produto AQ1km do INPE; cada célula distinta vale 1 km².
5. **Separação agregado/isolado** — distingue incêndios extensos de detecções pontuais.

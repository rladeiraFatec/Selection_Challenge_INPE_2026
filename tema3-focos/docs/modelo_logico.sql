-- =====================================================================
-- Modelo lógico — Tema 3 (SQLite puro, geometria em WKT)
--
-- Implementado em data/focos.db. Este arquivo documenta o esquema
-- canônico; a aplicação usa exatamente estas tabelas.
-- =====================================================================

PRAGMA foreign_keys = ON;

CREATE TABLE municipios (
    municipio_id       INTEGER PRIMARY KEY,
    nome               TEXT NOT NULL,
    estado             TEXT NOT NULL,
    bioma_predominante TEXT
);

CREATE TABLE satelites (
    codigo TEXT PRIMARY KEY
);

CREATE TABLE eventos (
    evento_id      INTEGER PRIMARY KEY,
    tipo           TEXT NOT NULL CHECK (tipo IN ('agregado', 'isolado')),
    inicio         TEXT NOT NULL,
    fim            TEXT NOT NULL,
    duracao_h      REAL,
    n_focos        INTEGER NOT NULL CHECK (n_focos > 0),
    area_km2       REAL NOT NULL,
    frp_max        REAL,
    frp_soma       REAL,
    risco_fogo_max REAL,
    municipio_id   INTEGER REFERENCES municipios (municipio_id),
    bioma          TEXT,
    satelites      TEXT,
    lat_centro     REAL,
    lon_centro     REAL,
    geom           TEXT NOT NULL,              -- MULTIPOLYGON (WKT)
    CHECK (fim >= inicio)
);

CREATE TABLE focos (
    id                    TEXT PRIMARY KEY,
    data_hora_gmt         TEXT NOT NULL,
    satelite              TEXT REFERENCES satelites (codigo),
    municipio_id          INTEGER REFERENCES municipios (municipio_id),
    bioma                 TEXT,
    frp                   REAL,
    risco_fogo            REAL,
    numero_dias_sem_chuva REAL,
    precipitacao          REAL,
    evento_id             INTEGER REFERENCES eventos (evento_id),
    geom                  TEXT NOT NULL        -- POINT (lon lat)
);

-- Resumos do cubo espaço-temporal (Xarray), em JSON
CREATE TABLE cubo_resumo (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);

CREATE INDEX idx_focos_municipio   ON focos (municipio_id);
CREATE INDEX idx_focos_evento      ON focos (evento_id);
CREATE INDEX idx_eventos_municipio ON eventos (municipio_id);

-- ---------------------------------------------------------------------
-- Consultas de referência
-- ---------------------------------------------------------------------

-- Eventos de um município
-- SELECT e.*, m.nome AS municipio, m.estado
--   FROM eventos e
--   JOIN municipios m ON m.municipio_id = e.municipio_id
--  WHERE e.evento_id IN (SELECT evento_id FROM focos WHERE municipio_id = :id);

-- Focos de um evento
-- SELECT id, data_hora_gmt, satelite, frp
--   FROM focos WHERE evento_id = :evento_id;

-- Série diária de focos
-- SELECT substr(data_hora_gmt, 1, 10) AS dia, COUNT(*)
--   FROM focos WHERE municipio_id = :id
--  GROUP BY dia ORDER BY dia;

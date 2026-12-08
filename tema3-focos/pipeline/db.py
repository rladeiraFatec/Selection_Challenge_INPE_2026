"""Acesso ao banco SQLite (sem extensões espaciais: geometria em WKT)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
BANCO = BASE / "data" / "focos.db"


def conectar() -> sqlite3.Connection:
    """Abre a conexão com o SQLite e ativa a verificação de chaves estrangeiras."""
    conexao = sqlite3.connect(BANCO)
    conexao.execute("PRAGMA foreign_keys = ON")
    conexao.execute("PRAGMA journal_mode = WAL")
    conexao.execute("PRAGMA synchronous = NORMAL")
    return conexao


def criar_esquema(conexao: sqlite3.Connection) -> None:
    """Recria tabelas, índices e restrições do banco (execução idempotente)."""
    conexao.executescript(
        """
        DROP TABLE IF EXISTS focos;
        DROP TABLE IF EXISTS eventos;
        DROP TABLE IF EXISTS satelites;
        DROP TABLE IF EXISTS municipios;
        DROP TABLE IF EXISTS cubo_resumo;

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
            tipo           TEXT NOT NULL,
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
            geom           TEXT NOT NULL  -- MULTIPOLYGON (...)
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
            geom                  TEXT NOT NULL  -- POINT (lon lat)
        );

        CREATE INDEX idx_focos_municipio ON focos (municipio_id);
        CREATE INDEX idx_focos_evento    ON focos (evento_id);
        CREATE INDEX idx_eventos_municipio ON eventos (municipio_id);

        CREATE TABLE cubo_resumo (
            chave TEXT PRIMARY KEY,
            valor TEXT NOT NULL
        );
        """
    )
    conexao.commit()

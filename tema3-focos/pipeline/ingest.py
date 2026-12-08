"""Etapa 1: CSV mensal do INPE -> tabela `focos` no SQLite (geometria em WKT)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd

from pipeline import db

BASE = Path(__file__).resolve().parent.parent

COLUNAS_NUMERICAS = [
    "lat",
    "lon",
    "numero_dias_sem_chuva",
    "precipitacao",
    "risco_fogo",
    "frp",
]
COLUNAS_ID = ["municipio_id", "estado_id", "pais_id"]

PREPOSICOES = {"de", "da", "do", "das", "dos", "e"}


def capitalizar(texto: str) -> str:
    """Title case preservando preposições (ex.: 'São Félix do Xingu')."""
    return " ".join(
        parte if parte in PREPOSICOES else parte.capitalize()
        for parte in str(texto).lower().split()
    )


def localizar_csv() -> Path:
    """Descobre o CSV de entrada: argumento, variável FOCOS_CSV ou arquivo único em data/."""
    if len(sys.argv) > 1:
        return Path(sys.argv[1]).expanduser().resolve()

    if os.environ.get("FOCOS_CSV"):
        return Path(os.environ["FOCOS_CSV"]).expanduser().resolve()

    candidatos = sorted((BASE / "data").glob("focos_mensal_br_*.csv"))
    if len(candidatos) == 1:
        return candidatos[0]

    if not candidatos:
        raise SystemExit(
            "Nenhum CSV encontrado em data/. Baixe o arquivo mensal do INPE "
            "(data.inpe.br/queimadas) ou informe o caminho como argumento."
        )

    nomes = ", ".join(c.name for c in candidatos)
    raise SystemExit(f"Há mais de um CSV em data/ ({nomes}). Informe qual usar.")


def carregar_csv(caminho: Path) -> pd.DataFrame:
    """Lê o CSV do INPE e normaliza os tipos numéricos e de data."""
    df = pd.read_csv(caminho, low_memory=False)

    for coluna in df.columns:
        tipo = str(df[coluna].dtype)
        if tipo == "object" or tipo.startswith("str"):
            df[coluna] = df[coluna].str.strip()

    for coluna in COLUNAS_NUMERICAS + COLUNAS_ID:
        df[coluna] = pd.to_numeric(df[coluna], errors="coerce")

    df["data_hora_gmt"] = pd.to_datetime(df["data_hora_gmt"], errors="coerce")
    return df


def limpar(df: pd.DataFrame) -> pd.DataFrame:
    """Valida coordenadas, restringe ao Brasil e remove registros inválidos ou duplicados."""
    df = df.dropna(subset=["lat", "lon", "data_hora_gmt"])
    df = df[(df["lat"].between(-34.0, 6.0)) & (df["lon"].between(-74.0, -32.0))]
    df = df[df["pais"].str.upper() == "BRASIL"]
    df = df.drop_duplicates(subset=["id"])

    df["frp"] = df["frp"].fillna(-1.0)
    df["risco_fogo"] = df["risco_fogo"].fillna(0.0)
    df["municipio"] = df["municipio"].map(capitalizar)
    df["estado"] = df["estado"].map(capitalizar)

    print(f"[ingest] focos após limpeza: {len(df):,}")
    return df


def gravar(df: pd.DataFrame) -> None:
    """Popula municipios, satelites e focos no SQLite a partir do DataFrame limpo."""
    municipios = (
        df.groupby("municipio_id")
        .agg(
            nome=("municipio", "first"),
            estado=("estado", "first"),
            bioma_predominante=("bioma", lambda s: s.mode().iat[0] if len(s.mode()) else None),
        )
        .reset_index()
    )
    satelites = sorted(df["satelite"].dropna().unique().tolist())

    registros = [
        (
            linha.id,
            linha.data_hora_gmt.strftime("%Y-%m-%d %H:%M:%S"),
            linha.satelite,
            int(linha.municipio_id),
            linha.bioma,
            float(linha.frp),
            float(linha.risco_fogo),
            None if pd.isna(linha.numero_dias_sem_chuva) else float(linha.numero_dias_sem_chuva),
            None if pd.isna(linha.precipitacao) else float(linha.precipitacao),
            f"POINT ({linha.lon:.6f} {linha.lat:.6f})",
        )
        for linha in df.itertuples()
    ]

    conexao = db.conectar()
    db.criar_esquema(conexao)

    conexao.executemany(
        "INSERT INTO municipios (municipio_id, nome, estado, bioma_predominante) "
        "VALUES (?, ?, ?, ?)",
        [
            (int(l.municipio_id), l.nome, l.estado, l.bioma_predominante)
            for l in municipios.itertuples()
        ],
    )
    conexao.executemany(
        "INSERT INTO satelites (codigo) VALUES (?)",
        [(codigo,) for codigo in satelites],
    )
    conexao.executemany(
        """
        INSERT INTO focos (
            id, data_hora_gmt, satelite, municipio_id, bioma, frp, risco_fogo,
            numero_dias_sem_chuva, precipitacao, geom
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        registros,
    )
    conexao.commit()
    conexao.close()

    print(
        f"[ingest] gravado: {db.BANCO} "
        f"({len(registros):,} focos, {len(municipios):,} municípios, "
        f"{len(satelites)} satélites)"
    )


def main() -> None:
    """Executa a etapa de ingestão completa: localizar, carregar, limpar e gravar."""
    caminho = localizar_csv()
    print(f"[ingest] arquivo: {caminho}")
    df = limpar(carregar_csv(caminho))
    print(f"[ingest] período: {df['data_hora_gmt'].min()} a {df['data_hora_gmt'].max()}")
    gravar(df)


if __name__ == "__main__":
    main()

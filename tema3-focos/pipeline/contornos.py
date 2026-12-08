"""Contornos municipais (malha do IBGE) para os municípios com mais focos.

Uso:
    python pipeline/contornos.py caminho/para/BR_Municipios_2025.zip
"""

from __future__ import annotations

import sys
from pathlib import Path

import geopandas as gpd

from pipeline import db

BASE = Path(__file__).resolve().parent.parent
SAIDA = BASE / "data" / "municipios.geojson"

MIN_FOCOS = 100
SIMPLIFICACAO = 0.01


def main(malha: Path) -> None:
    """Gera o GeoJSON com os contornos dos municípios de maior incidência de focos."""
    conexao = db.conectar()
    linhas = conexao.execute(
        "SELECT municipio_id, COUNT(*) FROM focos GROUP BY municipio_id"
    ).fetchall()
    conexao.close()

    selecionados = {str(m) for m, n in linhas if n >= MIN_FOCOS}

    municipios = gpd.read_file(f"zip://{malha}")
    municipios["CD_MUN"] = municipios["CD_MUN"].astype(str).str.zfill(7)
    municipios = municipios[municipios["CD_MUN"].isin(selecionados)].to_crs(4326)

    municipios["geometry"] = municipios.geometry.simplify(SIMPLIFICACAO)
    municipios = municipios.rename(
        columns={"CD_MUN": "municipio_id", "NM_MUN": "nome", "SIGLA_UF": "uf"}
    )[["municipio_id", "nome", "uf", "AREA_KM2", "geometry"]]

    if SAIDA.exists():
        SAIDA.unlink()

    municipios.to_file(SAIDA, driver="GeoJSON")
    print(f"[contornos] {len(municipios)} municípios gravados em {SAIDA}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("uso: python pipeline/contornos.py CAMINHO_BR_Municipios_2025.zip")
    main(Path(sys.argv[1]).expanduser().resolve())

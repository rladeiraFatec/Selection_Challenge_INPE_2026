"""Etapa 3: cubo espaço-temporal com Xarray (grade de 1 km, dia a dia).

O cubo é montado na mesma grade métrica dos eventos (EPSG:5880, células de
1 km) e reduzido a cada dia, para não manter 30 dias densos em memória:

- série diária  = soma no espaço
- mapa mensal   = soma no tempo
- top células   = células de maior densidade

O resultado é gravado como JSON na tabela `cubo_resumo` do SQLite.

Autor: Ricardo Ladeira
"""

from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd
import xarray as xr
from pyproj import Transformer

from pipeline import db
from pipeline.eventos import PARA_GEOGRAFICO, PARA_METRICO, carregar_focos

LADO_CELULA_M = 1_000
TOP_CELULAS = 10


def main() -> None:
    """Monta o cubo Xarray dia × célula de 1 km e grava os resumos no SQLite."""
    inicio = time.perf_counter()

    df = carregar_focos()
    x, y = PARA_METRICO.transform(df["lon"].to_numpy(), df["lat"].to_numpy())
    x = np.asarray(x)
    y = np.asarray(y)

    ix = np.floor(x / LADO_CELULA_M).astype(np.int64)
    iy = np.floor(y / LADO_CELULA_M).astype(np.int64)

    ix0, iy0 = int(ix.min()), int(iy.min())
    ix = ix - ix0
    iy = iy - iy0
    nx = int(ix.max()) + 1
    ny = int(iy.max()) + 1

    dias = np.sort(df["instante"].dt.floor("D").unique())
    dia_do_foco = df["instante"].dt.floor("D").to_numpy()

    # Coordenadas dos centros das células na grade métrica
    x_centro = (ix0 + np.arange(nx) + 0.5) * LADO_CELULA_M
    y_centro = (iy0 + np.arange(ny) + 0.5) * LADO_CELULA_M

    soma_mensal = xr.DataArray(
        np.zeros((ny, nx), dtype=np.int32),
        coords={"y": y_centro, "x": x_centro},
        dims=("y", "x"),
        name="focos",
    )

    serie = []

    for dia in dias:
        mascara = dia_do_foco == dia
        grade, _, _ = np.histogram2d(
            iy[mascara],
            ix[mascara],
            bins=[np.arange(ny + 1), np.arange(nx + 1)],
        )

        cubo_dia = xr.DataArray(
            grade.astype(np.int16),
            coords={"y": y_centro, "x": x_centro},
            dims=("y", "x"),
            name="focos",
            attrs={"dia": str(dia)[:10], "resolucao_m": LADO_CELULA_M},
        )

        serie.append(
            {"dia": str(dia)[:10], "focos": int(cubo_dia.sum().item())}
        )
        soma_mensal = soma_mensal + cubo_dia.astype(np.int32)

    serie_diaria = xr.DataArray(
        [item["focos"] for item in serie],
        coords={"dia": [item["dia"] for item in serie]},
        dims="dia",
        name="focos",
    )

    # Série diária por bioma, também como DataArray (dia x bioma)
    tabela = (
        df.assign(dia=df["instante"].dt.strftime("%Y-%m-%d"))
        .groupby(["dia", "bioma"])
        .size()
        .unstack(fill_value=0)
    )
    por_bioma_da = xr.DataArray(
        tabela.values,
        coords={"dia": tabela.index.values, "bioma": tabela.columns.values},
        dims=("dia", "bioma"),
        name="focos",
    )

    por_bioma = []
    for bioma in por_bioma_da["bioma"].values:
        serie_bioma = por_bioma_da.sel(bioma=bioma)
        indice_pico = int(serie_bioma.argmax())
        por_bioma.append(
            {
                "bioma": str(bioma),
                "pico": {
                    "dia": str(serie_bioma["dia"].values[indice_pico]),
                    "focos": int(serie_bioma.values[indice_pico]),
                },
                "serie_diaria": [
                    {"dia": str(dia), "focos": int(valor)}
                    for dia, valor in zip(
                        serie_bioma["dia"].values, serie_bioma.values
                    )
                ],
            }
        )

    valores = soma_mensal.values
    ordem = np.argsort(valores.ravel())[::-1][:TOP_CELULAS]

    top = []
    for indice in ordem:
        quantidade = int(valores.ravel()[indice])
        if quantidade == 0:
            break

        j, i = np.unravel_index(int(indice), valores.shape)
        lon, lat = PARA_GEOGRAFICO.transform(float(x_centro[i]), float(y_centro[j]))
        top.append({"lat": round(lat, 5), "lon": round(lon, 5), "focos": quantidade})

    resumo = {
        "resolucao_m": LADO_CELULA_M,
        "dias": len(serie),
        "serie_diaria": serie,
        "pico": max(serie, key=lambda item: item["focos"]),
        "por_bioma": por_bioma,
        "celulas_ocupadas": int((soma_mensal.values > 0).sum()),
        "densidade_max": int(soma_mensal.max().item()),
        "top_celulas": top,
    }

    conexao = db.conectar()
    conexao.execute(
        "CREATE TABLE IF NOT EXISTS cubo_resumo (chave TEXT PRIMARY KEY, valor TEXT NOT NULL)"
    )
    conexao.execute(
        "INSERT OR REPLACE INTO cubo_resumo (chave, valor) VALUES ('resumo', ?)",
        (json.dumps(resumo, ensure_ascii=False),),
    )
    conexao.commit()
    conexao.close()

    print(
        f"[cubo] {len(serie)} dias, grade {ny}x{nx} ({ny * nx:,} células), "
        f"{resumo['celulas_ocupadas']:,} ocupadas"
    )
    print(
        f"[cubo] pico: {resumo['pico']['focos']:,} focos em {resumo['pico']['dia']} | "
        f"densidade máxima: {resumo['densidade_max']:,} focos/célula"
    )
    print(f"[cubo] concluído em {time.perf_counter() - inicio:.1f}s")


if __name__ == "__main__":
    main()

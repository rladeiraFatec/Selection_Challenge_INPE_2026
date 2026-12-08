"""Etapa 2: focos -> eventos de fogo (grafo espaço-temporal) -> SQLite em WKT.

Vértices do grafo: células de 1 km por dia (ver README).
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
from pyproj import Transformer
from shapely import STRtree, wkt
from shapely.ops import transform as transformar_geometria

from pipeline import db

BASE = Path(__file__).resolve().parent.parent

RAIO_M = 1_500.0
JANELA_H = 24.0
LADO_CELULA_M = 1_000
CRS_METRICO = "EPSG:5880"

PARA_METRICO = Transformer.from_crs("EPSG:4326", CRS_METRICO, always_xy=True)
PARA_GEOGRAFICO = Transformer.from_crs(CRS_METRICO, "EPSG:4326", always_xy=True)


def carregar_focos() -> pd.DataFrame:
    """Lê os focos do SQLite e reconstrói lat/lon a partir da geometria WKT."""
    conexao = db.conectar()
    df = pd.read_sql_query(
        """
        SELECT id, data_hora_gmt, satelite, municipio_id, bioma,
               frp, risco_fogo, geom
        FROM focos
        """,
        conexao,
    )
    conexao.close()

    geometrias = wkt.loads(df["geom"].to_numpy())
    df["lon"] = shapely.get_x(geometrias)
    df["lat"] = shapely.get_y(geometrias)
    df["instante"] = pd.to_datetime(df["data_hora_gmt"])

    return df


def agregar_nos(x: np.ndarray, y: np.ndarray, instantes_s: np.ndarray):
    """Consolida focos em nós (célula de 1 km, dia)."""
    ix = np.floor(x / LADO_CELULA_M).astype(np.int64)
    iy = np.floor(y / LADO_CELULA_M).astype(np.int64)
    dia = (instantes_s // 86_400.0).astype(np.int64)

    _, inverso = np.unique(
        np.column_stack([ix, iy, dia]), axis=0, return_inverse=True
    )
    inverso = inverso.ravel()

    n_nos = int(inverso.max()) + 1
    contagem = np.bincount(inverso, minlength=n_nos)

    x_no = np.bincount(inverso, weights=x, minlength=n_nos) / contagem
    y_no = np.bincount(inverso, weights=y, minlength=n_nos) / contagem

    t_min = np.full(n_nos, np.inf)
    t_max = np.full(n_nos, -np.inf)
    np.minimum.at(t_min, inverso, instantes_s)
    np.maximum.at(t_max, inverso, instantes_s)

    print(f"[eventos] focos: {len(x):,} -> nós (célula/dia): {n_nos:,}")
    return inverso, np.column_stack([x_no, y_no]), t_min, t_max, ix, iy


def construir_grafo(centros, t_min, t_max):
    """Monta a lista de adjacências (CSR) ligando nós vizinhos no espaço e no tempo."""
    n = len(centros)
    geometrias = shapely.points(centros)
    arvore = STRtree(geometrias)
    origem, destino = arvore.query(geometrias, predicate="dwithin", distance=RAIO_M)

    lacuna = np.maximum.reduce(
        [
            np.zeros(len(origem)),
            t_min[destino] - t_max[origem],
            t_min[origem] - t_max[destino],
        ]
    )
    validos = (origem < destino) & (lacuna <= JANELA_H * 3600.0)

    i = origem[validos].astype(np.int64)
    j = destino[validos].astype(np.int64)
    del origem, destino, lacuna, validos, geometrias, arvore

    print(f"[eventos] arestas: {len(i):,}")

    origem_todos = np.concatenate([i, j])
    destino_todos = np.concatenate([j, i])
    ordem = np.argsort(origem_todos, kind="stable")

    indices = destino_todos[ordem].astype(np.int32)
    indptr = np.zeros(n + 1, dtype=np.int64)
    np.cumsum(np.bincount(origem_todos, minlength=n), out=indptr[1:])
    return indptr, indices


def componentes_conexas(indptr, indices):
    """Rotula as componentes conexas do grafo com BFS iterativa (fila)."""
    n = len(indptr) - 1
    rotulo = np.full(n, -1, dtype=np.int64)
    fila = np.empty(n, dtype=np.int64)
    componente = 0

    for raiz in range(n):
        if rotulo[raiz] != -1:
            continue

        rotulo[raiz] = componente
        inicio, fim = 0, 1
        fila[0] = raiz

        while inicio < fim:
            atual = int(fila[inicio])
            inicio += 1
            for vizinho in indices[indptr[atual]:indptr[atual + 1]]:
                if rotulo[vizinho] == -1:
                    rotulo[vizinho] = componente
                    fila[fim] = vizinho
                    fim += 1

        componente += 1

    print(f"[eventos] componentes conectadas: {componente:,}")
    return rotulo


def geometria_das_celulas(ix: np.ndarray, iy: np.ndarray) -> shapely.Geometry:
    """Une as células de 1 km ocupadas e devolve um MultiPolygon."""
    x0 = ix * LADO_CELULA_M
    y0 = iy * LADO_CELULA_M
    caixas = shapely.box(x0, y0, x0 + LADO_CELULA_M, y0 + LADO_CELULA_M)
    geometria = shapely.union_all(caixas)
    if geometria.geom_type == "Polygon":
        geometria = shapely.MultiPolygon([geometria])
    return geometria


def montar(df: pd.DataFrame):
    """Executa o agrupamento e calcula os atributos agregados de cada evento."""
    x, y = PARA_METRICO.transform(df["lon"].to_numpy(), df["lat"].to_numpy())
    x = np.asarray(x)
    y = np.asarray(y)

    instantes_s = (
        df["instante"].to_numpy().astype("datetime64[s]").astype(np.int64)
    ).astype(np.float64)

    inverso, centros, t_min, t_max, ix, iy = agregar_nos(x, y, instantes_s)
    indptr, indices = construir_grafo(centros, t_min, t_max)
    rotulo_no = componentes_conexas(indptr, indices)

    df["evento_id"] = rotulo_no[inverso]

    df["frp_val"] = df["frp"].where(df["frp"] >= 0)
    agregado = df.groupby("evento_id", sort=True).agg(
        inicio=("instante", "min"),
        fim=("instante", "max"),
        n_focos=("id", "size"),
        frp_max=("frp_val", "max"),
        frp_soma=("frp_val", "sum"),
        frp_validos=("frp_val", "count"),
        risco_fogo_max=("risco_fogo", "max"),
        municipio_id=("municipio_id", "first"),
        bioma=("bioma", "first"),
    )

    ordem = np.argsort(df["evento_id"].to_numpy(), kind="stable")
    limites = np.searchsorted(
        df["evento_id"].to_numpy()[ordem], np.arange(len(agregado) + 1)
    )
    ix_ord, iy_ord = ix[ordem], iy[ordem]

    geometrias, areas, centros_geo = [], [], []
    for evento in range(len(agregado)):
        fatia = slice(limites[evento], limites[evento + 1])
        celulas = ix_ord[fatia] * np.int64(2**32) + (
            iy_ord[fatia] & np.int64(0xFFFFFFFF)
        )
        _, primeira = np.unique(celulas, return_index=True)
        primeira = np.sort(primeira)

        geometria = geometria_das_celulas(ix_ord[fatia][primeira], iy_ord[fatia][primeira])
        centro = transformar_geometria(PARA_GEOGRAFICO.transform, geometria.centroid)

        geometrias.append(transformar_geometria(PARA_GEOGRAFICO.transform, geometria))
        areas.append(float(len(primeira)))
        centros_geo.append((centro.y, centro.x))

    agregado["area_km2"] = areas
    agregado["satelites"] = df.groupby("evento_id")["satelite"].agg(
        lambda s: ", ".join(sorted(set(s)))
    )
    agregado["duracao_h"] = (
        (agregado["fim"] - agregado["inicio"]).dt.total_seconds() / 3600.0
    ).round(1)
    agregado["tipo"] = np.where(agregado["n_focos"] > 1, "agregado", "isolado")
    agregado["frp_max"] = np.where(agregado["frp_validos"] > 0, agregado["frp_max"], -1.0)
    agregado["frp_soma"] = np.where(agregado["frp_validos"] > 0, agregado["frp_soma"], -1.0)
    agregado["lat_centro"] = [c[0] for c in centros_geo]
    agregado["lon_centro"] = [c[1] for c in centros_geo]
    agregado["evento_id"] = agregado.index.astype(int)

    return agregado, geometrias, df["evento_id"].to_numpy(), df["id"].to_numpy()


def gravar(agregado, geometrias: list, eventos_por_foco, ids_foco) -> None:
    """Grava os eventos no SQLite e atualiza o evento_id de cada foco."""
    conexao = db.conectar()
    conexao.execute("DELETE FROM eventos")

    registros = [
        (
            int(linha.evento_id),
            linha.tipo,
            linha.inicio.strftime("%Y-%m-%d %H:%M:%S"),
            linha.fim.strftime("%Y-%m-%d %H:%M:%S"),
            float(linha.duracao_h),
            int(linha.n_focos),
            float(linha.area_km2),
            float(linha.frp_max),
            float(linha.frp_soma),
            float(linha.risco_fogo_max),
            int(linha.municipio_id),
            linha.bioma,
            linha.satelites,
            float(linha.lat_centro),
            float(linha.lon_centro),
            geometrias[i].wkt,
        )
        for i, linha in enumerate(agregado.itertuples())
    ]
    conexao.executemany(
        """
        INSERT INTO eventos (
            evento_id, tipo, inicio, fim, duracao_h, n_focos, area_km2,
            frp_max, frp_soma, risco_fogo_max, municipio_id, bioma,
            satelites, lat_centro, lon_centro, geom
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        registros,
    )

    # Mantém a ligação foco -> evento
    conexao.executemany(
        "UPDATE focos SET evento_id = ? WHERE id = ?",
        [
            (int(eventos_por_foco[i]), str(ids_foco[i]))
            for i in range(len(eventos_por_foco))
        ],
    )

    conexao.commit()
    conexao.close()
    print(f"[eventos] gravados {len(registros):,} eventos em {db.BANCO}")


def main() -> None:
    """Executa a etapa de agrupamento completa: ler, montar e gravar."""
    inicio = time.perf_counter()
    df = carregar_focos()
    agregado, geometrias, eventos_por_foco, ids_foco = montar(df)
    gravar(agregado, geometrias, eventos_por_foco, ids_foco)
    print(f"[eventos] concluído em {time.perf_counter() - inicio:.1f}s")


if __name__ == "__main__":
    main()

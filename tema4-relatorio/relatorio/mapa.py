"""Mapa estático de focos de calor (geopandas + matplotlib).

Contornos municipais: API de geometrias do SISAM/INPE
(``/api/geom/municipios/{uf}``), com cache local em GeoJSON. Se a rede falhar
e não houver cache, o mapa é gerado apenas com os pontos e a extensão
geográfica (o relatório registra a limitação).

O mapa é salvo em PNG e embutido no HTML autocontido.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
from matplotlib.patches import Patch, Rectangle
from pyproj import Geod

from .carregamento import nome_display

_GEOD = Geod(ellps="WGS84")
_URL_GEOM = "https://data.inpe.br/queimadas/sisam/api/geom/municipios/{uf}"


def obter_geometrias(uf: str, cache_dir: str | Path, timeout: int = 30) -> tuple[gpd.GeoDataFrame | None, dict]:
    """Baixa (ou lê do cache) os contornos municipais da UF.

    Devolve (GeoDataFrame ou None, metadados de origem/atualização).
    """
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache = cache_dir / f"municipios_{uf.upper()}.geojson"
    meta = {"uf": uf.upper(), "arquivo_cache": str(cache)}
    try:
        resp = requests.get(_URL_GEOM.format(uf=uf.upper()), timeout=timeout)
        resp.raise_for_status()
        dados = resp.json()
        if dados.get("type") != "FeatureCollection" or not dados.get("features"):
            raise ValueError("resposta de geometrias sem features")
        cache.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
        meta.update({"origem": "download", "obtido_em": datetime.now(timezone.utc).isoformat()})
    except Exception as exc:  # rede falhou: tenta o cache
        if cache.exists():
            meta.update({"origem": "cache",
                         "obtido_em": datetime.fromtimestamp(cache.stat().st_mtime, timezone.utc).isoformat(),
                         "aviso": f"download falhou ({type(exc).__name__}); usado cache local"})
        else:
            meta.update({"origem": "indisponivel", "aviso": f"sem rede e sem cache ({type(exc).__name__})"})
            return None, meta
    gdf = gpd.read_file(cache)
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4326")
    gdf["CD_MUN"] = gdf["CD_MUN"].astype(str)
    return gdf, meta


def _barra_escala(ax, largura_graus: float):
    """Barra de escala no canto inferior direito, com comprimento 'redondo' em km."""
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    lat0 = y0 + 0.04 * (y1 - y0)
    km_por_grau = 111.32 * np.cos(np.radians(lat0))
    alvo_km = (x1 - x0) * km_por_grau * 0.22
    candidatos = [1, 2, 5, 10, 20, 50, 100, 200, 500]
    km = min(candidatos, key=lambda c: abs(c - alvo_km))
    lon0 = x1 - 0.26 * (x1 - x0)
    lon1, _, _ = _GEOD.fwd(lon0, lat0, 90.0, km * 1000.0)
    ax.plot([lon0, lon1], [lat0, lat0], color="black", linewidth=2.5, solid_capstyle="butt")
    ax.text((lon0 + lon1) / 2, lat0, f" {km} km", ha="center", va="bottom", fontsize=8)


def _pontos_frp(ax, focos: pd.DataFrame, tamanho: float, alpha: float):
    """Pontos coloridos pelo FRP (cinza quando FRP ausente). Devolve os scatters."""
    frp = pd.to_numeric(focos["frp"], errors="coerce") if "frp" in focos else pd.Series(np.nan, index=focos.index)
    com_frp = frp.notna()
    scatters = []
    if com_frp.any():
        sc = ax.scatter(focos.loc[com_frp, "lon"], focos.loc[com_frp, "lat"],
                        c=frp[com_frp].to_numpy(), cmap="inferno", s=tamanho, alpha=alpha,
                        vmin=float(frp.min()), vmax=float(frp.max()),
                        edgecolors="none", label="Foco (cor = FRP)")
        scatters.append(sc)
    if (~com_frp).any():
        sc = ax.scatter(focos.loc[~com_frp, "lon"], focos.loc[~com_frp, "lat"],
                        c="#9e9e9e", s=tamanho, alpha=alpha, edgecolors="none",
                        label="Foco (FRP indisponível)")
        scatters.append(sc)
    return scatters, frp


def mapa_focos(focos: pd.DataFrame, regiao_info: dict, periodo: dict,
               gdf: gpd.GeoDataFrame | None, caminho: str | Path) -> dict:
    """Gera o mapa de focos da região no período e salva em PNG.

    - município: contorno do município em destaque, fundo da UF em cinza,
      pontos coloridos pelo FRP (quando disponível);
    - estado: municípios coloridos pela contagem de focos (choropleth),
      pontos sobrepostos e rótulo dos municípios líderes.
    """
    caminho = Path(caminho)
    titulo_periodo = f"{periodo['inicio'].strftime('%d/%m/%Y')} a {periodo['fim'].strftime('%d/%m/%Y')}"
    nome = regiao_info["nome_display"]
    uf = regiao_info["uf"]
    n = len(focos)
    fig, ax = plt.subplots(figsize=(9.2, 7.4))
    info = {"caminho": caminho, "contornos": gdf is not None}
    scatters = []
    frp = None
    eh_estado = regiao_info["tipo"] == "estado"

    if gdf is not None and len(gdf):
        if not eh_estado:
            gdf.plot(ax=ax, facecolor="#f2f2f2", edgecolor="#c9c9c9", linewidth=0.5)
            alvo = gdf[gdf["CD_MUN"] == regiao_info["municipio_id"]]
            if alvo.empty:
                alvo = gdf
            alvo.plot(ax=ax, facecolor="#fff3e0", edgecolor="#e65100", linewidth=1.4)
            xmin, ymin, xmax, ymax = alvo.total_bounds
        else:
            contagem = focos.groupby("municipio_id").size()
            gdf = gdf.assign(n_focos=gdf["CD_MUN"].map(contagem).fillna(0).astype(int))
            positivos = gdf.loc[gdf["n_focos"] > 0, "n_focos"]
            if len(positivos):
                quantis = np.unique(np.quantile(positivos, [0, 0.25, 0.5, 0.75, 0.9, 1.0]))
                bins = np.unique(np.concatenate(([0], np.ceil(quantis).astype(int))))
                if len(bins) < 3:
                    bins = np.array([0, max(1, int(positivos.max()) // 2), int(positivos.max()) + 1])
                cmap = plt.get_cmap("YlOrRd")
                cores = [matplotlib.colors.to_hex(c) for c in cmap(np.linspace(0.25, 0.95, len(bins) - 1))]
                idx = np.digitize(gdf["n_focos"], bins[1:-1], right=True)
                gdf = gdf.assign(_cor=[cores[i] if v > 0 else "#eceff1"
                                       for i, v in zip(idx, gdf["n_focos"])])
                for cor, grupo in gdf.groupby("_cor", sort=False):
                    grupo.plot(ax=ax, facecolor=cor, edgecolor="#8d8d8d", linewidth=0.4)
                legendas = [Patch(facecolor="#eceff1", edgecolor="#8d8d8d", label="0 focos")]
                for i in range(len(bins) - 1):
                    de = int(bins[i]) + 1
                    rotulo = f"{de}–{int(bins[i + 1])}" if i < len(bins) - 2 else f"≥ {de}"
                    legendas.append(Patch(facecolor=cores[i], edgecolor="#8d8d8d", label=rotulo))
                ax.legend(handles=legendas, title="Focos por município", loc="lower left",
                          fontsize=8, title_fontsize=9)
                nomes = focos.drop_duplicates("municipio_id").set_index("municipio_id")["municipio"]
                import matplotlib.patheffects as pe
                for _, linha in gdf.nlargest(5, "n_focos").iterrows():
                    rotulo = nome_display(nomes.get(linha["CD_MUN"], ""))
                    if rotulo:
                        pt = linha.geometry.representative_point()
                        ax.annotate(rotulo, (pt.x, pt.y), fontsize=7.5, ha="center", color="#212121",
                                    path_effects=[pe.withStroke(linewidth=2.5, foreground="white")])
            xmin, ymin, xmax, ymax = gdf.total_bounds
        margem = max(0.06, 0.12 * max(xmax - xmin, ymax - ymin))
        ax.set_xlim(xmin - margem, xmax + margem)
        ax.set_ylim(ymin - margem, ymax + margem)
    else:
        # Sem contornos: pontos + retângulo da extensão geográfica.
        xmin, xmax = focos["lon"].min(), focos["lon"].max()
        ymin, ymax = focos["lat"].min(), focos["lat"].max()
        margem = max(0.05, 0.1 * max(xmax - xmin, ymax - ymin))
        ax.add_patch(Rectangle((xmin - margem / 2, ymin - margem / 2),
                               (xmax - xmin) + margem, (ymax - ymin) + margem,
                               fill=False, edgecolor="#e65100", linewidth=1.2, linestyle="--"))
        ax.set_xlim(xmin - margem, xmax + margem)
        ax.set_ylim(ymin - margem, ymax + margem)
        ax.text(0.02, 0.02, "Contornos municipais indisponíveis (sem rede/cache)",
                transform=ax.transAxes, fontsize=8, color="#616161")

    scatters, frp = _pontos_frp(ax, focos, tamanho=4 if eh_estado else 9,
                                alpha=0.35 if eh_estado else 0.85)
    if frp is not None and frp.notna().any() and not eh_estado:
        cb = fig.colorbar(scatters[0], ax=ax, shrink=0.7, pad=0.02)
        cb.set_label("FRP — potência radiativa do fogo (MW)", fontsize=9)

    titulo = f"Focos de calor — {nome} ({uf})\n{titulo_periodo} · {n:,.0f} focos".replace(",", ".")
    ax.set_title(titulo, fontsize=12)
    ax.set_xlabel("Longitude")
    ax.set_ylabel("Latitude")
    ax.grid(True, alpha=0.25, linewidth=0.5)
    ax.tick_params(labelsize=8)
    _barra_escala(ax, ax.get_xlim()[1] - ax.get_xlim()[0])
    fig.tight_layout()
    fig.savefig(caminho, dpi=150)
    plt.close(fig)
    return info

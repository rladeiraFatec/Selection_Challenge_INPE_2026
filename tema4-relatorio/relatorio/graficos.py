"""Figuras estáticas (matplotlib) para o relatório.

As figuras são salvas em PNG e embutidas no HTML como data URI, de modo que
o relatório abre sozinho, offline. Rótulos e datas em pt-BR, sem depender de
locale do sistema.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

plt.rcParams.update({
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "axes.grid": True,
    "grid.alpha": 0.3,
    "grid.linewidth": 0.6,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "font.size": 10,
    "axes.titlesize": 12,
    "axes.titleweight": "bold",
})

_COR_FOCOS = "#d84315"
_COR_PM25 = "#1565c0"


def _fmt_data_br(valor: date) -> str:
    return valor.strftime("%d/%m")


def _eixo_datas(ax, serie: pd.Series):
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=max(1, len(serie) // 12)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
    for rotulo in ax.get_xticklabels():
        rotulo.set_rotation(45)
        rotulo.set_ha("right")


def barras_diarias(serie: pd.Series, dia_pico: date, caminho: str | Path, titulo: str) -> Path:
    """Gráfico de barras da contagem diária de focos, com o dia de pico destacado."""
    fig, ax = plt.subplots(figsize=(10, 4.2))
    cores = [_COR_FOCOS if d.date() != dia_pico else "#4a148c" for d in serie.index]
    ax.bar(serie.index, serie.values, color=cores, width=0.72)
    ax.annotate(f"pico: {int(serie.max())} focos\n{dia_pico.strftime('%d/%m/%Y')}",
                xy=(pd.Timestamp(dia_pico), serie.max()),
                xytext=(8, 6), textcoords="offset points",
                fontsize=9, color="#4a148c", fontweight="bold")
    ax.set_ylabel("Focos de calor por dia")
    ax.set_title(titulo)
    ax.set_ylim(0, max(serie.max() * 1.18, 1))
    _eixo_datas(ax, serie)
    fig.tight_layout()
    caminho = Path(caminho)
    fig.savefig(caminho, dpi=140)
    plt.close(fig)
    return caminho


def dupla_escala(serie_focos: pd.Series, serie_pm25: pd.Series, caminho: str | Path,
                 titulo: str, unidade_pm: str = "µg/m³") -> Path:
    """Barras de focos (eixo esquerdo) e linha de PM2.5 (eixo direito), por dia."""
    fig, ax = plt.subplots(figsize=(10, 4.4))
    ax.bar(serie_focos.index, serie_focos.values, color=_COR_FOCOS, width=0.68,
           alpha=0.85, label="Focos de calor (dia)")
    ax.set_ylabel("Focos de calor por dia", color=_COR_FOCOS)
    ax.tick_params(axis="y", labelcolor=_COR_FOCOS)
    ax.set_ylim(0, max(serie_focos.max() * 1.2, 1))
    ax.grid(axis="x", visible=False)

    ax2 = ax.twinx()
    pm = serie_pm25.reindex(serie_focos.index)
    ax2.plot(pm.index, pm.values, color=_COR_PM25, linewidth=2.0, marker="o",
             markersize=3, label=f"PM2.5 ({unidade_pm})")
    ax2.set_ylabel(f"PM2.5 — reanálise SISAM ({unidade_pm})", color=_COR_PM25)
    ax2.tick_params(axis="y", labelcolor=_COR_PM25)
    ax2.spines["right"].set_visible(True)
    ax2.grid(False)
    if pm.notna().any():
        ax2.set_ylim(0, float(pm.max()) * 1.25)

    linhas1, rotulos1 = ax.get_legend_handles_labels()
    linhas2, rotulos2 = ax2.get_legend_handles_labels()
    ax.legend(linhas1 + linhas2, rotulos1 + rotulos2, loc="upper left", framealpha=0.9)
    ax.set_title(titulo)
    _eixo_datas(ax, serie_focos)
    fig.tight_layout()
    caminho = Path(caminho)
    fig.savefig(caminho, dpi=140)
    plt.close(fig)
    return caminho


def barras_ranking(lista: list[dict], caminho: str | Path, titulo: str,
                   destaque: str | None = None) -> Path:
    """Barras horizontais do ranking de municípios (usado em relatórios estaduais)."""
    lista = list(reversed(lista))
    nomes = [item["nome"] for item in lista]
    valores = [item["focos"] for item in lista]
    cores = ["#4a148c" if n == destaque else _COR_FOCOS for n in nomes]
    fig, ax = plt.subplots(figsize=(9, max(3.0, 0.42 * len(lista) + 1.2)))
    ax.barh(nomes, valores, color=cores)
    for i, v in enumerate(valores):
        ax.text(v + max(valores) * 0.01, i, f"{v:,}".replace(",", "."), va="center", fontsize=9)
    ax.set_xlabel("Focos de calor no período")
    ax.set_title(titulo)
    ax.set_xlim(0, max(valores) * 1.12)
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    caminho = Path(caminho)
    fig.savefig(caminho, dpi=140)
    plt.close(fig)
    return caminho

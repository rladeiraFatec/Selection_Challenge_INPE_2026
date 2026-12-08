"""Agregações: séries temporais, rankings, intensidade, área e correlações.

Todas as funções recebem DataFrames já filtrados (ou o DataFrame completo,
quando indicado) e devolvem dicionários/Séries com os números que alimentam
o texto (NLG) e o relatório. Nenhum número é fixo: tudo vem dos dados.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
from pyproj import Geod
from shapely.geometry import MultiPoint

from .carregamento import periodo_anterior

_GEOD = Geod(ellps="WGS84")


# ---------------------------------------------------------------------------
# Séries e panorama
# ---------------------------------------------------------------------------

def serie_diaria(focos: pd.DataFrame, inicio: date, fim: date) -> pd.Series:
    """Contagem de focos por dia, com zero nos dias sem registro (período completo)."""
    contagem = focos.groupby("data").size()
    idx = pd.date_range(inicio, fim, freq="D")
    serie = contagem.reindex(idx, fill_value=0).astype(int)
    serie.index.name = "data"
    return serie


def panorama(focos: pd.DataFrame, serie: pd.Series, inicio: date, fim: date) -> dict:
    """Números gerais do período: total, dias com foco, pico, média diária etc."""
    dias_periodo = (fim - inicio).days + 1
    dia_pico = serie.idxmax()
    total = int(serie.sum())
    dias_com_foco = int((serie > 0).sum())
    # Maior sequência de dias consecutivos com focos.
    streak = melhor = 0
    for v in serie:
        streak = streak + 1 if v > 0 else 0
        melhor = max(melhor, streak)
    return {
        "total": total,
        "dias_periodo": dias_periodo,
        "dias_com_foco": dias_com_foco,
        "dias_sem_foco": dias_periodo - dias_com_foco,
        "pct_dias_com_foco": 100.0 * dias_com_foco / dias_periodo,
        "dia_pico": dia_pico.date(),
        "focos_pico": int(serie.max()),
        "pct_pico": 100.0 * float(serie.max()) / total if total else 0.0,
        "media_diaria": total / dias_periodo,
        "mediana_diaria": float(serie.median()),
        "min_diario": int(serie.min()),
        "max_diario": int(serie.max()),
        "maior_sequencia_dias_com_foco": melhor,
        "primeiro_foco": focos["data_hora_gmt"].min(),
        "ultimo_foco": focos["data_hora_gmt"].max(),
    }


def metades_temporais(serie: pd.Series) -> dict:
    """Comparação entre primeira e segunda metade do período e melhor bloco de 7 dias."""
    n = len(serie)
    meio = n // 2
    primeira, segunda = serie.iloc[:meio], serie.iloc[meio:]
    tot1, tot2 = int(primeira.sum()), int(segunda.sum())
    # Melhor janela móvel de 7 dias (ou do tamanho disponível, se período curto).
    jan = min(7, n)
    somas = serie.rolling(jan).sum().dropna()
    fim_janela = somas.idxmax() if not somas.empty else None
    return {
        "total_primeira_metade": tot1,
        "total_segunda_metade": tot2,
        "pct_primeira_metade": 100.0 * tot1 / (tot1 + tot2) if (tot1 + tot2) else 0.0,
        "variacao_metades_pct": (100.0 * (tot2 - tot1) / tot1) if tot1 else None,
        "janela_dias": jan,
        "melhor_janela_total": int(somas.max()) if not somas.empty else None,
        "melhor_janela_fim": fim_janela.date() if fim_janela is not None else None,
        "melhor_janela_inicio": (fim_janela - pd.Timedelta(days=jan - 1)).date() if fim_janela is not None else None,
    }


def comparativo_periodo_anterior(df_regiao_completo: pd.DataFrame, periodo: dict) -> dict:
    """Compara o total do período com a janela anterior de mesma duração.

    Usa o arquivo completo da região; se a janela anterior não estiver coberta
    pelo arquivo, devolve disponivel=False com o motivo (nunca inventa números).
    """
    ini_ant, fim_ant = periodo_anterior(periodo)
    cob_ini = df_regiao_completo["data"].min().date()
    cob_fim = df_regiao_completo["data"].max().date()
    base = {
        "inicio_anterior": ini_ant, "fim_anterior": fim_ant,
        "dias": (periodo["fim"] - periodo["inicio"]).days + 1,
    }
    if ini_ant < cob_ini or fim_ant > cob_fim:
        return {**base, "disponivel": False,
                "motivo": (f"o arquivo carregado cobre {cob_ini.strftime('%d/%m/%Y')} a "
                           f"{cob_fim.strftime('%d/%m/%Y')} e não contém a janela anterior completa")}
    mask = df_regiao_completo["data"].between(pd.Timestamp(ini_ant), pd.Timestamp(fim_ant))
    total_ant = int(mask.sum())
    return {**base, "disponivel": True, "total_anterior": total_ant}


# ---------------------------------------------------------------------------
# Rankings e participação
# ---------------------------------------------------------------------------

def ranking_municipios(df_completo: pd.DataFrame, regiao_info: dict, periodo: dict, top: int = 5) -> dict:
    """Ranking de municípios da UF no período e posição do município alvo."""
    uf = df_completo[df_completo["estado_id"] == regiao_info["estado_id"]]
    mask = uf["data"].between(pd.Timestamp(periodo["inicio"]), pd.Timestamp(periodo["fim"]))
    uf = uf[mask]
    contagem = uf.groupby(["municipio_id", "municipio"]).size().sort_values(ascending=False)
    total_uf = int(contagem.sum())
    lista = [{"municipio_id": mid, "nome": nome, "focos": int(n)}
             for (mid, nome), n in contagem.head(top).items()]
    info = {"total_uf": total_uf, "top": lista, "municipios_com_foco": int(len(contagem))}
    if regiao_info["tipo"] == "municipio":
        mid = regiao_info["municipio_id"]
        n_alvo = int((uf["municipio_id"] == mid).sum())
        pos = 1 + int((contagem > n_alvo).sum())
        info.update({
            "focos_municipio": n_alvo,
            "posicao": pos,
            "participacao_pct": 100.0 * n_alvo / total_uf if total_uf else 0.0,
        })
    return info


def ranking_estados(df_completo: pd.DataFrame, regiao_info: dict, periodo: dict) -> dict:
    """Posição da UF entre os estados do arquivo, no período."""
    mask = df_completo["data"].between(pd.Timestamp(periodo["inicio"]), pd.Timestamp(periodo["fim"]))
    dfp = df_completo[mask]
    contagem = dfp.groupby("estado_id").size().sort_values(ascending=False)
    total_br = int(contagem.sum())
    eid = regiao_info["estado_id"]
    n_uf = int(contagem.get(eid, 0))
    return {
        "total_arquivo": total_br,
        "focos_uf": n_uf,
        "posicao_uf": 1 + int((contagem > n_uf).sum()),
        "estados_com_foco": int(len(contagem)),
        "participacao_uf_pct": 100.0 * n_uf / total_br if total_br else 0.0,
    }


# ---------------------------------------------------------------------------
# Intensidade e condições associadas
# ---------------------------------------------------------------------------

def intensidade(focos: pd.DataFrame) -> dict:
    """FRP, risco de fogo, dias sem chuva e precipitação associados aos focos."""
    out = {"n_focos": int(len(focos))}
    frp = focos["frp"].dropna() if "frp" in focos else pd.Series(dtype=float)
    out["frp_n_validos"] = int(len(frp))
    out["frp_n_ausentes"] = int(len(focos) - len(frp))
    if len(frp):
        idx_max = frp.idxmax()
        linha = focos.loc[idx_max]
        out.update({
            "frp_max": float(frp.max()), "frp_media": float(frp.mean()),
            "frp_mediana": float(frp.median()),
            "frp_max_data": linha["data_hora_gmt"],
            "frp_max_satelite": str(linha["satelite"]),
        })
    for col, prefixo in (("risco_fogo", "risco"), ("numero_dias_sem_chuva", "dias_sem_chuva"),
                         ("precipitacao", "precip")):
        if col not in focos:
            continue
        valores = pd.to_numeric(focos[col], errors="coerce").dropna()
        out[f"{prefixo}_n_validos"] = int(len(valores))
        if len(valores):
            out[f"{prefixo}_media"] = float(valores.mean())
            out[f"{prefixo}_max"] = float(valores.max())
            out[f"{prefixo}_mediana"] = float(valores.median())
    return out


def por_satelite(focos: pd.DataFrame) -> list[dict]:
    contagem = focos.groupby("satelite").size().sort_values(ascending=False)
    return [{"satelite": s, "focos": int(n), "pct": 100.0 * n / len(focos)} for s, n in contagem.items()]


def por_bioma(focos: pd.DataFrame) -> list[dict]:
    if "bioma" not in focos:
        return []
    contagem = focos.groupby("bioma").size().sort_values(ascending=False)
    return [{"bioma": b, "focos": int(n), "pct": 100.0 * n / len(focos)} for b, n in contagem.items()]


# ---------------------------------------------------------------------------
# Distribuição espacial
# ---------------------------------------------------------------------------

def area_abrangencia(focos: pd.DataFrame) -> dict:
    """Área (km²) da envoltória convexa dos focos, centroide e extensão geográfica.

    A área é calculada sobre o elipsoide WGS84 (pyproj.Geod), em km².
    Com menos de 3 pontos não há polígono: devolve area_km2=None.
    """
    pontos = focos[["lon", "lat"]].dropna().drop_duplicates()
    out = {"n_pontos_distintos": int(len(pontos)),
           "lat_min": float(focos["lat"].min()), "lat_max": float(focos["lat"].max()),
           "lon_min": float(focos["lon"].min()), "lon_max": float(focos["lon"].max()),
           "centroide_lat": float(focos["lat"].mean()), "centroide_lon": float(focos["lon"].mean())}
    if len(pontos) >= 3:
        hull = MultiPoint(list(pontos.itertuples(index=False, name=None))).convex_hull
        if hull.geom_type == "Polygon" and hull.area > 0:
            xs, ys = hull.exterior.coords.xy
            area_m2, _ = _GEOD.polygon_area_perimeter(xs, ys)
            out["area_km2"] = abs(area_m2) / 1e6
        else:
            out["area_km2"] = None
    else:
        out["area_km2"] = None
    return out


# ---------------------------------------------------------------------------
# Qualidade do ar: correlação focos x PM2.5
# ---------------------------------------------------------------------------

def _pearson(x: np.ndarray, y: np.ndarray) -> float | None:
    if len(x) < 3 or np.std(x) == 0 or np.std(y) == 0:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def correlacao(serie_focos: pd.Series, serie_pm25: pd.Series) -> dict:
    """Pearson contemporâneo e com defasagem de 1 dia (focos t -> PM2.5 t+1).

    Alinha as séries pelas datas; usa apenas pares com ambos os valores presentes.
    """
    df = pd.concat({"focos": serie_focos, "pm25": serie_pm25}, axis=1).dropna()
    out = {"n_pares": int(len(df))}
    out["r"] = _pearson(df["focos"].to_numpy(float), df["pm25"].to_numpy(float))
    # Defasagem: focos do dia t contra PM2.5 do dia t+1.
    lag = pd.concat({"focos": serie_focos, "pm25": serie_pm25.shift(-1)}, axis=1).dropna()
    out["n_pares_lag1"] = int(len(lag))
    out["r_lag1"] = _pearson(lag["focos"].to_numpy(float), lag["pm25"].to_numpy(float))
    return out


def forca_correlacao(r: float | None) -> str:
    """Rótulo determinístico para |r| (regra fixa, documentada no método)."""
    if r is None:
        return "indeterminada"
    a = abs(r)
    if a < 0.2:
        return "desprezível"
    if a < 0.4:
        return "fraca"
    if a < 0.6:
        return "moderada"
    if a < 0.8:
        return "forte"
    return "muito forte"


def dias_por_faixa(serie_pm25: pd.Series, faixas: list[dict]) -> list[dict]:
    """Classifica cada dia do PM2.5 nas faixas de qualidade do SISAM (dinâmicas)."""
    resultado = []
    for faixa in faixas:
        nome = faixa["nivel"]["nome"]
        descricao = faixa["nivel"]["descricao"]
        vmin, vmax = float(faixa["concentracao_min"]), float(faixa["concentracao_max"])
        n = int(((serie_pm25 >= vmin) & (serie_pm25 <= vmax)).sum())
        resultado.append({"nome": nome, "descricao": descricao, "min": vmin, "max": vmax,
                          "dias": n, "cor": faixa["nivel"]["codigo_cor"]})
    return resultado

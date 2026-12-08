"""Qualidade do ar: reanálise SISAM/INPE (data.inpe.br/queimadas/sisam).

Estratégia de obtenção da série diária do poluente (padrão: PM2.5):

1. Download da página de reanálise do SISAM com os parâmetros de região e
   período; a página embute um JSON (``reanalise-page-data``) com a série
   diária exatamente como exibida pelo SISAM, as faixas de qualidade e os
   limites de cobertura (``reanalise-config``).
2. Se a página não devolver o município esperado, fallback para a API
   ``/api/reanalise/map`` (série diária por município, filtrada pelo código
   IBGE obtido do CSV de focos).
3. Tudo é gravado em cache local (JSON). Se a rede falhar, o cache é usado e
   a data da última atualização é registrada no relatório.

Nenhum valor é inventado: sem dado no período, o relatório recebe
``disponivel=False`` com o motivo e a cobertura real do SISAM.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import requests

BASE_SISAM = "https://data.inpe.br/queimadas/sisam"

# Mapeamento do nome amigável do poluente para a chave de endpoint do SISAM.
# O campo de resposta e a unidade são confirmados dinamicamente na configuração
# devolvida pelo próprio SISAM (estes valores são apenas o fallback).
POLUENTES = {
    "pm2.5": {"endpoint": "pm25", "campo": "pm2_5_reanalise", "rotulo": "PM2.5", "unidade": "µg/m³"},
    "pm25": {"endpoint": "pm25", "campo": "pm2_5_reanalise", "rotulo": "PM2.5", "unidade": "µg/m³"},
    "mp2.5": {"endpoint": "pm25", "campo": "pm2_5_reanalise", "rotulo": "PM2.5", "unidade": "µg/m³"},
    "pm10": {"endpoint": "pm10", "campo": "pm10_reanalise", "rotulo": "PM10", "unidade": "µg/m³"},
    "o3": {"endpoint": "o3", "campo": "o3_reanalise", "rotulo": "O₃", "unidade": "µg/m³"},
    "no2": {"endpoint": "no2", "campo": "no2_reanalise", "rotulo": "NO₂", "unidade": "µg/m³"},
    "so2": {"endpoint": "so2", "campo": "so2_reanalise", "rotulo": "SO₂", "unidade": "µg/m³"},
    "co": {"endpoint": "co", "campo": "co_reanalise", "rotulo": "CO", "unidade": "µg/m³"},
}


def _slug(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", str(texto))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", texto.lower()).strip("-")


def _blocos_json(html: str) -> dict:
    """Extrai os blocos <script type="application/json" id="..."> da página."""
    blocos = {}
    for m in re.finditer(r'<script type="application/json" id="([^"]+)">(.*?)</script>', html, re.S):
        try:
            blocos[m.group(1)] = json.loads(m.group(2))
        except json.JSONDecodeError:
            continue
    return blocos


def _serie_de_timeline(timeline: list[dict], campo: str, inicio: date, fim: date) -> pd.Series:
    """Converte o timeline do SISAM em série diária indexada por data, no período."""
    registros = {}
    for linha in timeline:
        try:
            dia = pd.Timestamp(str(linha.get("data", ""))[:10]).date()
        except (ValueError, TypeError):
            continue
        valor = linha.get(campo)
        if valor is None or not (inicio <= dia <= fim):
            continue
        registros[dia] = float(valor)
    if not registros:
        return pd.Series(dtype=float)
    serie = pd.Series(registros, dtype=float).sort_index()
    serie.index = pd.to_datetime(pd.Index(serie.index))
    serie.index.name = "data"
    return serie


def _config_poluente(config: dict, endpoint: str) -> dict:
    """Limites de cobertura e campo de resposta do poluente, segundo o SISAM."""
    info = {"cobertura": config.get("period_bounds") or {}, "campo": None, "unidade": None}
    for p in config.get("pollutants", []):
        if p.get("endpoint_key") == endpoint:
            info["cobertura"] = p.get("period_bounds") or info["cobertura"]
            info["campo"] = p.get("response_field")
            break
    return info


def _via_api_mapa(uf: str, regiao_info: dict, periodo: dict, endpoint: str,
                  campo: str, timeout: int) -> tuple[pd.Series, str]:
    """Fallback: API /api/reanalise/map (diário por município da UF)."""
    params = {"estado": uf, "data_inicio": periodo["inicio"].isoformat(),
              "data_fim": periodo["fim"].isoformat(), "poluente": endpoint}
    resp = requests.get(f"{BASE_SISAM}/api/reanalise/map", params=params, timeout=timeout)
    resp.raise_for_status()
    linhas = resp.json().get("municipios", [])
    if regiao_info["tipo"] == "municipio" and regiao_info.get("municipio_id"):
        linhas = [l for l in linhas if str(l.get("CD_MUN")) == str(regiao_info["municipio_id"])]
        serie = _serie_de_timeline(linhas, campo, periodo["inicio"], periodo["fim"])
        metodo = "API de reanálise SISAM (/api/reanalise/map), série diária do município (código IBGE do CSV de focos)."
    else:
        df = pd.DataFrame(linhas)
        if df.empty or campo not in df:
            return pd.Series(dtype=float), "API de reanálise SISAM (/api/reanalise/map), média diária entre municípios."
        df["dia"] = pd.to_datetime(df["data"].astype(str).str[:10])
        df[campo] = pd.to_numeric(df[campo], errors="coerce")
        serie = df.groupby("dia")[campo].mean().dropna()
        serie = serie[(serie.index >= pd.Timestamp(periodo["inicio"])) & (serie.index <= pd.Timestamp(periodo["fim"]))]
        serie.index.name = "data"
        metodo = "API de reanálise SISAM (/api/reanalise/map), média diária entre os municípios do estado."
    return serie, metodo


def obter_serie(regiao_info: dict, periodo: dict, poluente: str,
                cache_dir: str | Path, timeout: int = 40) -> dict:
    """Obtém a série diária do poluente para a região/período, com cache.

    Devolve um dicionário com:
        disponivel, serie (pd.Series ou None), motivo, cobertura {min,max},
        faixas (lista SISAM ou None), unidade, rotulo, geo_label, origem
        ("download"/"cache"/"indisponivel"), obtido_em (ISO), url, metodo, aviso.
    """
    chave = str(poluente).lower().strip()
    if chave not in POLUENTES:
        raise ValueError(f"POLUENTE inválido: {poluente!r}. Opções: {', '.join(sorted(set(POLUENTES)))}.")
    spec = POLUENTES[chave]
    uf = regiao_info["uf"]
    escopo = regiao_info["tipo"]
    nome_mun = regiao_info.get("nome_display", "") if escopo == "municipio" else ""
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    nome_cache = f"{escopo}_{uf}_{_slug(nome_mun) or 'uf'}_{periodo['inicio']}_{periodo['fim']}_{spec['endpoint']}.json"
    cache = cache_dir / nome_cache

    resultado = {
        "disponivel": False, "serie": None, "motivo": None,
        "cobertura": {"min": None, "max": None}, "faixas": None,
        "unidade": spec["unidade"], "rotulo": spec["rotulo"], "geo_label": None,
        "origem": "indisponivel", "obtido_em": None, "url": None,
        "metodo": None, "aviso": None, "cache_arquivo": str(cache),
    }

    params = {"scope": escopo, "estado": uf, "data_inicio": periodo["inicio"].isoformat(),
              "data_fim": periodo["fim"].isoformat(), "poluente": spec["endpoint"]}
    if escopo == "municipio":
        params["municipio"] = nome_mun
    url = f"{BASE_SISAM}/reanalise"
    resultado["url"] = url + "?" + "&".join(f"{k}={v}" for k, v in params.items())

    payload = None
    try:
        resp = requests.get(url, params=params, timeout=(10, timeout))
        resp.raise_for_status()
        blocos = _blocos_json(resp.text)
        page = blocos.get("reanalise-page-data") or {}
        config = blocos.get("reanalise-config") or {}
        cfg_pol = _config_poluente(config, spec["endpoint"])
        campo = cfg_pol["campo"] or spec["campo"]
        timeline = page.get("timeline") or []
        serie = _serie_de_timeline(timeline, campo, periodo["inicio"], periodo["fim"])

        # Conferência: a página devolveu o município certo?
        codigo_ok = (escopo != "municipio" or not regiao_info.get("municipio_id")
                     or str(page.get("municipioCodigo")) == str(regiao_info["municipio_id"]))
        metodo = ("Página de reanálise do SISAM (série diária exibida pelo próprio SISAM), "
                  + ("recorte municipal." if escopo == "municipio" else "recorte estadual."))
        if not codigo_ok or (escopo == "municipio" and serie.empty and timeline):
            serie, metodo = _via_api_mapa(uf, regiao_info, periodo, spec["endpoint"], campo, timeout)

        faixas = (page.get("faixas") or {}).get("faixas")
        unidade = (page.get("faixas") or {}).get("poluente", {}).get("unidade_medida") or spec["unidade"]
        cobertura = cfg_pol["cobertura"]
        payload = {
            "serie": [[d.strftime("%Y-%m-%d"), float(v)] for d, v in serie.items()],
            "faixas": faixas, "unidade": unidade,
            "cobertura": {"min": cobertura.get("min"), "max": cobertura.get("max")},
            "geo_label": page.get("geoLabel"), "metodo": metodo,
            "municipio_codigo": page.get("municipioCodigo"),
        }
        cache.write_text(json.dumps({"obtido_em": datetime.now(timezone.utc).isoformat(),
                                     "url": resultado["url"], "payload": payload}, ensure_ascii=False),
                         encoding="utf-8")
        resultado["origem"] = "download"
        resultado["obtido_em"] = datetime.now(timezone.utc).isoformat()
    except Exception as exc:
        if cache.exists():
            try:
                dados_cache = json.loads(cache.read_text(encoding="utf-8"))
                payload = dados_cache.get("payload")
                resultado["origem"] = "cache"
                resultado["obtido_em"] = dados_cache.get("obtido_em")
                resultado["aviso"] = (f"Download do SISAM falhou ({type(exc).__name__}); "
                                      "utilizado o cache local, cuja data de atualização é informada abaixo.")
            except (json.JSONDecodeError, OSError):
                payload = None
        if payload is None:
            resultado["motivo"] = (
                f"Não foi possível obter dados do SISAM: falha de rede ({type(exc).__name__}) "
                "e nenhum cache local disponível para esta região/período."
            )
            return resultado

    if payload is None:
        resultado["motivo"] = "Resposta do SISAM sem série utilizável e sem cache local."
        return resultado

    serie = pd.Series({pd.Timestamp(d): v for d, v in payload.get("serie", [])}, dtype=float)
    serie.index.name = "data"
    resultado.update({
        "faixas": payload.get("faixas"),
        "unidade": payload.get("unidade") or spec["unidade"],
        "cobertura": payload.get("cobertura") or {"min": None, "max": None},
        "geo_label": payload.get("geo_label"),
        "metodo": payload.get("metodo"),
    })
    cob = resultado["cobertura"]
    if serie.empty:
        if cob.get("min") and cob.get("max"):
            resultado["motivo"] = (
                f"A reanálise do SISAM para {spec['rotulo']} cobre "
                f"{date.fromisoformat(cob['min']).strftime('%d/%m/%Y')} a "
                f"{date.fromisoformat(cob['max']).strftime('%d/%m/%Y')}; "
                f"o período solicitado ({periodo['inicio'].strftime('%d/%m/%Y')} a "
                f"{periodo['fim'].strftime('%d/%m/%Y')}) está fora dessa cobertura."
            )
        else:
            resultado["motivo"] = (
                "O SISAM não retornou valores de " + spec["rotulo"] +
                " para a região e o período solicitados."
            )
        return resultado

    resultado["disponivel"] = True
    resultado["serie"] = serie
    return resultado


def estatisticas_pm(serie: pd.Series) -> dict:
    """Resumo da série do poluente: média, extremos e dias acima da média."""
    dia_max = serie.idxmax()
    dia_min = serie.idxmin()
    return {
        "n_dias": int(len(serie)),
        "media": float(serie.mean()),
        "mediana": float(serie.median()),
        "max": float(serie.max()),
        "dia_max": dia_max.date(),
        "min": float(serie.min()),
        "dia_min": dia_min.date(),
        "desvio": float(serie.std()),
    }

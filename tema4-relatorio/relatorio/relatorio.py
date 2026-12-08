"""Montagem do relatório HTML final, autocontido (CSS embutido, figuras em base64).

O HTML abre sozinho em qualquer navegador, offline. As figuras também são
mantidas em PNG no diretório de saída. O texto vem do módulo `texto` (NLG
determinístico); nenhum número é fixo.
"""

from __future__ import annotations

import base64
import calendar
from datetime import date, datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import texto

_DIR_TEMPLATES = Path(__file__).resolve().parent / "templates"


def slug_regiao(regiao_info: dict) -> str:
    from .carregamento import _sem_acento
    nome = _sem_acento(regiao_info["nome_display"]).lower().replace(" ", "-")
    return f"{nome}-{regiao_info['uf'].lower()}"


def slug_periodo(periodo: dict) -> str:
    ini, fim = periodo["inicio"], periodo["fim"]
    ultimo_dia = calendar.monthrange(fim.year, fim.month)[1]
    if ini.day == 1 and fim.day == ultimo_dia and (ini.year, ini.month) == (fim.year, fim.month):
        return f"{ini.year}{ini.month:02d}"
    return f"{ini.strftime('%Y%m%d')}-{fim.strftime('%Y%m%d')}"


def nome_saida(regiao_info: dict, periodo: dict) -> str:
    return f"relatorio_{slug_regiao(regiao_info)}_{slug_periodo(periodo)}"


def _figura_data_uri(caminho: str | Path) -> str:
    dados = Path(caminho).read_bytes()
    return "data:image/png;base64," + base64.b64encode(dados).decode("ascii")


def montar_html(ctx: dict, figuras: dict[str, list[tuple[Path, str]]],
                caminho_html: str | Path) -> Path:
    """Renderiza o relatório completo.

    figuras: mapa seção -> lista de (caminho_png, legenda). As seções com
    figuras recebem as imagens embutidas como data URI.
    """
    reg, per = ctx["regiao"], ctx["periodo"]
    titulo_periodo = f"{texto.fmt_data(per['inicio'])} a {texto.fmt_data(per['fim'])}"
    secoes = [
        {"numero": 1, "titulo": "Resumo executivo", "paragrafos": texto.resumo_executivo(ctx), "figuras": []},
        {"numero": 2, "titulo": "Parâmetros e método", "paragrafos": texto.texto_metodo(ctx),
         "figuras": [], "config": ctx.get("config_repr")},
        {"numero": 3, "titulo": "Panorama do período", "paragrafos": texto.texto_panorama(ctx), "figuras": []},
        {"numero": 4, "titulo": "Distribuição temporal", "paragrafos": texto.texto_temporal(ctx),
         "figuras": figuras.get("temporal", [])},
        {"numero": 5, "titulo": "Distribuição espacial", "paragrafos": texto.texto_espacial(ctx),
         "figuras": figuras.get("espacial", [])},
        {"numero": 6, "titulo": "Intensidade e condições associadas", "paragrafos": texto.texto_intensidade(ctx), "figuras": []},
        {"numero": 7, "titulo": "Qualidade do ar (SISAM)", "paragrafos": texto.texto_qualidade_ar(ctx),
         "figuras": figuras.get("qualidade_ar", []),
         "faixas": texto.faixas_tabela(ctx) if (ctx.get("sisam") or {}).get("disponivel") else [],
         "faixas_rotulo": (ctx.get("sisam") or {}).get("rotulo", "PM2.5"),
         "faixas_unidade": (ctx.get("sisam") or {}).get("unidade", "μg/m³"),
         "aviso": None if (ctx.get("sisam") or {}).get("disponivel") else "Seção sem dados no período — ver explicação abaixo."},
        {"numero": 8, "titulo": "Alertas e limitações", "paragrafos": texto.texto_alertas(ctx), "figuras": []},
    ]
    for secao in secoes:
        secao["figuras"] = [{"src": _figura_data_uri(cam), "legenda": leg} for cam, leg in secao["figuras"]]

    ambiente = Environment(loader=FileSystemLoader(_DIR_TEMPLATES),
                           autoescape=select_autoescape(["html", "j2"]))
    template = ambiente.get_template("relatorio.html.j2")
    html = template.render(
        titulo=f"Relatório de Focos de Calor — {reg['nome_display']} ({reg['uf']})",
        subtitulo=titulo_periodo,
        gerado_em=(ctx.get("gerado_em") or datetime.now(timezone.utc)).strftime("%d/%m/%Y %H:%M:%S UTC"),
        secoes=secoes,
        tabela=texto.tabela_final(ctx),
        arquivo_nome=ctx["arquivo_nome"],
        sisam_origem=(ctx.get("sisam") or {}).get("origem"),
        sisam_obtido_em=(ctx.get("sisam") or {}).get("obtido_em"),
    )
    caminho_html = Path(caminho_html)
    caminho_html.parent.mkdir(parents=True, exist_ok=True)
    caminho_html.write_text(html, encoding="utf-8")
    return caminho_html

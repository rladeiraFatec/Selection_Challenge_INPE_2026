"""MVP do Tema 3 — serviço de consulta de ocorrências de fogo.

Persistência em SQLite puro (`data/focos.db`), com as geometrias em WKT.
Na primeira execução, se o banco não existir, a pipeline é executada.

Autor: Ricardo Ladeira
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from shapely import wkt
from shapely.geometry import mapping

BASE = Path(__file__).resolve().parent
BANCO = BASE / "data" / "focos.db"
CONTORNOS = BASE / "data" / "municipios.geojson"

MUNICIPIO_PADRAO = int(os.environ.get("MUNICIPIO_PADRAO", 1400209))  # Caracaraí / RR

MESES = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]

app = Flask(__name__)


# ---------------------------------------------------------------------------
# Banco
# ---------------------------------------------------------------------------
def conectar() -> sqlite3.Connection:
    """Abre uma conexão SQLite com chaves estrangeiras ativas e acesso por nome de coluna."""
    conexao = sqlite3.connect(BANCO)
    conexao.row_factory = sqlite3.Row
    return conexao


def banco_pronto() -> bool:
    """Indica se o banco existe e já possui eventos gravados."""
    if not BANCO.exists():
        return False
    try:
        with conectar() as conexao:
            total = conexao.execute("SELECT COUNT(*) FROM eventos").fetchone()[0]
        return total > 0
    except sqlite3.DatabaseError:
        return False


def cubo_pronto() -> bool:
    """Indica se a tabela de resumos do cubo Xarray já foi preenchida."""
    try:
        with conectar() as conexao:
            return conexao.execute("SELECT COUNT(*) FROM cubo_resumo").fetchone()[0] > 0
    except sqlite3.DatabaseError:
        return False


def popular_base() -> None:
    """Executa a pipeline (ingestão, eventos e cubo) quando os dados ainda não existem."""
    if not banco_pronto():
        print("[app] Banco não encontrado. Populando a base de dados...")

        from pipeline import eventos, ingest

        print("[app] (1/3) Lendo o CSV do INPE e gravando os focos...")
        ingest.main()
        print("[app] (2/3) Agrupando focos em eventos de fogo...")
        eventos.main()

    if not cubo_pronto():
        from pipeline import cubo

        print("[app] (3/3) Gerando cubo espaço-temporal com Xarray...")
        cubo.main()

    if not CONTORNOS.exists() and os.environ.get("MALHA_IBGE"):
        from pipeline import contornos

        print("[app] Gerando contornos municipais...")
        contornos.main(Path(os.environ["MALHA_IBGE"]).expanduser().resolve())

    print("[app] Base de dados pronta.")


popular_base()


def periodo() -> tuple[str, str, str]:
    """Lê o período coberto pelos focos e devolve (mês/ano, data inicial, data final)."""
    with conectar() as conexao:
        inicio, fim = conexao.execute(
            "SELECT MIN(data_hora_gmt), MAX(data_hora_gmt) FROM focos"
        ).fetchone()

    ano, mes = inicio[:7].split("-")
    return f"{MESES[int(mes) - 1]}/{ano}", inicio[:10], fim[:10]


PERIODO, PERIODO_INI, PERIODO_FIM = periodo()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def geojson_eventos(linhas) -> dict:
    """Converte as linhas da tabela eventos (geometria WKT) em um FeatureCollection GeoJSON."""
    feicoes = []
    for linha in linhas:
        feicoes.append(
            {
                "type": "Feature",
                "geometry": mapping(wkt.loads(linha["geom"])),
                "properties": {
                    "evento_id": linha["evento_id"],
                    "tipo": linha["tipo"],
                    "inicio": linha["inicio"],
                    "fim": linha["fim"],
                    "duracao_h": linha["duracao_h"],
                    "n_focos": linha["n_focos"],
                    "area_km2": linha["area_km2"],
                    "frp_max": linha["frp_max"],
                    "frp_soma": linha["frp_soma"],
                    "risco_fogo_max": linha["risco_fogo_max"],
                    "municipio": linha["municipio"],
                    "estado": linha["estado"],
                    "bioma": linha["bioma"],
                    "satelites": linha["satelites"],
                },
            }
        )
    return {"type": "FeatureCollection", "features": feicoes}


# ---------------------------------------------------------------------------
# Rotas
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    """Renderiza a página única do mapa com o município padrão e o período dos dados."""
    return render_template(
        "index.html",
        municipio_padrao=MUNICIPIO_PADRAO,
        periodo=PERIODO,
        periodo_ini=PERIODO_INI,
        periodo_fim=PERIODO_FIM,
    )


@app.route("/api/municipios")
def api_municipios():
    """Lista os municípios com a contagem de focos, em ordem decrescente."""
    with conectar() as conexao:
        linhas = conexao.execute(
            """
            SELECT m.municipio_id, m.nome AS municipio, m.estado,
                   COUNT(f.id) AS n_focos
            FROM municipios m
            JOIN focos f ON f.municipio_id = m.municipio_id
            GROUP BY m.municipio_id, m.nome, m.estado
            ORDER BY n_focos DESC
            """
        ).fetchall()

    return jsonify([dict(linha) for linha in linhas])


@app.route("/api/eventos")
def api_eventos():
    """Devolve os eventos em GeoJSON, opcionalmente filtrados por município."""
    municipio_id = request.args.get("municipio_id")

    consulta = (
        "SELECT e.*, m.nome AS municipio, m.estado "
        "FROM eventos e LEFT JOIN municipios m ON m.municipio_id = e.municipio_id"
    )
    parametros: tuple = ()

    if municipio_id:
        consulta += (
            " WHERE e.evento_id IN "
            "(SELECT evento_id FROM focos WHERE municipio_id = ?)"
        )
        parametros = (int(municipio_id),)

    consulta += " ORDER BY n_focos DESC"

    with conectar() as conexao:
        linhas = conexao.execute(consulta, parametros).fetchall()

    return jsonify(geojson_eventos(linhas))


@app.route("/api/evento/<int:evento_id>")
def api_evento(evento_id: int):
    """Devolve os atributos de um evento e a lista dos focos que o compõem."""
    with conectar() as conexao:
        evento = conexao.execute(
            "SELECT e.*, m.nome AS municipio, m.estado "
            "FROM eventos e LEFT JOIN municipios m ON m.municipio_id = e.municipio_id "
            "WHERE e.evento_id = ?",
            (evento_id,),
        ).fetchone()

        if evento is None:
            return jsonify({"erro": "Evento não encontrado"}), 404

        focos = conexao.execute(
            """
            SELECT id, data_hora_gmt, satelite, frp, risco_fogo
            FROM focos WHERE evento_id = ?
            """,
            (evento_id,),
        ).fetchall()

    dados = dict(evento)
    dados.pop("geom", None)
    return jsonify({"evento": dados, "focos": [dict(f) for f in focos]})


@app.route("/api/estatisticas")
def api_estatisticas():
    """Devolve totais, série diária e resumos do cubo para o município (ou para o Brasil)."""
    municipio_id = request.args.get("municipio_id")

    filtro_focos = ""
    filtro_eventos = ""
    parametros_focos: tuple = ()
    parametros_eventos: tuple = ()

    if municipio_id:
        filtro_focos = " WHERE municipio_id = ?"
        parametros_focos = (int(municipio_id),)
        filtro_eventos = (
            " WHERE evento_id IN (SELECT evento_id FROM focos WHERE municipio_id = ?)"
        )
        parametros_eventos = (int(municipio_id),)

    with conectar() as conexao:
        cubo_linha = conexao.execute(
            "SELECT valor FROM cubo_resumo WHERE chave = 'resumo'"
        ).fetchone()

        bioma_linha = None
        if municipio_id:
            bioma_linha = conexao.execute(
                "SELECT bioma_predominante FROM municipios WHERE municipio_id = ?",
                (int(municipio_id),),
            ).fetchone()

        focos = conexao.execute(
            f"SELECT COUNT(*) FROM focos{filtro_focos}", parametros_focos
        ).fetchone()[0]

        eventos, agregados, isolados, area = conexao.execute(
            f"""
            SELECT COUNT(*),
                   COALESCE(SUM(tipo = 'agregado'), 0),
                   COALESCE(SUM(tipo = 'isolado'), 0),
                   COALESCE(SUM(area_km2), 0)
            FROM eventos{filtro_eventos}
            """,
            parametros_eventos,
        ).fetchone()

        serie = conexao.execute(
            f"""
            SELECT substr(data_hora_gmt, 1, 10) AS dia, COUNT(*) AS total
            FROM focos{filtro_focos}
            GROUP BY dia ORDER BY dia
            """,
            parametros_focos,
        ).fetchall()

    cubo = json.loads(cubo_linha["valor"]) if cubo_linha else None
    bioma = None

    if cubo and bioma_linha and bioma_linha["bioma_predominante"]:
        nome_bioma = bioma_linha["bioma_predominante"]
        for item in cubo.get("por_bioma", []):
            if item["bioma"] == nome_bioma:
                bioma = {"nome": nome_bioma, "pico": item["pico"]}
                break

    return jsonify(
        {
            "totais": {
                "focos": focos,
                "eventos": eventos,
                "eventos_agregados": agregados,
                "eventos_isolados": isolados,
                "area_km2": round(area, 2),
            },
            "serie_diaria": [{"dia": l["dia"], "focos": l["total"]} for l in serie],
            "bioma": bioma,
            "cubo": cubo,
        }
    )


@app.route("/api/contorno/<int:municipio_id>")
def api_contorno(municipio_id: int):
    """Devolve o contorno do município a partir da malha do IBGE, se disponível."""
    if not CONTORNOS.exists():
        return jsonify({"type": "FeatureCollection", "features": []})

    with CONTORNOS.open(encoding="utf-8") as arquivo:
        dados = json.load(arquivo)

    feicoes = [
        f
        for f in dados.get("features", [])
        if str(f["properties"].get("municipio_id")) == str(municipio_id)
    ]
    return jsonify({"type": "FeatureCollection", "features": feicoes})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)

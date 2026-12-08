"""Leitura e validação do CSV mensal de focos de calor do INPE.

Fonte dos dados: Programa Queimadas / INPE (data.inpe.br/queimadas),
arquivo CSV mensal de focos de calor detectados por satélites.

Todas as validações falham com mensagens claras em português; o relatório
nunca é gerado vazio.
"""

from __future__ import annotations

import difflib
import unicodedata
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

# Colunas obrigatórias do CSV do INPE (formato focos_mensal_br_YYYYMM.csv).
COLUNAS_OBRIGATORIAS = [
    "lat", "lon", "data_hora_gmt", "satelite",
    "municipio", "estado", "municipio_id", "estado_id",
]
COLUNAS_NUMERICAS = ["lat", "lon", "frp", "risco_fogo", "precipitacao", "numero_dias_sem_chuva"]

# Tabela de referência IBGE: sigla da UF -> nome oficial do estado.
UF_NOME = {
    "AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas",
    "BA": "Bahia", "CE": "Ceará", "DF": "Distrito Federal", "ES": "Espírito Santo",
    "GO": "Goiás", "MA": "Maranhão", "MT": "Mato Grosso", "MS": "Mato Grosso do Sul",
    "MG": "Minas Gerais", "PA": "Pará", "PB": "Paraíba", "PR": "Paraná",
    "PE": "Pernambuco", "PI": "Piauí", "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte",
    "RS": "Rio Grande do Sul", "RO": "Rondônia", "RR": "Roraima", "SC": "Santa Catarina",
    "SP": "São Paulo", "SE": "Sergipe", "TO": "Tocantins",
}
NOME_UF = {nome.upper(): uf for uf, nome in UF_NOME.items()}


def _sem_acento(texto: str) -> str:
    """Normaliza texto para comparação: sem acentos, maiúsculas e espaços extras."""
    texto = unicodedata.normalize("NFKD", str(texto))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.upper().split())


def nome_display(nome: str) -> str:
    """Converte nome em caixa alta do CSV para caixa de título (pt-BR)."""
    conectivos = {"da", "de", "do", "das", "dos", "e"}
    partes = str(nome).lower().split()
    return " ".join(p if p in conectivos else p.capitalize() for p in partes)


def carregar_focos(caminho_csv: str | Path) -> pd.DataFrame:
    """Lê o CSV mensal do INPE, valida colunas e tipos e acrescenta a coluna `data`.

    Levanta ValueError/FileNotFoundError com mensagem clara em caso de problema.
    """
    caminho = Path(caminho_csv)
    if not caminho.exists():
        raise FileNotFoundError(
            f"Arquivo de focos não encontrado: {caminho}. "
            "Baixe o CSV mensal em data.inpe.br/queimadas e ajuste ARQUIVO_CSV na célula CONFIG."
        )
    df = pd.read_csv(caminho, low_memory=False)
    faltando = [c for c in COLUNAS_OBRIGATORIAS if c not in df.columns]
    if faltando:
        raise ValueError(
            f"CSV inválido: colunas obrigatórias ausentes: {', '.join(faltando)}. "
            f"Colunas encontradas: {', '.join(df.columns)}."
        )
    if df.empty:
        raise ValueError(f"O arquivo {caminho.name} está vazio (nenhum foco).")

    for col in COLUNAS_NUMERICAS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df["data_hora_gmt"] = pd.to_datetime(df["data_hora_gmt"], errors="coerce")
    invalidas = int(df["data_hora_gmt"].isna().sum())
    if invalidas:
        df = df.dropna(subset=["data_hora_gmt"]).copy()
    df["data"] = df["data_hora_gmt"].dt.normalize()
    df["municipio"] = df["municipio"].astype(str).str.strip()
    df["estado"] = df["estado"].astype(str).str.strip()
    df["municipio_id"] = df["municipio_id"].astype(str).str.strip()
    df["estado_id"] = df["estado_id"].astype(str).str.strip()
    df["satelite"] = df["satelite"].astype(str).str.strip()

    fora_faixa = df["lat"].between(-90, 90) & df["lon"].between(-180, 180)
    if not fora_faixa.all():
        df = df[fora_faixa].copy()
    if df.empty:
        raise ValueError("Nenhum registro válido após a limpeza do CSV (datas/coordenadas).")
    df.attrs["invalidas_removidas"] = invalidas
    df.attrs["arquivo"] = str(caminho)
    return df


def validar_regiao(df: pd.DataFrame, regiao: dict) -> dict:
    """Valida REGIAO contra os dados e devolve metadados normalizados.

    regiao: {"tipo": "municipio", "nome": "Mineiros", "uf": "GO"}
            ou {"tipo": "estado", "uf": "MT"}
    """
    if not isinstance(regiao, dict):
        raise ValueError("REGIAO deve ser um dicionário, ex.: {'tipo': 'municipio', 'nome': 'Mineiros', 'uf': 'GO'}.")
    tipo = str(regiao.get("tipo", "")).lower().strip()
    uf = str(regiao.get("uf", "")).upper().strip()
    if tipo not in ("municipio", "estado"):
        raise ValueError(f"REGIAO['tipo'] inválido: {tipo!r}. Use 'municipio' ou 'estado'.")
    if uf not in UF_NOME:
        raise ValueError(f"UF inválida: {uf!r}. Exemplos válidos: RR, GO, BA, MT, PA.")
    estado_nome = UF_NOME[uf]
    no_estado = df[_sem_acento_series(df["estado"]) == _sem_acento(estado_nome)]
    if no_estado.empty:
        raise ValueError(
            f"O estado {estado_nome} ({uf}) não aparece no arquivo carregado. "
            f"Estados disponíveis: {', '.join(sorted(df['estado'].unique()))}."
        )

    info = {"tipo": tipo, "uf": uf, "estado_nome": estado_nome,
            "estado_id": str(no_estado["estado_id"].iloc[0])}
    if tipo == "estado":
        info["nome"] = estado_nome
        info["nome_display"] = estado_nome
        info["municipio_id"] = None
        return info

    nome = str(regiao.get("nome", "")).strip()
    if not nome:
        raise ValueError("REGIAO['nome'] é obrigatório quando tipo='municipio'.")
    alvo = _sem_acento(nome)
    municipios = no_estado["municipio"].drop_duplicates().tolist()
    candidatos = [m for m in municipios if _sem_acento(m) == alvo]
    if not candidatos:
        parecidos = difflib.get_close_matches(alvo, [_sem_acento(m) for m in municipios], n=5, cutoff=0.6)
        sugestoes = ", ".join(nome_display(m) for m in municipios if _sem_acento(m) in parecidos)
        raise ValueError(
            f"Município {nome!r} não encontrado em {estado_nome} ({uf}) no arquivo carregado."
            + (f" Você quis dizer: {sugestoes}?" if sugestoes else "")
        )
    oficial = candidatos[0]
    info["nome"] = oficial
    info["nome_display"] = nome_display(oficial)
    info["municipio_id"] = str(no_estado.loc[no_estado["municipio"] == oficial, "municipio_id"].iloc[0])
    return info


def _sem_acento_series(serie: pd.Series) -> pd.Series:
    return serie.map(_sem_acento)


def validar_periodo(df: pd.DataFrame, periodo: dict) -> dict:
    """Valida PERIODO (datas ISO) contra a cobertura do arquivo.

    Devolve {"inicio": date, "fim": date, "avisos": [...], "cobertura_arquivo": (date, date)}.
    Falha se as datas forem inválidas, invertidas ou fora da cobertura do arquivo.
    """
    if not isinstance(periodo, dict) or "inicio" not in periodo or "fim" not in periodo:
        raise ValueError("PERIODO deve ser um dicionário com 'inicio' e 'fim', ex.: {'inicio': '2026-04-01', 'fim': '2026-04-30'}.")
    try:
        inicio = date.fromisoformat(str(periodo["inicio"]))
        fim = date.fromisoformat(str(periodo["fim"]))
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Datas inválidas em PERIODO (use o formato AAAA-MM-DD): {exc}") from exc
    if inicio > fim:
        raise ValueError(f"PERIODO invertido: início {inicio} é posterior ao fim {fim}.")

    cob_ini = df["data"].min().date()
    cob_fim = df["data"].max().date()
    avisos = []
    if fim < cob_ini or inicio > cob_fim:
        raise ValueError(
            f"PERIODO ({inicio.strftime('%d/%m/%Y')} a {fim.strftime('%d/%m/%Y')}) está fora da "
            f"cobertura do arquivo ({cob_ini.strftime('%d/%m/%Y')} a {cob_fim.strftime('%d/%m/%Y')}). "
            "Escolha um período dentro do CSV carregado ou troque ARQUIVO_CSV."
        )
    if inicio < cob_ini:
        avisos.append(f"Início do período ajustado para {cob_ini.strftime('%d/%m/%Y')} (início do arquivo).")
        inicio = cob_ini
    if fim > cob_fim:
        avisos.append(f"Fim do período ajustado para {cob_fim.strftime('%d/%m/%Y')} (fim do arquivo).")
        fim = cob_fim
    return {"inicio": inicio, "fim": fim, "avisos": avisos, "cobertura_arquivo": (cob_ini, cob_fim)}


def filtrar_focos(df: pd.DataFrame, regiao_info: dict, periodo: dict) -> pd.DataFrame:
    """Aplica os filtros de região e período; falha se o resultado for vazio."""
    if regiao_info["tipo"] == "municipio":
        mask = df["municipio_id"] == regiao_info["municipio_id"]
    else:
        mask = df["estado_id"] == regiao_info["estado_id"]
    ini = pd.Timestamp(periodo["inicio"])
    fim = pd.Timestamp(periodo["fim"])
    mask &= df["data"].between(ini, fim)
    recorte = df[mask].copy()
    if recorte.empty:
        raise ValueError(
            f"Nenhum foco de calor em {regiao_info['nome_display']} ({regiao_info['uf']}) "
            f"entre {periodo['inicio'].strftime('%d/%m/%Y')} e {periodo['fim'].strftime('%d/%m/%Y')}. "
            "O relatório não seria gerado com dados; revise REGIAO/PERIODO."
        )
    return recorte


def recorte_regiao_completo(df: pd.DataFrame, regiao_info: dict) -> pd.DataFrame:
    """Todos os focos da região no arquivo (para rankings e período anterior)."""
    if regiao_info["tipo"] == "municipio":
        return df[df["municipio_id"] == regiao_info["municipio_id"]].copy()
    return df[df["estado_id"] == regiao_info["estado_id"]].copy()


def periodo_anterior(periodo: dict) -> tuple[date, date]:
    """Janela de mesma duração imediatamente anterior ao período solicitado."""
    dias = (periodo["fim"] - periodo["inicio"]).days + 1
    fim_ant = periodo["inicio"] - timedelta(days=1)
    ini_ant = fim_ant - timedelta(days=dias - 1)
    return ini_ant, fim_ant

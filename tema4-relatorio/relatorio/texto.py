"""Geração de linguagem natural (NLG) determinística, em pt-BR.

Cada frase deriva dos números calculados em `agregacoes`/`sisam`:
totais, variações, picos, rankings, comparação com o período anterior e
correlação com o poluente. Templates + regras, sem LLM externo:
reproduzíveis e offline.

Regras de redação:
- formatação pt-BR (1.234,5; 12/04/2026; km²);
- nunca afirmar causalidade: "associado a", "coincide com", "sugere relação";
- dado ausente vira explicação, nunca número inventado;
- texto enxuto: cada seção vai direto ao ponto, sem repetir o resumo.
"""

from __future__ import annotations

from datetime import date, datetime

import pandas as pd

from .agregacoes import forca_correlacao


# ---------------------------------------------------------------------------
# Formatação pt-BR (independente de locale do sistema)
# ---------------------------------------------------------------------------

def fmt_int(n) -> str:
    return f"{int(n):,}".replace(",", ".")


def fmt_dec(x, casas: int = 1) -> str:
    if x is None:
        return "—"
    return f"{float(x):,.{casas}f}".translate(str.maketrans(",.", ".,"))


def fmt_pct(x, casas: int = 1) -> str:
    return fmt_dec(x, casas) + "%"


def fmt_data(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d is not None else "—"


def fmt_datahora(ts) -> str:
    if ts is None:
        return "—"
    return pd.Timestamp(ts).strftime("%d/%m/%Y %H:%M")


def _variacao(atual: int, anterior: int) -> tuple[str, float | None]:
    """Direção e magnitude (%) da variação entre dois totais."""
    if anterior == 0:
        return ("aumento", None) if atual > 0 else ("estabilidade", None)
    var = 100.0 * (atual - anterior) / anterior
    if atual > anterior:
        return ("aumento", var)
    if atual < anterior:
        return ("redução", abs(var))
    return ("estabilidade", 0.0)


def _dias(n) -> str:
    n = int(n)
    return f"{fmt_int(n)} dia" if n == 1 else f"{fmt_int(n)} dias"


def _pares(n) -> str:
    n = int(n)
    return f"{fmt_int(n)} par de dias" if n == 1 else f"{fmt_int(n)} pares de dias"


def dias_ruim_ou_pior(faixas_dias: list[dict]) -> int:
    """Dias nas faixas Ruim, Muito Ruim e Péssima da escala do SISAM."""
    return sum(int(f["dias"]) for f in (faixas_dias or [])
               if f.get("descricao") in ("Ruim", "Muito Ruim", "Péssima"))


def faixas_tabela(ctx: dict) -> list[dict]:
    """Faixas do SISAM prontas para a tabela da seção 7 (todas, mesmo com 0 dia)."""
    tabela = []
    for f in ctx.get("faixas_dias") or []:
        tabela.append({
            "descricao": f["descricao"],
            "faixa": f"{fmt_dec(f['min'], 2)} – {fmt_dec(f['max'], 2)}",
            "dias": int(f["dias"]),
            "cor": f["cor"],
        })
    return tabela


# ---------------------------------------------------------------------------
# 1. Resumo executivo — pontos de atenção para decisão (até 4 frases)
# ---------------------------------------------------------------------------

def resumo_executivo(ctx: dict) -> list[str]:
    reg, per, pan = ctx["regiao"], ctx["periodo"], ctx["panorama"]
    nome, uf = reg["nome_display"], reg["uf"]
    frases = [
        f"Entre {fmt_data(per['inicio'])} e {fmt_data(per['fim'])}, {nome} ({uf}) registrou "
        f"{fmt_int(pan['total'])} focos de calor (Programa Queimadas/INPE), presentes em "
        f"{fmt_int(pan['dias_com_foco'])} dos {fmt_int(pan['dias_periodo'])} dias do período. "
        f"O pico diário foi em {fmt_data(pan['dia_pico'])}, com {fmt_int(pan['focos_pico'])} focos "
        f"({fmt_pct(pan['pct_pico'])} do total).",
    ]
    comp = ctx.get("comparativo") or {}
    if comp.get("disponivel"):
        direcao, var = _variacao(pan["total"], comp["total_anterior"])
        if var is None:
            frases.append("O período anterior de mesma duração não teve focos registrados na região.")
        elif direcao == "estabilidade":
            frases.append(
                f"O total repetiu o do período anterior de mesma duração "
                f"({fmt_int(comp['total_anterior'])} focos).")
        else:
            frases.append(
                f"Na comparação com o período anterior de mesma duração "
                f"({fmt_int(comp['total_anterior'])} focos), houve {direcao} de {fmt_pct(var)}.")
    elif reg["tipo"] == "municipio" and ctx.get("ranking_municipios"):
        rk = ctx["ranking_municipios"]
        frases.append(
            f"{nome} respondeu por {fmt_pct(rk['participacao_pct'])} dos focos de "
            f"{reg['estado_nome']} e ocupou a {fmt_int(rk['posicao'])}ª posição entre os "
            f"{fmt_int(rk['municipios_com_foco'])} municípios com registros.")
    elif reg["tipo"] == "estado" and (ctx.get("ranking_municipios") or {}).get("top"):
        rk = ctx["ranking_municipios"]
        lideres = ", ".join(f"{m['nome'].title()} ({fmt_int(m['focos'])})" for m in rk["top"][:3])
        frases.append(f"Municípios com mais focos no estado: {lideres}.")

    sis = ctx.get("sisam") or {}
    if sis.get("disponivel"):
        pm, cor = ctx["pm_stats"], ctx.get("correlacao") or {}
        n_ruim = dias_ruim_ou_pior(ctx.get("faixas_dias"))
        r = cor.get("r")
        parte_r = (f"a correlação com os focos diários foi r = {fmt_dec(r, 2)} ({forca_correlacao(r)})"
                   if r is not None else "a correlação com os focos não pôde ser calculada")
        frases.append(
            f"A concentração média de {sis['rotulo']} foi de {fmt_dec(pm['media'])} {sis['unidade']}, "
            f"com {_dias(n_ruim)} em faixa Ruim ou pior; {parte_r} — "
            f"associação estatística, não causalidade.")
    else:
        frases.append(
            f"Não há dados de {sis.get('rotulo', 'PM2.5')} do SISAM no período; "
            f"a seção de qualidade do ar explica a indisponibilidade.")
    return frases[:4]


# ---------------------------------------------------------------------------
# 2. Parâmetros e método
# ---------------------------------------------------------------------------

def texto_metodo(ctx: dict) -> list[str]:
    reg, per = ctx["regiao"], ctx["periodo"]
    sats = ctx.get("satelites") or []
    lista_sats = ", ".join(f"{s['satelite']} ({fmt_int(s['focos'])})" for s in sats)
    paragrafos = [
        f"Região: {reg['nome_display']} ({reg['uf']}), recorte "
        f"{'municipal' if reg['tipo'] == 'municipio' else 'estadual'}. "
        f"Período: {fmt_data(per['inicio'])} a {fmt_data(per['fim'])} "
        f"({_dias(ctx['panorama']['dias_periodo'])}). "
        f"Fonte dos focos: arquivo {ctx['arquivo_nome']} do Programa Queimadas/INPE "
        f"(data.inpe.br/queimadas), com {fmt_int(ctx['n_linhas_arquivo'])} registros válidos; "
        f"o recorte resultou em {fmt_int(ctx['panorama']['total'])} focos. "
        f"Datas/horas em GMT (UTC)."
        + (f" Satélites: {lista_sats}." if lista_sats else ""),
    ]
    sis = ctx.get("sisam") or {}
    if sis.get("metodo"):
        t = f"Qualidade do ar: {sis['metodo']}"
        cob = sis.get("cobertura") or {}
        if cob.get("min") and cob.get("max"):
            t += (f" Cobertura da reanálise: {fmt_data(date.fromisoformat(cob['min']))} a "
                  f"{fmt_data(date.fromisoformat(cob['max']))}.")
        if sis.get("obtido_em"):
            quando = datetime.fromisoformat(sis["obtido_em"])
            t += (f" Dados obtidos por "
                  f"{'download em' if sis['origem'] == 'download' else 'cache local atualizado em'} "
                  f"{quando.strftime('%d/%m/%Y %H:%M')} (UTC).")
        paragrafos.append(t)
    paragrafos.append(
        "Texto gerado por templates e regras (NLG determinístico, sem LLM externo). "
        "Força da correlação de Pearson |r|: < 0,2 desprezível; 0,2–0,4 fraca; "
        "0,4–0,6 moderada; 0,6–0,8 forte; ≥ 0,8 muito forte."
        + (f" Relatório gerado em {ctx['gerado_em'].strftime('%d/%m/%Y %H:%M:%S')} (UTC)."
           if ctx.get("gerado_em") else ""))
    for aviso in per.get("avisos", []):
        paragrafos.append(f"Aviso de validação: {aviso}")
    return paragrafos


# ---------------------------------------------------------------------------
# 3. Panorama
# ---------------------------------------------------------------------------

def texto_panorama(ctx: dict) -> list[str]:
    pan, reg = ctx["panorama"], ctx["regiao"]
    if pan["dias_sem_foco"] == 0 and pan["dias_periodo"] > 1:
        dias_txt = "Houve focos em todos os dias do período."
    elif pan["dias_periodo"] == 1:
        dias_txt = "O único dia do período teve focos registrados."
    else:
        dias_txt = (f"Houve focos em {_dias(pan['dias_com_foco'])} "
                    f"({fmt_pct(pan['pct_dias_com_foco'])}) e nenhum em {_dias(pan['dias_sem_foco'])}.")
    paragrafos = [
        f"No período, {reg['nome_display']} ({reg['uf']}) somou {fmt_int(pan['total'])} focos de calor. "
        f"{dias_txt} A média diária foi de {fmt_dec(pan['media_diaria'])} focos "
        f"(mediana {fmt_dec(pan['mediana_diaria'])}; mínimo {fmt_int(pan['min_diario'])}, "
        f"máximo {fmt_int(pan['max_diario'])}). A maior sequência de dias consecutivos com focos "
        f"foi de {_dias(pan['maior_sequencia_dias_com_foco'])}.",
    ]
    if reg["tipo"] == "municipio":
        rk = ctx.get("ranking_municipios") or {}
        re_ = ctx.get("ranking_estados") or {}
        if rk:
            paragrafos.append(
                f"No contexto estadual, {reg['estado_nome']} registrou {fmt_int(rk['total_uf'])} focos; "
                f"{reg['nome_display']} respondeu por {fmt_pct(rk['participacao_pct'])} e ficou em "
                f"{fmt_int(rk['posicao'])}ª posição entre {fmt_int(rk['municipios_com_foco'])} municípios."
                + (f" {reg['estado_nome']} ocupou a {fmt_int(re_['posicao_uf'])}ª posição "
                   f"entre os estados do arquivo." if re_ else ""))
    else:
        re_ = ctx.get("ranking_estados") or {}
        rk = ctx.get("ranking_municipios") or {}
        partes = []
        if re_:
            partes.append(
                f"{reg['nome_display']} ocupou a {fmt_int(re_['posicao_uf'])}ª posição entre "
                f"{fmt_int(re_['estados_com_foco'])} estados "
                f"({fmt_pct(re_['participacao_uf_pct'])} dos focos do arquivo).")
        if rk.get("top"):
            lideres = "; ".join(f"{m['nome'].title()} ({fmt_int(m['focos'])})" for m in rk["top"][:3])
            partes.append(f"Municípios líderes: {lideres}.")
        if partes:
            paragrafos.append(" ".join(partes))
    return paragrafos


# ---------------------------------------------------------------------------
# 4. Distribuição temporal
# ---------------------------------------------------------------------------

def texto_temporal(ctx: dict) -> list[str]:
    pan, met = ctx["panorama"], ctx["metades"]
    p1, p2 = met["total_primeira_metade"], met["total_segunda_metade"]
    t = (f"A primeira metade do período concentrou {fmt_int(p1)} focos "
         f"({fmt_pct(met['pct_primeira_metade'])}) e a segunda, {fmt_int(p2)} "
         f"({fmt_pct(100 - met['pct_primeira_metade'])}).")
    if met.get("variacao_metades_pct") is not None:
        var = met["variacao_metades_pct"]
        direcao = "aumento" if var > 0 else ("redução" if var < 0 else "estabilidade")
        t += f" Da primeira para a segunda metade houve {direcao} de {fmt_pct(abs(var))}."
    if met.get("melhor_janela_total") is not None:
        t += (f" A janela de {_dias(met['janela_dias'])} com mais focos foi de "
              f"{fmt_data(met['melhor_janela_inicio'])} a {fmt_data(met['melhor_janela_fim'])} "
              f"({fmt_int(met['melhor_janela_total'])} registros, "
              f"{fmt_pct(100.0 * met['melhor_janela_total'] / pan['total'])} do período).")
    paragrafos = [t]
    if pan["pct_pico"] >= 15:
        paragrafos.append(
            f"O dia de pico ({fmt_data(pan['dia_pico'])}) concentrou {fmt_pct(pan['pct_pico'])} "
            f"do total, indicando um episódio pontual de queimas nesse dia.")
    else:
        paragrafos.append(
            f"O dia de pico ({fmt_data(pan['dia_pico'])}) respondeu por {fmt_pct(pan['pct_pico'])} "
            f"do total; os focos se distribuíram ao longo do período sem um único dia dominante.")
    return paragrafos


# ---------------------------------------------------------------------------
# 5. Distribuição espacial
# ---------------------------------------------------------------------------

def texto_espacial(ctx: dict) -> list[str]:
    reg, area = ctx["regiao"], ctx["area"]
    paragrafos = []
    if reg["tipo"] == "municipio":
        if area.get("area_km2") is not None:
            paragrafos.append(
                f"Os focos se distribuíram por uma área aproximada de {fmt_dec(area['area_km2'])} km² "
                f"(a área que envolve os pontos de detecção; não é área queimada), com centroide em "
                f"{fmt_dec(area['centroide_lat'], 3)}°, {fmt_dec(area['centroide_lon'], 3)}°. "
                f"A extensão vai de {fmt_dec(area['lat_min'], 3)}° a {fmt_dec(area['lat_max'], 3)}° "
                f"de latitude e de {fmt_dec(area['lon_min'], 3)}° a {fmt_dec(area['lon_max'], 3)}° "
                f"de longitude.")
        else:
            paragrafos.append(
                f"Com {fmt_int(area['n_pontos_distintos'])} pontos distintos de detecção, não foi "
                f"possível estimar a área de abrangência (são necessários ao menos três pontos "
                f"não colineares).")
    else:
        rk = ctx.get("ranking_municipios") or {}
        if rk.get("top"):
            lideres = "; ".join(f"{m['nome'].title()} ({fmt_int(m['focos'])} focos)" for m in rk["top"])
            t = f"Municípios com mais focos no período: {lideres}."
            if rk.get("total_uf"):
                soma = sum(m["focos"] for m in rk["top"])
                t += (f" Juntos concentraram {fmt_pct(100.0 * soma / rk['total_uf'])} dos focos "
                      f"do estado, entre {fmt_int(rk['municipios_com_foco'])} municípios com registros.")
            paragrafos.append(t)
    if not ctx.get("mapa_info", {}).get("contornos", True):
        paragrafos.append(
            "Nota: contornos municipais indisponíveis (sem rede e sem cache); "
            "o mapa mostra apenas os pontos e a extensão geográfica dos focos.")
    return paragrafos


# ---------------------------------------------------------------------------
# 6. Intensidade
# ---------------------------------------------------------------------------

def texto_intensidade(ctx: dict) -> list[str]:
    inten = ctx["intensidade"]
    paragrafos = []
    if inten.get("frp_max") is not None:
        t = (f"A potência radiativa do fogo (FRP — Fire Radiative Power) teve máximo de "
             f"{fmt_dec(inten['frp_max'])} MW (em {fmt_datahora(inten['frp_max_data'])} GMT, "
             f"satélite {inten['frp_max_satelite']}), média de {fmt_dec(inten['frp_media'])} MW "
             f"e mediana de {fmt_dec(inten['frp_mediana'])} MW.")
        if inten.get("frp_n_ausentes"):
            t += (f" {fmt_int(inten['frp_n_ausentes'])} focos "
                  f"({fmt_pct(100.0 * inten['frp_n_ausentes'] / inten['n_focos'])}) não trazem FRP "
                  f"no arquivo; as estatísticas consideram apenas os "
                  f"{fmt_int(inten['frp_n_validos'])} valores disponíveis.")
        paragrafos.append(t)
    cond = []
    if inten.get("risco_media") is not None:
        cond.append(
            f"O risco de fogo (escala 0–1 do INPE) teve média {fmt_dec(inten['risco_media'], 2)} "
            f"e máximo {fmt_dec(inten['risco_max'], 2)}.")
    if inten.get("dias_sem_chuva_media") is not None:
        cond.append(
            f"As detecções ocorreram após, em média, {fmt_dec(inten['dias_sem_chuva_media'])} dias "
            f"sem chuva (máximo {fmt_int(inten['dias_sem_chuva_max'])}), condição associada à "
            f"maior probabilidade de propagação de fogo.")
    if inten.get("precip_media") is not None:
        cond.append(
            f"A precipitação média associada às detecções foi de {fmt_dec(inten['precip_media'])} mm "
            f"(máximo {fmt_dec(inten['precip_max'])} mm).")
    if cond:
        paragrafos.append(" ".join(cond))
    biomas = ctx.get("biomas") or []
    if biomas:
        paragrafos.append(
            "Distribuição por bioma: "
            + ", ".join(f"{b['bioma']} ({fmt_pct(b['pct'])})" for b in biomas) + ".")
    return paragrafos


# ---------------------------------------------------------------------------
# 7. Qualidade do ar
# ---------------------------------------------------------------------------

def texto_qualidade_ar(ctx: dict) -> list[str]:
    sis = ctx.get("sisam") or {}
    if not sis.get("disponivel"):
        return _qualidade_ar_indisponivel(ctx)

    rotulo, unidade = sis["rotulo"], sis["unidade"]
    pm, cor, pan = ctx["pm_stats"], ctx.get("correlacao") or {}, ctx["panorama"]
    n_ruim = dias_ruim_ou_pior(ctx.get("faixas_dias"))
    paragrafos = [
        f"A série diária de {rotulo} da reanálise SISAM teve média de {fmt_dec(pm['media'])} {unidade} "
        f"no período ({_dias(pm['n_dias'])} com dado), mínima de {fmt_dec(pm['min'])} {unidade} "
        f"em {fmt_data(pm['dia_min'])} e máxima de {fmt_dec(pm['max'])} {unidade} "
        f"em {fmt_data(pm['dia_max'])}.",
        (f"Dos {fmt_int(pm['n_dias'])} dias com dado, {_dias(n_ruim)} "
         f"{'ficou' if n_ruim == 1 else 'ficaram'} em faixa Ruim ou pior; "
         f"a distribuição completa pelas faixas do SISAM está na tabela abaixo."
         if n_ruim else
         f"Nenhum dos {fmt_int(pm['n_dias'])} dias com dado ficou em faixa Ruim ou pior; "
         f"a distribuição completa pelas faixas do SISAM está na tabela abaixo."),
    ]
    if cor.get("r") is not None:
        t = (f"A correlação de Pearson entre a contagem diária de focos e a concentração de {rotulo}, "
             f"no mesmo dia, foi r = {fmt_dec(cor['r'], 2)} ({forca_correlacao(cor['r'])}; "
             f"{_pares(cor['n_pares'])}).")
    else:
        t = (f"A correlação contemporânea não pôde ser calculada "
             f"({_pares(cor.get('n_pares', 0))} válidos; é preciso variação nas duas séries).")
    if cor.get("r_lag1") is not None:
        t += (f" Com defasagem de 1 dia (focos do dia t × {rotulo} do dia t+1), "
              f"r = {fmt_dec(cor['r_lag1'], 2)} ({forca_correlacao(cor['r_lag1'])}; "
              f"{_pares(cor['n_pares_lag1'])}).")
    paragrafos.append(t)
    paragrafos.append(_interpretacao_correlacao(cor, rotulo))
    if pm["dia_max"] == pan["dia_pico"]:
        complemento = (", reforçando a associação observada no período"
                       if (cor.get("r") is not None and abs(cor["r"]) >= 0.2) else "")
        paragrafos.append(
            f"O dia de maior concentração de {rotulo} ({fmt_data(pm['dia_max'])}) coincidiu "
            f"com o dia de pico de focos{complemento}.")
    else:
        paragrafos.append(
            f"O dia de maior concentração de {rotulo} ({fmt_data(pm['dia_max'])}) não coincidiu "
            f"com o pico de focos ({fmt_data(pan['dia_pico'])}), o que sugere influência de outros "
            f"fatores (meteorologia, transporte regional, fontes locais) além das queimas detectadas.")
    return paragrafos


def _interpretacao_correlacao(cor: dict, rotulo: str) -> str:
    """Interpretação prudente, baseada em regras (nunca causal)."""
    r, r1 = cor.get("r"), cor.get("r_lag1")
    if r is None and r1 is None:
        return "Sem correlações calculáveis, não há base estatística para associar as séries neste período."
    partes = []
    if r is not None:
        if r > 0.2:
            partes.append(f"dias com mais focos tendem a coincidir com maior concentração de {rotulo}")
        elif r < -0.2:
            partes.append(f"dias com mais focos tendem a coincidir com menor concentração de {rotulo}")
        else:
            partes.append(f"a associação linear contemporânea entre focos e {rotulo} é desprezível")
    if r is not None and r1 is not None:
        if max(abs(r), abs(r1)) < 0.2:
            partes.append(
                "nem a associação contemporânea nem a defasada atingem intensidade relevante: "
                "não há padrão linear consistente entre as séries neste período")
        elif abs(r1) > abs(r) + 0.05:
            partes.append(
                "a associação é mais intensa com defasagem de 1 dia, padrão compatível com um efeito "
                "defasado da queima de biomassa sobre o material particulado — relação que sugere, "
                "mas não comprova, causalidade")
        elif abs(r) > abs(r1) + 0.05:
            partes.append(
                "a associação contemporânea é mais intensa que a defasada, ou seja, os picos das duas "
                "séries tendem a ocorrer no mesmo dia")
        else:
            partes.append("as associações contemporânea e defasada têm intensidade semelhante")
    texto = "; ".join(partes)
    return ("Em termos estatísticos, " + texto + ". Trata-se de associação observada nos dados, "
            "não de relação de causa e efeito demonstrada.")


def _qualidade_ar_indisponivel(ctx: dict) -> list[str]:
    sis = ctx.get("sisam") or {}
    per = ctx["periodo"]
    rotulo = sis.get("rotulo", "PM2.5")
    cob = sis.get("cobertura") or {}
    paragrafos = []
    if cob.get("min") and cob.get("max"):
        paragrafos.append(
            f"Não há dados de {rotulo} da reanálise SISAM para o período deste relatório "
            f"({fmt_data(per['inicio'])} a {fmt_data(per['fim'])}). A reanálise cobre "
            f"{fmt_data(date.fromisoformat(cob['min']))} a {fmt_data(date.fromisoformat(cob['max']))} "
            f"— janela que não inclui o período solicitado.")
    else:
        paragrafos.append(
            f"Esta seção não pôde ser calculada com dados reais: "
            f"{sis.get('motivo', 'dados do SISAM indisponíveis.')}")
    if sis.get("obtido_em"):
        quando = datetime.fromisoformat(sis["obtido_em"])
        origem = ("cache local atualizado em" if sis.get("origem") == "cache"
                  else "consulta realizada em")
        paragrafos.append(
            f"Última {origem} {quando.strftime('%d/%m/%Y %H:%M')} (UTC); "
            f"mesmo assim, não há valores para o período solicitado.")
    paragrafos.append(
        "Um vez online, para obter a análise de qualidade do ar (série, faixas "
        "e correlações com os focos), execute o notebook com um período dentro da cobertura do "
        "SISAM informada acima, mantendo os demais parâmetros.")
    return paragrafos


# ---------------------------------------------------------------------------
# 8. Alertas e limitações
# ---------------------------------------------------------------------------

def texto_alertas(ctx: dict) -> list[str]:
    pan, inten = ctx["panorama"], ctx["intensidade"]
    sats = ctx.get("satelites") or []
    sis = ctx.get("sisam") or {}
    alertas = [
        f"Detecção por satélite: as {fmt_int(pan['total'])} detecções vêm de "
        f"{fmt_int(len(sats))} satélites; queimas pequenas, curtas ou sob nuvens podem não ser "
        f"registradas (o total real tende a ser maior). Datas em GMT podem deslocar "
        f"marginalmente as contagens diárias.",
    ]
    partes = []
    if inten.get("frp_n_ausentes"):
        partes.append(
            f"FRP ausente em {fmt_int(inten['frp_n_ausentes'])} focos "
            f"({fmt_pct(100.0 * inten['frp_n_ausentes'] / inten['n_focos'])}): as estatísticas "
            f"refletem apenas o subconjunto com valor informado.")
    if ctx.get("area", {}).get("area_km2") is not None:
        partes.append(
            "A área de abrangência é a envoltória dos pontos — uma aproximação por cima da área "
            "efetivamente afetada; não é área queimada.")
    if partes:
        alertas.append(" ".join(partes))
    if sis.get("disponivel"):
        t = (f"O {sis['rotulo']} usado aqui é estimativa de reanálise (modelo com assimilação de "
             f"dados), não medição em estação de solo; representa a condição média diária da região.")
        cor = ctx.get("correlacao") or {}
        if (cor.get("n_pares") or 0) < 10:
            t += (f" A correlação foi calculada com apenas {_pares(cor['n_pares'])}; "
                  f"amostras pequenas tornam o coeficiente instável.")
        alertas.append(t)
    else:
        alertas.append(
            "Sem dado de qualidade do ar no período, nenhuma associação focos × poluente pôde "
            "ser avaliada neste relatório.")
    alertas.append(
        "Causalidade: este relatório descreve associações estatísticas e coincidências temporais. "
        "Nenhuma frase afirma que os focos causaram a concentração do poluente (ou vice-versa); "
        "meteorologia, transporte de fumaça e outras fontes também atuam.")
    if ctx.get("n_invalidas_removidas"):
        alertas.append(
            f"Qualidade do dado: {fmt_int(ctx['n_invalidas_removidas'])} registros do arquivo "
            f"foram descartados na validação por data/coordenada inválida.")
    return alertas


# ---------------------------------------------------------------------------
# 9. Tabela final
# ---------------------------------------------------------------------------

def tabela_final(ctx: dict) -> list[tuple[str, str]]:
    reg, per, pan = ctx["regiao"], ctx["periodo"], ctx["panorama"]
    inten, area = ctx["intensidade"], ctx["area"]
    sis = ctx.get("sisam") or {}
    cor = ctx.get("correlacao") or {}
    rk = ctx.get("ranking_municipios") or {}
    re_ = ctx.get("ranking_estados") or {}
    linhas = [
        ("Região", f"{reg['nome_display']} ({reg['uf']}) — {reg['tipo']}"),
        ("Período", f"{fmt_data(per['inicio'])} a {fmt_data(per['fim'])}"),
        ("Total de focos", fmt_int(pan["total"])),
        ("Dias no período", fmt_int(pan["dias_periodo"])),
        ("Dias com focos", f"{fmt_int(pan['dias_com_foco'])} ({fmt_pct(pan['pct_dias_com_foco'])})"),
        ("Média diária de focos", fmt_dec(pan["media_diaria"])),
        ("Dia de pico", f"{fmt_data(pan['dia_pico'])} ({fmt_int(pan['focos_pico'])} focos)"),
        ("Maior sequência de dias com focos", fmt_int(pan["maior_sequencia_dias_com_foco"])),
    ]
    comp = ctx.get("comparativo") or {}
    if comp.get("disponivel"):
        direcao, var = _variacao(pan["total"], comp["total_anterior"])
        linhas.append(("Período anterior (mesma duração)",
                       f"{fmt_int(comp['total_anterior'])} focos"
                       + (f" ({direcao} de {fmt_pct(var)})" if var is not None else "")))
    else:
        linhas.append(("Período anterior (mesma duração)", "indisponível no arquivo"))
    if reg["tipo"] == "municipio" and rk:
        linhas.append(("Posição no estado",
                       f"{fmt_int(rk['posicao'])}ª de {fmt_int(rk['municipios_com_foco'])} municípios"))
        linhas.append(("Participação nos focos do estado", fmt_pct(rk["participacao_pct"])))
    if re_:
        linhas.append((f"Posição de {reg['uf']} no arquivo",
                       f"{fmt_int(re_['posicao_uf'])}ª de {fmt_int(re_['estados_com_foco'])} estados"))
    linhas += [
        ("FRP máximo (MW)", fmt_dec(inten.get("frp_max")) if inten.get("frp_max") is not None else "indisponível"),
        ("FRP médio (MW)", fmt_dec(inten.get("frp_media")) if inten.get("frp_media") is not None else "indisponível"),
        ("Risco de fogo médio (0–1)", fmt_dec(inten.get("risco_media"), 2) if inten.get("risco_media") is not None else "indisponível"),
        ("Dias sem chuva nas detecções (média)", fmt_dec(inten.get("dias_sem_chuva_media")) if inten.get("dias_sem_chuva_media") is not None else "indisponível"),
        ("Precipitação média (mm)", fmt_dec(inten.get("precip_media")) if inten.get("precip_media") is not None else "indisponível"),
        ("Área de abrangência (km²)", fmt_dec(area["area_km2"]) if area.get("area_km2") is not None else "não estimável"),
    ]
    if sis.get("disponivel"):
        pm = ctx["pm_stats"]
        linhas += [
            (f"{sis['rotulo']} médio ({sis['unidade']})", fmt_dec(pm["media"])),
            (f"{sis['rotulo']} máximo ({sis['unidade']})", f"{fmt_dec(pm['max'])} em {fmt_data(pm['dia_max'])}"),
            ("Correlação de Pearson (mesmo dia)",
             f"r = {fmt_dec(cor['r'], 2)} ({forca_correlacao(cor.get('r'))})" if cor.get("r") is not None else "não calculável"),
            ("Correlação com defasagem de 1 dia",
             f"r = {fmt_dec(cor['r_lag1'], 2)} ({forca_correlacao(cor.get('r_lag1'))})" if cor.get("r_lag1") is not None else "não calculável"),
            ("Dias em faixa Ruim ou pior (SISAM)", fmt_int(dias_ruim_ou_pior(ctx.get("faixas_dias")))),
        ]
    else:
        linhas.append((f"{sis.get('rotulo', 'PM2.5')} (SISAM)", "indisponível no período"))
    return linhas

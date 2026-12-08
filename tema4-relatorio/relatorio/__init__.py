"""Pacote auxiliar do relatório automatizado de focos de calor (Tema 4).

Módulos:
    carregamento -- leitura e validação do CSV do INPE;
    agregacoes   -- séries, rankings, intensidade, área e correlações;
    graficos     -- figuras estáticas (matplotlib);
    mapa         -- mapa de focos com contornos municipais (geopandas);
    texto        -- geração de linguagem natural determinística (NLG);
    sisam        -- download/cache da reanálise de qualidade do ar (SISAM/INPE);
    relatorio    -- montagem do HTML final autocontido.
"""

from . import carregamento, agregacoes, graficos, mapa, texto, sisam, relatorio

__all__ = ["carregamento", "agregacoes", "graficos", "mapa", "texto", "sisam", "relatorio"]

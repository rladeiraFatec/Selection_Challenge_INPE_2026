// Mapa interativo das ocorrências de fogo (Tema 3)
// Autor: Ricardo Ladeira

// Mapa centralizado em Caracaraí / RR
const mapa = L.map("mapa").setView([1.82, -61.13], 10);

L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  attribution: "© OpenStreetMap",
  maxZoom: 18,
}).addTo(mapa);

const camadaContorno = L.geoJSON(null, {
  style: { color: "#1565c0", weight: 1.5, fill: false, dashArray: "5 5" },
}).addTo(mapa);

const camadaEventos = L.geoJSON(null, {
  style: estiloEvento,
  onEachFeature: aoCriarEvento,
}).addTo(mapa);

// ---------------------------------------------------------------------------
// Retorna a cor do evento conforme o FRP máximo.
function corPorFrp(frp) {
  if (frp < 0) return "#9e9e9e";
  if (frp < 10) return "#ffe082";
  if (frp < 50) return "#ffb74d";
  if (frp < 100) return "#ff7043";
  if (frp < 200) return "#e53935";
  return "#8e0000";
}

// Define o estilo do polígono de cada evento.
function estiloEvento(feature) {
  const cor = corPorFrp(feature.properties.frp_max);
  return { color: cor, weight: 1, fillColor: cor, fillOpacity: 0.6 };
}

// Converte 'AAAA-MM-DD HH:MM' em 'DD/MM/AAAA HH:MM'.
function formatarData(texto) {
  if (!texto) return "–";
  const [data, hora] = texto.split(" ");
  const [ano, mes, dia] = data.split("-");
  return `${dia}/${mes}/${ano} ${hora ? hora.slice(0, 5) : ""}`.trim();
}

// Monta a query string com o município selecionado.
function parametros() {
  const municipio = document.getElementById("municipio").value;
  return municipio ? `?municipio_id=${municipio}` : "";
}

// ---------------------------------------------------------------------------
// Preenche o popup com os atributos do evento.
function aoCriarEvento(feature, layer) {
  const p = feature.properties;

  layer.bindPopup(
    `<div class="popup">
            <h3>Evento #${p.evento_id} (${p.tipo})</h3>
            <table>
                <tr><td>Início</td><td>${formatarData(p.inicio)}</td></tr>
                <tr><td>Fim</td><td>${formatarData(p.fim)}</td></tr>
                <tr><td>Duração</td><td>${p.duracao_h} h</td></tr>
                <tr><td>Focos</td><td>${p.n_focos}</td></tr>
                <tr><td>Área</td><td>${p.area_km2} km²</td></tr>
                <tr><td>FRP máx.</td><td>${p.frp_max >= 0 ? p.frp_max + " MW" : "sem dado"}</td></tr>
                <tr><td>FRP soma</td><td>${p.frp_soma >= 0 ? p.frp_soma + " MW" : "sem dado"}</td></tr>
                <tr><td>Risco máx.</td><td>${p.risco_fogo_max}</td></tr>
                <tr><td>Município</td><td>${p.municipio} / ${p.estado}</td></tr>
                <tr><td>Bioma</td><td>${p.bioma}</td></tr>
                <tr><td>Satélites</td><td>${p.satelites}</td></tr>
            </table>
        </div>`,
    { maxWidth: 320 },
  );
}

// ---------------------------------------------------------------------------
// Carrega a lista de municípios em ordem alfabética.
function carregarMunicipios() {
  return fetch("/api/municipios")
    .then((resposta) => resposta.json())
    .then((municipios) => {
      municipios.sort((a, b) => a.municipio.localeCompare(b.municipio, "pt-BR"));

      const select = document.getElementById("municipio");
      select.innerHTML = "";

      municipios.forEach((municipio) => {
        const opcao = document.createElement("option");
        opcao.value = municipio.municipio_id;
        opcao.textContent =
          `${municipio.municipio} / ${municipio.estado} ` +
          `(${plural(municipio.n_focos, "foco", "focos")})`;
        select.appendChild(opcao);
      });

      const padrao = String(window.MUNICIPIO_PADRAO);
      if (municipios.some((m) => String(m.municipio_id) === padrao)) {
        select.value = padrao;
      }
    });
}

// Desenha o contorno do município selecionado.
function desenharContorno() {
  const municipio = document.getElementById("municipio").value;
  if (!municipio) return Promise.resolve();

  return fetch(`/api/contorno/${municipio}`)
    .then((resposta) => resposta.json())
    .then((dados) => {
      camadaContorno.clearLayers();
      if (dados.features && dados.features.length) {
        camadaContorno.addData(dados);
      }
    });
}

// Busca e desenha os eventos do município.
function carregarEventos() {
  return fetch(`/api/eventos${parametros()}`)
    .then((resposta) => resposta.json())
    .then((dados) => {
      camadaEventos.clearLayers();
      camadaEventos.addData(dados);

      if (dados.features && dados.features.length) {
        mapa.fitBounds(camadaEventos.getBounds(), {
          padding: [24, 24],
          maxZoom: 11,
        });
      }
    });
}

// Devolve 'N singular' ou 'N plural'.
function plural(quantidade, singular, plural) {
  return `${quantidade} ${quantidade === 1 ? singular : plural}`;
}

// Escapa caracteres HTML para evitar injeção no resumo.
function escaparHtml(texto) {
  return String(texto)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

// Atualiza a faixa de resumo do município.
function carregarResumo() {
  return fetch(`/api/estatisticas${parametros()}`)
    .then((resposta) => resposta.json())
    .then((dados) => {
      const t = dados.totais;

      const linhas = [
        `${plural(t.focos, "foco", "focos")}/mês • ` +
          `${plural(t.eventos, "evento", "eventos")}/mês ` +
          `(${plural(t.eventos_agregados, "agregado", "agregados")}, ` +
          `${plural(t.eventos_isolados, "isolado", "isolados")}) • ` +
          `${Number(t.area_km2).toLocaleString("pt-BR")} km²`,
      ];

      if (dados.serie_diaria && dados.serie_diaria.length) {
        const pico = dados.serie_diaria.reduce((maior, item) =>
          item.focos > maior.focos ? item : maior
        );
        const [ano, mes, dia] = pico.dia.split("-");
        linhas.push(
          `<strong>Pico no município</strong>: ` +
            `${pico.focos.toLocaleString("pt-BR")} focos em ${dia}/${mes}`
        );
      }

      linhas.push("Selecione o evento com o mouse para mais informações");

      document.getElementById("resultado").innerHTML = linhas.join("<br>");
    });
}

// Recarrega contorno, eventos e resumo.
function atualizar() {
  Promise.all([desenharContorno(), carregarEventos(), carregarResumo()]).catch(
    (erro) => console.error("Erro ao atualizar:", erro),
  );
}

document.getElementById("municipio").addEventListener("change", atualizar);

carregarMunicipios()
  .then(() => atualizar())
  .catch((erro) => console.error("Erro na inicialização:", erro));

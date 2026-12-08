
### Onde o modelo concordou

- Na grade de 1 km, **58,4%** das células modeladas também
  têm cicatriz AQ1km (precisão) e **90,1%** das células AQ1km
  foram cobertas pelo modelo (recall). O **IoU é 0,549** e o
  **F1 é 0,709**.
- Em área, o modelo cobre **88,9%** do AQ1km. O recall alto
  indica que a união de células de 1 km ao redor das detecções recupera a maior parte das
  cicatrizes grandes do produto.
- **99 de 267 eventos** (37,1%)
  têm boa concordância local (IoU ≥ 0,50). O caso
  `EVT_0001`, com 7.501 focos, área de
  331,0 km² e IoU 0,638, é um exemplo de
  evento compacto e prolongado em que o modelo e o AQ1km ocupam basicamente a mesma área.
- Esses casos são compatíveis com incêndios de extensão suficiente para gerar múltiplas
  detecções e uma cicatriz contínua de pelo menos 1 km, que o AQ1km consegue representar.

### Onde o modelo superestimou (áreas sem cicatriz correspondente)

- A precisão (**58,4%**) é menor que o recall
  (**90,1%**): há **897 células
  FP** (897,0 km²), enquanto o FN é
  **138 células** (138,0 km²).
- O modelo tem **2.158,0 km²**, contra **1.384,8 km²** do
  AQ1km: a razão modelo/AQ1km é **1,56**. A união de
  células de 1 km ocupadas por qualquer detecção é mais generosa que a cicatriz mapeada.
- **123 eventos** (46,1%) não têm nenhuma sobreposição
  com o AQ1km. O exemplo `EVT_0247` tem 26 focos,
  25,6 km² e **26,0 km²** de FP
  (IoU 0,000).
- Na soma das janelas locais, **22,5%** do FP vem de eventos com
  **menos de 10 focos**. Isso é compatível com fogos pequenos/rápidos, detecções isoladas,
  fumaça ou pixels de borda: uma única célula de 1 km já cria 1 km² de área modelada, mas o
  AQ1km pode não mapear essa célula se a cicatriz for sub-pixel ou transitória.
- A ausência de convex hull evita preencher grandes vazios, mas a união de células ainda
  **superestima a continuidade** quando as detecções estão dispersas: cada foco “ocupa” uma
  célula inteira de 1 km², mesmo que o fogo real seja menor. A resolução de 1 km do AQ1km
  impõe a mesma unidade mínima, mas o produto pode omitir queimas abaixo desse limiar.
- Nuvens, fumaça e falhas de detecção também podem gerar focos sem cicatriz correspondente no
  mês, sobretudo quando a detecção é de curta duração ou de baixa intensidade.

### Onde o modelo omitiu cicatrizes (FN)

- O FN global é **138 km²**. A maior componente conexa de FN tem
  **4,0 km²** (2,9% do FN), em
  **4 células**; há **104 componentes** FN no total.
- Cicatrizes sem cobertura do modelo podem ocorrer quando o fogo não gerou detecções
  suficientes (sub-bosque, fogo rápido, nuvens, fumaça, intervalo de overpass) ou quando as
  detecções existentes estão a mais de 2 km / 48 h umas das outras e não formam evento.
- O AQ1km é **mensal**: ele pode incluir cicatrizes de queimas que ocorreram em datas nas
  quais não há foco no recorte, ou que foram mapeadas por composição mensal mesmo com
  detecções esparsas. Isso contribui para FN, especialmente em áreas grandes e heterogêneas.
- A janela local por evento também pode classificar como FN uma cicatriz de outro evento
  próximo que caiu dentro do bounding box; por isso a métrica global é a referência principal.

### Efeito do agrupamento, da cobertura e da resolução

- O agrupamento por componentes conexos (2 km / 48 h) produz **267 eventos**.
  A **partição** dos focos em eventos é incerta: single-linkage pode encadear detecções
  próximas e formar complexos maiores que um incêndio individual. A validação mede a
  concordância da pegada agregada, não a divisão exata em eventos.
- A cobertura de detecções não é uniforme: **GOES-16** concentra
  **26,6%** dos focos, e alguns satélites não reportam FRP.
  A regra não usa satélite nem FRP justamente para não criar eventos artificiais, mas a
  densidade de overpasses afeta o número de detecções e, portanto, a área modelada.
- A grade de 1 km é adequada para comparar com o AQ1km, mas **não resolve** fogos menores que
  uma célula. A conclusão é de concordância espacial em 1 km, não de acurácia de área em
  escala fina.
- Em resumo: o modelo é **sensível (recall alto)** para cicatrizes grandes, mas **pouco
  específico (precisão menor)** para fogos pequenos/dispersos. O AQ1km, por sua vez, tem
  omissões próprias. A concordância deve ser lida como evidência espacial convergente, não
  como validação de verdade de campo.

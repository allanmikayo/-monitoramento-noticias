/* Aba "Mercado Primário" (23/09/2026; reorganizada para crédito em
 * 26/10/2026) -- ver templates/primario.html,
 * app/primario/queries.py e o padrão de gráficos em chart-padrao.js.
 *
 * Uma chamada só (/api/primario/dados) traz todos os blocos: a base tem
 * poucos milhares de linhas e todo bloco reusa o mesmo recorte, então pedir
 * bloco por bloco seria pagar várias idas ao banco pela mesma tabela.
 */
(function () {
  // 30/11/2026: aba enxugada (sem estreantes, ticket, taxas, "ficaram no
  // balanço" e fila); tabelas no formato do relatório semanal; FIDC abre
  // desmarcado; colunas com 40% de espaçamento (como no Excel).
  // 04/11/2026: entraram notas comerciais, notas promissórias, CDCA e CR.
  // Laranja = dívida emitida pela própria empresa; preto e cinzas =
  // securitização. NP e CDCA quase não aparecem (poucas ofertas na base).
  // 04/11/2026 (2): FIDC e CPR-F, para fechar com o "renda fixa" da ANBIMA.
  const ORDEM = ["DEB", "NC", "NP", "CPR", "CRI", "CRA", "CDC", "CR", "FID"];
  const CORES = { DEB: "#FF6200", NC: "#ffa366", NP: "#ffd2b3", CPR: "#c44d00", CRI: "#111111", CRA: "#4a4a4a",
    CDC: "#8a8a8a", CR: "#bdbdbd", FID: "#3f6fa8" };
  const ROTULO = { DEB: "Debêntures", NC: "Notas comerciais", NP: "Notas promissórias", CPR: "CPR-F", CRI: "CRI",
    CRA: "CRA", CDC: "CDCA", CR: "CR", FID: "FIDC" };
  const SIGLA = (i) => ({ CDC: "CDCA", FID: "FIDC", CPR: "CPR-F" }[i] || i);
  // Ofertas por subscritor: LARANJA é o que ficou com instituição financeira,
  // preto e cinzas são o papel efetivamente distribuído. A cor carrega a
  // leitura -- encarteirou ou colocou.
  const GRUPOS = [
    ["qtd_bancos_consorcio", "Bancos do consórcio", "#FF6200"],
    ["qtd_outras_if", "Outras inst. financeiras", "#ffa366"],
    ["qtd_fundos", "Fundos", "#111111"],
    ["qtd_pessoa_natural", "Pessoa física", "#6b6b6b"],
    ["qtd_institucionais", "Previdência e seguradoras", "#9a9a9a"],
    ["qtd_estrangeiro", "Estrangeiro", "#c9c9c9"],
    ["qtd_outros", "Outros", "#e4e4e4"],
  ];
  const estado = { janela: "12m", instrumentos: ORDEM.filter((i) => i !== "FID"), incentivada: "", base: "encerramento",
    ordem: "volume", periodo: "semana" };
  let ultimo = null;
  // Colunas com 40% de espaçamento entre elas (gap width do Excel).
  const COLUNA = { barPercentage: 1 / 1.4, categoryPercentage: 1 };
  const ROTULO_RELATORIO = { DEB: "Debêntures", NC: "Notas Comerciais", NP: "Notas Promissórias", CPR: "CPR-F",
    CRI: "CRIs", CRA: "CRAs", CDC: "CDCAs", CR: "CRs", FID: "FIDCs" };
  const MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro",
    "Outubro", "Novembro", "Dezembro"];
  const MES_CURTO = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
  // "2026-11-26" -> "26-nov"
  const diaMes = (iso) => (iso ? `${Number(iso.slice(8, 10))}-${MES_CURTO[Number(iso.slice(5, 7)) - 1]}` : "—");
  // "23 a 27 de Novembro" / "28 de Outubro a 1 de Novembro"
  function intervalo(ini, fim) {
    const d = (x) => Number(x.slice(8, 10));
    const m = (x) => MESES[Number(x.slice(5, 7)) - 1];
    return ini.slice(0, 7) === fim.slice(0, 7) ? `${d(ini)} a ${d(fim)} de ${m(fim)}` : `${d(ini)} de ${m(ini)} a ${d(fim)} de ${m(fim)}`;
  }
  const graficos = {};

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const n1 = (v) => (v ?? 0).toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const bi = (v) => `R$ ${n1(v)} bi`;
  // Valor zero aqui quase sempre é campo não preenchido pela CVM, não uma
  // oferta de R$ 0 -- mostrar "0" seria afirmar algo que a fonte não diz.
  const mn = (v) => (v ? v.toLocaleString("pt-BR", { maximumFractionDigits: 0 }) : "—");
  const dm = (iso) => (iso ? iso.slice(8, 10) + "/" + iso.slice(5, 7) : "—");
  // Com janela de 12 ou 24 meses, dia/mês sem ano vira armadilha.
  const dma = (iso) => (iso ? dm(iso) + "/" + iso.slice(2, 4) : "—");

  function query() {
    const p = new URLSearchParams({ janela: estado.janela, base: estado.base });
    estado.instrumentos.forEach((i) => p.append("instrumento", i));
    if (estado.incentivada) p.set("incentivada", estado.incentivada);
    return p.toString();
  }

  // A fonte fica ABAIXO de cada visual, com a data do dado -- padrão da casa.
  function escreverFonte(id, ate) {
    const el = $(id);
    if (el) el.textContent = `Fonte: CVM (Dados Abertos) e Itaú BBA (dado disponível até ${dm(ate)})`;
  }

  function destruir(nome) {
    if (graficos[nome]) { graficos[nome].destroy(); delete graficos[nome]; }
  }

  function grafMensal(serie) {
    destruir("mes");
    const datas = serie.map((s) => s.mes);
    graficos.mes = new Chart($("chart-primario-mes").getContext("2d"), {
      type: "bar",
      data: {
        labels: datas,
        datasets: [
          ...estado.instrumentos.map((i) => ({
            label: ROTULO[i], data: serie.map((s) => s[i]),
            backgroundColor: CORES[i], borderRadius: 2, ...COLUNA, order: 2,
          })),
          // Média mensal da janela: diz de relance se o mês está acima ou
          // abaixo do ritmo do período.
          {
            type: "line", label: "Média mensal", order: 1, stack: "media",
            data: serie.map(() => serie.reduce((a, s) => a + s.total, 0) / (serie.length || 1)),
            borderColor: "#6b6b6b", borderDash: [5, 4], borderWidth: 1.5, pointRadius: 0, fill: false,
          },
        ],
      },
      options: PADRAO_GRAFICO.eixoData(datas, {
        responsive: true,
        plugins: { legend: { display: true, position: "bottom" } },
        scales: {
          x: { stacked: true },
          y: { stacked: true, beginAtZero: true },
        },
      }),
    });
  }

  function grafDistribuicao(tri) {
    destruir("dist");
    graficos.dist = new Chart($("chart-primario-dist").getContext("2d"), {
      type: "bar",
      data: {
        labels: tri.map((t) => t.trimestre.replace("-", " ")),
        datasets: GRUPOS.map(([campo, rotulo, cor]) => ({
          label: rotulo, data: tri.map((t) => t[campo]),
          backgroundColor: cor, borderRadius: 2, ...COLUNA,
        })),
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { display: true, position: "bottom" },
          tooltip: {
            callbacks: {
              label: (i) => `${i.dataset.label}: ${n1(i.parsed.y)}%`,
              afterBody: (itens) => `Base de ${bi(tri[itens[0].dataIndex].volume)} encerrados`,
            },
          },
        },
        scales: {
          x: { stacked: true, grid: { display: false } },
          y: { stacked: true, beginAtZero: true, max: 100 },
        },
      },
    });
  }

  // Setor: "Não classificado" fica por último e em cinza -- é o tamanho do
  // que a taxonomia não cobre, não um setor.
  function grafSetores(lista) {
    destruir("setor");
    const top = lista.filter((s) => s.setor !== "Não classificado").slice(0, 12);
    const nc = lista.find((s) => s.setor === "Não classificado");
    if (nc) top.push(nc);
    graficos.setor = new Chart($("chart-primario-setor").getContext("2d"), {
      type: "bar",
      data: {
        labels: top.map((s) => s.setor),
        datasets: [{
          label: "Volume emitido", data: top.map((s) => s.volume),
          backgroundColor: top.map((s) => (s.setor === "Não classificado" ? "#c9c9c9" : "#FF6200")),
          borderRadius: 2, ...COLUNA,
        }],
      },
      options: {
        indexAxis: "y", responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: {
            label: (i) => `${i.dataset.label}: ${bi(i.parsed.x)}`,
            afterBody: (it) => `${n1(top[it[0].dataIndex].share)}% do volume da janela`,
          } },
        },
        scales: {
          x: { beginAtZero: true },
          y: { grid: { display: false }, ticks: { autoSkip: false } },
        },
      },
    });
  }

  const pct = (v) => (v == null ? "—" : `${Math.round(v)}%`);
  const variacao = (v) => {
    if (v == null) return "";
    const p = v * 100;
    return `${p >= 0 ? "+" : ""}${n1(p)}%`;
  };

  function corpo(id, linhas, montar, vazio) {
    const tb = document.querySelector(`#${id} tbody`);
    const colunas = document.querySelectorAll(`#${id} thead th`).length;
    tb.innerHTML = linhas.length ? linhas.map(montar).join("")
      : `<tr><td colspan="${colunas}" class="muted">${vazio}</td></tr>`;
  }

  function desenharEmissores() {
    const lista = estado.ordem === "ofertas" ? ultimo.emissores_por_ofertas : ultimo.emissores;
    corpo("tabela-emissores", lista, (e) => `
      <tr><td class="col-texto">${esc(e.nome)}</td>
        <td class="col-texto muted small">${esc(e.grupo || "—")}</td>
        <td class="col-texto">${esc(e.setor)}</td>
        <td class="muted small">${esc(e.instrumentos.map(SIGLA).join(", "))}</td>
        <td>${e.ofertas}</td>
        <td><b>${mn(e.volume)}</b></td>
        <td>${pct(e.pct_consorcio)}</td></tr>`,
      "Sem emissores na janela.");
  }

  // Totalizador por instrumento das duas tabelas do relatório (30/11/2026).
  function resumoRelatorio(r) {
    const por = {};
    const somar = (lista, lado) => lista.forEach((o) => {
      const x = por[o.instrumento] || (por[o.instrumento] = { book: 0, nBook: 0, reg: 0, nReg: 0 });
      x[lado] += o.valor || 0;
      x[lado === "book" ? "nBook" : "nReg"] += 1;
    });
    somar(r.bookbuilding, "book");
    somar(r.registradas, "reg");
    const inst = ORDEM.filter((i) => por[i]);
    const tb = document.querySelector("#tabela-resumo-relatorio tbody");
    if (!inst.length) { tb.innerHTML = '<tr><td colspan="5" class="muted">Nenhuma oferta no período.</td></tr>'; return; }
    const tot = inst.reduce((t, i) => ({ book: t.book + por[i].book, nBook: t.nBook + por[i].nBook,
      reg: t.reg + por[i].reg, nReg: t.nReg + por[i].nReg }), { book: 0, nBook: 0, reg: 0, nReg: 0 });
    const n = (v) => (v ? v.toLocaleString("pt-BR") : "—");
    const linha = (rot, x, cls) => `<tr${cls ? ` class="${cls}"` : ""}><td>${rot}</td><td>${n(x.book)}</td><td>${n(x.nBook)}</td>
      <td>${n(x.reg)}</td><td>${n(x.nReg)}</td></tr>`;
    tb.innerHTML = inst.map((i) => linha(ROTULO_RELATORIO[i] || i, por[i])).join("") + linha("Total", tot, "linha-total");
  }

  function desenharRelatorio() {
    const r = ultimo.relatorio[estado.periodo];
    $("titulo-relatorio").textContent = estado.periodo === "semana" ? "Ofertas da Semana" : "Ofertas do Mês";
    document.querySelectorAll(".rel-intervalo").forEach((el) => { el.textContent = intervalo(r.inicio, r.fim); });
    const linha = (o) => `<tr><td>${diaMes(o.data)}</td><td>${ROTULO_RELATORIO[o.instrumento] || o.instrumento}</td>
      <td>${esc((o.nome || "").toLocaleUpperCase("pt-BR"))}</td><td>${mn(o.valor)}</td></tr>`;
    resumoRelatorio(r);
    corpo("tabela-bookbuilding", r.bookbuilding, linha, "Nenhuma oferta aguardando bookbuilding no período.");
    corpo("tabela-registradas", r.registradas, linha, "Nenhuma oferta registrada no período.");
  }

  async function carregar() {
    const r = await fetch(`/api/primario/dados?${query()}`, { credentials: "same-origin" });
    if (!r.ok) return;
    const d = await r.json();
    ultimo = d;
    const porRegistro = d.base === "registro";
    const k = d.kpis;
    const temAnterior = k.volume_anterior != null;
    $("primario-csv").href = `/api/primario/ofertas.csv?${query()}`;
    $("primario-ate").textContent = `Dados até: ${dm(d.disponivel_ate)}`;

    $("pk-volume").textContent = bi(k.volume);
    $("pk-volume-sub").textContent = temAnterior
      ? `${variacao(k.variacao)} vs ${dma(d.inicio_anterior)}–${dma(d.fim_anterior)}` : "";
    $("pk-volume-sub").className = "kpi-delta " + (k.variacao == null ? "muted" : k.variacao >= 0 ? "cell-fechamento" : "cell-abertura");
    $("pk-emissores").textContent = k.emissores.toLocaleString("pt-BR");
    $("pk-ofertas").textContent = k.ofertas.toLocaleString("pt-BR");
    $("pk-encarteirado").textContent = `${n1(k.encarteirado_pct)}%`;
    $("pk-fundos-pf").textContent = `${n1(k.fundos_pf_pct)}%`;

    $("titulo-serie").textContent = porRegistro ? "Volume Registrado por Mês (R$ bilhões)" : "Volume Encerrado por Mês (R$ bilhões)";

    grafMensal(d.serie);
    grafSetores(d.setores);
    grafDistribuicao(d.distribuicao);
    ["fonte-primario-mes", "fonte-primario-dist", "fonte-emissores"].forEach((id) => escreverFonte(id, d.disponivel_ate));
    const nc = d.setores.find((s) => s.setor === "Não classificado");
    $("fonte-primario-setor").textContent = `Setor identificado em ${n1(100 - (nc ? nc.share : 0))}% do volume. `
      + `Fonte: CVM (Dados Abertos) e Itaú BBA (dado disponível até ${dm(d.disponivel_ate)})`;
    $("fonte-relatorio").textContent = `Fonte: CVM e Itaú BBA. (*) Emissões com volume superior a R$ 75 milhões. `
      + `Dado disponível até ${dm(d.disponivel_ate)}.`;
    desenharEmissores();
    desenharRelatorio();
  }

  // Ordem da tabela e período do relatório não refazem a consulta: os dois
  // já vêm prontos na mesma resposta.
  function abasLocais(id, campo, desenhar) {
    document.querySelectorAll(`#${id} .win-btn`).forEach((b) => {
      b.addEventListener("click", () => {
        document.querySelectorAll(`#${id} .win-btn`).forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        estado[campo] = b.dataset[campo];
        if (ultimo) desenhar();
      });
    });
  }
  abasLocais("primario-ordem", "ordem", desenharEmissores);
  abasLocais("primario-periodo", "periodo", desenharRelatorio);

  function abas(id, campo, rotuloUso) {
    document.querySelectorAll(`#${id} .win-btn`).forEach((b) => {
      b.addEventListener("click", () => {
        document.querySelectorAll(`#${id} .win-btn`).forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        estado[campo] = b.dataset[campo];
        if (window.registrarUso) registrarUso("filtro", `${rotuloUso}: ${b.textContent.trim()}`);
        carregar();
      });
    });
  }
  abas("primario-janela", "janela", "Janela");
  abas("primario-base", "base", "Data");

  // Instrumento é multi-seleção: desmarcar todos não faz sentido (a tela
  // ficaria vazia sem motivo), então o último marcado não sai.
  document.querySelectorAll("#primario-instrumentos .win-btn").forEach((b) => {
    b.addEventListener("click", () => {
      const i = b.dataset.instrumento;
      const marcado = estado.instrumentos.includes(i);
      if (marcado && estado.instrumentos.length === 1) return;
      estado.instrumentos = marcado ? estado.instrumentos.filter((x) => x !== i)
        : [...estado.instrumentos, i].sort((a, c) => ORDEM.indexOf(a) - ORDEM.indexOf(c));
      b.classList.toggle("active", !marcado);
      if (!marcado && window.registrarUso) registrarUso("filtro", "Instrumento: " + b.textContent.trim());
      carregar();
    });
  });

  $("primario-incentivada").addEventListener("change", (e) => {
    estado.incentivada = e.target.value;
    if (window.registrarUso && e.target.value) registrarUso("filtro", "Incentivadas: " + e.target.selectedOptions[0].text);
    carregar();
  });

  carregar();
})();

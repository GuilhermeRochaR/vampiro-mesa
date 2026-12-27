/* Evolução (a árvore de poderes do personagem) e catálogo ilustrado (clãs, raças, classes, profissões), com o estúdio de
   imagens do dono da mesa. Vale para todas as mesas: o que é do jogo vem de window.EVOLUCAO (evolucao.js). */
window.CATALOGO = (() => {
  const E = window.EVOLUCAO;
  if (!E) return null;
  const el = (h) => { const t = document.createElement("template"); t.innerHTML = h.trim(); return t.content.firstElementChild; };
  const ICONE = { tem: "✓", pode: "◆", falta: "nº", outro: "◇" };
  let eu = E.ler(null), temFicha = false, imagens = {}, dono = false, est = null, relogio = 0, focoAntes = null;
  let vista = "evolucao", escolhido = null, aberto = "", estudio = false, motor = "", qualidade = "medium";
  const rascunhos = {};                      // item -> texto do pedido ainda não enviado

  /* ---------- botões que abrem ---------- */
  const janela = el(`<div class="janela" id="janelaEvo" role="dialog" aria-modal="true" aria-label="Evolução e ${esc(E.plural)}" hidden><div class="caixa">
    <header class="evo-topo"><div class="evo-abas" role="tablist">
        <button type="button" class="liso" role="tab" data-v="evolucao">Evolução</button><button type="button" class="liso" role="tab" data-v="catalogo">${esc(E.plural)}</button></div>
      <div class="evo-quem"></div><button type="button" class="sec" id="fecharEvo" aria-label="Fechar">✕</button></header>
    <div class="evo-corpo" tabindex="-1"></div></div></div>`);
  document.body.appendChild(janela);
  const corpo = janela.querySelector(".evo-corpo");
  const aba = el(`<button type="button" id="abaEvolucao">${esc(E.aba)}</button>`);
  const abas = document.getElementById("abas"); if (abas) abas.appendChild(aba);
  aba.addEventListener("click", () => abrir("evolucao"));
  const menu = document.getElementById("menuEvolucao");
  if (menu) {
    menu.hidden = false; menu.querySelector("small").textContent = E.resumoMenu;
    menu.addEventListener("click", () => { document.getElementById("janelaMenu").hidden = true; abrir("evolucao"); });
  }

  function abrir(v, item) {
    focoAntes = document.activeElement;
    vista = v || vista; if (item) { if (v === "catalogo") aberto = item; else escolhido = item; }
    janela.hidden = false; desenhar(); corpo.focus({ preventScroll: true }); buscar();
  }
  function fechar() {
    janela.hidden = true; clearTimeout(relogio); esconder();
    if (focoAntes && focoAntes.focus) focoAntes.focus();
  }
  function esconder() { if (typeof esconderDica === "function") esconderDica(); if (typeof dica !== "undefined") dica.style.opacity = 0; }

  async function buscar() {
    try {
      const j = await (await api("api/catalogo")).json();
      const mudou = JSON.stringify(j.imagens) !== JSON.stringify(imagens) || dono !== !!j.estudio;
      imagens = j.imagens || {}; dono = !!j.estudio;
      if (dono && !est) await buscarEstudio();
      if (mudou && !janela.hidden) desenhar();
    } catch (e) { /* sem as imagens, os desenhos simples ficam no lugar */ }
  }
  async function buscarEstudio() {
    try { const j = await (await api("api/estudio")).json(); if (!j.erro) { est = j; if (!motor) motor = j.motores.local ? "local" : "openai"; } } catch (e) {}
  }
  /* enquanto há imagem sendo feita, a tela se atualiza sozinha */
  function vigiar() {
    clearTimeout(relogio);
    if (janela.hidden || !est || !(est.fazendo || est.fila.length)) return;
    relogio = setTimeout(async () => {
      const antes = JSON.stringify(est); await buscarEstudio();
      if (JSON.stringify(est) !== antes && !janela.hidden && vista === "catalogo") desenhar(); else vigiar();
    }, 2500);
  }

  /* ---------- desenho simples no lugar da imagem que ainda não existe ---------- */
  const simples = c => `<span class="evo-simples" style="--cor:${c.cor || "var(--sangue)"}" aria-hidden="true"><b>${esc(c.nome[0])}</b></span>`;
  const figura = (c, grande) => { const i = imagens[c.id];
    return i ? `<img src="${esc(grande ? i.img : i.mini)}" alt="Ilustração: ${esc(c.nome)}" loading="${grande ? "eager" : "lazy"}" decoding="async">` : simples(c); };

  /* ---------- evolução ---------- */
  function telaEvolucao() {
    if (!temFicha) return `<div class="vazio">Escolha ou crie um personagem para ver a evolução dele.</div>`;
    const sel = escolhido === null ? eu.item : escolhido, meu = E.itens.find(c => c.id === eu.item);
    const chip = (id, nome, extra) => `<button type="button" class="liso evo-chip${id === sel ? " atual" : ""}" data-sel="${id}" aria-pressed="${id === sel}">${esc(nome)}${extra ? `<small>${extra}</small>` : ""}</button>`;
    const outros = E.itens.filter(c => c !== meu);
    const grupos = E.ramos(sel, eu);
    const nos = grupos.flatMap(g => g.ramos.flatMap(r => r.nos)), usados = Object.keys(E.legenda).filter(k => nos.some(n => n.estado === k));
    const pode = nos.filter(n => n.estado === "pode").length;
    return `<div class="evo-chips" role="group" aria-label="Ver outro ${esc(E.singular)}">${meu ? chip(meu.id, meu.nome, "seu " + esc(E.singular)) : ""}${chip("", E.todas)}${outros.map(c => chip(c.id, c.nome)).join("")}</div>
      <div class="evo-legenda">${usados.map(k => `<span class="e-${k}"><i>${ICONE[k]}</i>${esc(E.legenda[k])}</span>`).join("")}
        <span class="evo-aviso">${pode ? (pode === 1 ? "1 poder ao seu alcance agora" : pode + " poderes ao seu alcance agora") : "Nada ao alcance com a experiência de agora"}</span></div>
      ${grupos.map(g => `<section><h3>${esc(g.titulo)}</h3><div class="evo-ramos">${g.ramos.map(ramoHtml).join("")}</div></section>`).join("")}
      <p class="evo-nota">${esc(E.comoGastar)}</p>`;
  }
  function ramoHtml(r) {
    return `<div class="evo-ramo"><div class="evo-cab"><b>${esc(r.nome)}</b>${r.nota ? `<small>${esc(r.nota)}</small>` : ""}<p>${esc(r.texto)}${r.pagina ? ` <span>p. ${r.pagina}</span>` : ""}</p>${r.extra ? `<p>${esc(r.extra)}</p>` : ""}</div>
      <ol>${r.nos.map(n => `<li class="evo-no e-${n.estado}" tabindex="0" data-dica="${attr(`${n.nome} (${r.nome} ${n.nivel})\n${n.texto[0].toUpperCase() + n.texto.slice(1)}\n\n${n.requisito}`)}">
        <i aria-hidden="true">${n.estado === "falta" ? n.nivel : ICONE[n.estado]}</i><span class="n">${esc(n.nome)}</span><small><span class="so-leitor">${esc(E.legenda[n.estado])}. </span>${n.custo ? esc(n.custo) : "nível " + n.nivel}</small>
        <span class="so-leitor">${esc(n.texto)} ${esc(n.requisito)}</span></li>`).join("")}</ol></div>`;
  }

  /* ---------- catálogo ---------- */
  function telaCatalogo() {
    const c = E.itens.find(x => x.id === aberto);
    if (c) return telaItem(c);
    const grupos = [...new Set(E.itens.map(x => x.grupo))];
    return `${dono ? barraEstudio() : ""}${grupos.map(g => `<section><h3>${esc(g)}</h3><div class="evo-grade">${E.itens.filter(x => x.grupo === g).map(x => `
      <button type="button" class="liso evo-cartao" data-abrir="${x.id}"><span class="fig">${figura(x)}${selo(x)}</span>
        <span class="txt"><b>${esc(x.nome)}</b>${x.id === eu.item ? `<em>seu ${esc(E.singular)}</em>` : x.apelido ? `<em>${esc(x.apelido)}</em>` : ""}<small>${esc(x.texto)}</small></span></button>`).join("")}</div></section>`).join("")}`;
  }
  function selo(x) {                          /* só o dono vê: o andamento e os rascunhos por escolher */
    if (!dono || !est) return "";
    if (est.fazendo && est.fazendo.id === x.id) return `<span class="selo">desenhando…</span>`;
    if (est.fila.includes(x.id)) return `<span class="selo">na fila</span>`;
    const i = est.itens[x.id];
    return i && i.versoes.length && !i.definitiva ? `<span class="selo">${i.versoes.length === 1 ? "1 para escolher" : i.versoes.length + " para escolher"}</span>` : "";
  }
  function telaItem(c) {
    const n = E.itens.indexOf(c), ant = E.itens[(n + E.itens.length - 1) % E.itens.length], prox = E.itens[(n + 1) % E.itens.length];
    return `<div class="evo-nav"><button type="button" class="sec" data-voltar>‹ ${esc(E.plural)}</button><span></span>
        <button type="button" class="sec" data-abrir="${ant.id}" aria-label="Anterior: ${esc(ant.nome)}">‹ ${esc(ant.nome)}</button>
        <button type="button" class="sec" data-abrir="${prox.id}" aria-label="Próximo: ${esc(prox.nome)}">${esc(prox.nome)} ›</button></div>
      <article class="evo-item"><div class="fig">${figura(c, true)}</div><div class="txt">
        <h2>${esc(c.nome)}</h2><div class="sub">${[c.apelido && `“${esc(c.apelido)}”`, esc(c.grupo)].filter(Boolean).join(" · ")}</div>
        <p class="lead">${esc(c.texto)}</p>
        <dl>${E.detalhes(c).map(([r, v]) => `<dt>${esc(r)}</dt><dd>${Array.isArray(v) ? v.map(x => `<span class="etq" tabindex="0" data-dica="${attr(x.dica)}">${esc(x.nome)}</span>`).join(" ") : esc(v)}</dd>`).join("")}</dl>
        <div class="evo-acoes"><button type="button" data-evolucao="${c.id}">Ver a evolução</button>${dono ? `<button type="button" class="sec" data-estudio aria-expanded="${estudio}">🎨 Estúdio</button>` : ""}
        ${c.p ? `<small>Livro: p. ${c.p}</small>` : ""}</div></div></article>${dono && estudio ? telaEstudio(c) : ""}`;
  }

  /* ---------- estúdio (só o dono) ---------- */
  const PRECO = { low: 0.013, medium: 0.05, high: 0.2 };        // estimativa por imagem em pé; o valor certo sai no painel da OpenAI
  const dolar = v => "US$ " + v.toFixed(2).replace(".", ",");
  const custo = n => motor === "local" ? "de graça, na placa deste PC" : `cerca de ${dolar(n * PRECO[qualidade])}`;
  function opcoes() {
    const m = est.motores;
    return `<label>Quem desenha <select data-motor><option value="local"${motor === "local" ? " selected" : ""}${m.local ? "" : " disabled"}>IA deste PC (grátis)${m.local ? "" : ": não instalada"}</option>
        <option value="openai"${motor === "openai" ? " selected" : ""}${m.openai ? "" : " disabled"}>OpenAI (gasta crédito)${m.openai ? "" : ": falta a chave"}</option></select></label>
      ${motor === "openai" ? `<label>Qualidade <select data-qualidade>${[["low", "baixa"], ["medium", "média"], ["high", "alta"]].map(([v, t]) => `<option value="${v}"${v === qualidade ? " selected" : ""}>${t} (~${dolar(PRECO[v])})</option>`).join("")}</select></label>` : ""}`;
  }
  function barraEstudio() {
    if (!est) return "";
    const faltam = E.itens.filter(c => !((est.itens[c.id] || {}).versoes || []).length && !est.fila.includes(c.id) && !(est.fazendo && est.fazendo.id === c.id));
    const andando = est.fila.length + (est.fazendo ? 1 : 0);
    return `<div class="evo-estudio barra"><b>🎨 Estúdio</b><small>Só você vê isto. Os outros veem só a imagem definitiva de cada ${esc(E.singular)}.</small>
      ${andando ? `<span role="status">${andando === 1 ? "1 imagem em andamento" : andando + " imagens em andamento"}${est.fazendo && est.fazendo.na_frente ? ` · na fila da placa, ${est.fazendo.na_frente} na frente` : ""}</span>${est.fila.length ? `<button type="button" class="sec" data-cancelar>Cancelar as ${est.fila.length} da fila</button>` : ""}` : ""}
      ${faltam.length ? `${opcoes()}<button type="button" data-faltam>Gerar as ${faltam.length} que faltam</button><small>${faltam.length} ${faltam.length === 1 ? "imagem" : "imagens"}, ${custo(faltam.length)}</small>` : ""}
      <span class="erro-msg" role="alert"></span></div>`;
  }
  function telaEstudio(c) {
    if (!est) return "";
    const i = est.itens[c.id] || { versoes: [], prompt: "", definitiva: "" };
    const fazendo = est.fazendo && est.fazendo.id === c.id, fila = est.fila.includes(c.id);
    return `<section class="evo-estudio"><h3>🎨 Estúdio de ${esc(c.nome)}</h3>
      <label class="campo">O que a imagem mostra <small>(em inglês costuma sair melhor)</small><textarea data-prompt rows="5" spellcheck="false">${esc(rascunhos[c.id] ?? (i.prompt || E.pedido(c)))}</textarea></label>
      <div class="linha">${opcoes()}<button type="button" data-gerar>${i.versoes.length ? "Gerar outra versão" : "Gerar a imagem"}</button><small>${custo(1)}</small>
        <button type="button" class="sec" data-original>Voltar ao texto original</button></div>
      <span class="erro-msg" role="alert">${est.erros[c.id] ? esc(est.erros[c.id]) : ""}</span>
      ${fazendo || fila ? `<p role="status">${fazendo ? (est.fazendo.na_frente ? `Na fila da placa: ${est.fazendo.na_frente} na frente.` : "Desenhando… pode sair desta tela.") : "Na fila do estúdio."}</p>` : ""}
      ${i.versoes.length ? `<div class="evo-versoes">${[...i.versoes].reverse().map(v => `<figure class="${v.arq === i.definitiva ? "definitiva" : ""}"><button type="button" class="liso ver" data-zoom="${esc(v.img)}" aria-label="Ver maior"><img src="${esc(v.mini)}" alt="Versão de ${esc(v.hora)}" loading="lazy"></button>
          <figcaption>${v.arq === i.definitiva ? `<b>✓ definitiva</b><button type="button" class="sec" data-definir="">Tirar</button>` : `<button type="button" data-definir="${v.arq}">Usar esta</button><button type="button" class="sec" data-apagar="${v.arq}">Apagar</button>`}
          <small>${v.motor === "local" ? "IA do PC" : "OpenAI"}</small></figcaption></figure>`).join("")}</div>` : `<p class="evo-nota">Nenhuma versão ainda.</p>`}</section>`;
  }
  async function pedir(dados) {
    const j = await (await api("api/estudio", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(dados) })).json().catch(() => ({ erro: "A mesa não respondeu." }));
    if (j.erro) { const m = corpo.querySelector(".erro-msg"); if (m) m.textContent = j.erro; return false; }
    est = j;
    imagens = (await (await api("api/catalogo")).json()).imagens || imagens;
    desenhar(); return true;
  }
  const pedidoDe = c => rascunhos[c.id] ?? ((est.itens[c.id] || {}).prompt || E.pedido(c));

  /* ---------- tela ---------- */
  let ultima = "";
  function desenhar() {
    const onde = vista + "|" + aberto + "|" + escolhido, topo = onde === ultima ? corpo.scrollTop : 0;
    const digitando = document.activeElement && corpo.contains(document.activeElement) && document.activeElement.matches("textarea");
    if (digitando && onde === ultima) { vigiar(); return; }          // não atrapalha quem está escrevendo o pedido
    ultima = onde; esconder();
    janela.querySelectorAll(".evo-abas button").forEach(b => { b.classList.toggle("atual", b.dataset.v === vista); b.setAttribute("aria-selected", b.dataset.v === vista); });
    janela.querySelector(".evo-quem").innerHTML = temFicha ? `<b>${esc(eu.nome)}</b><small>${esc(eu.recurso)}</small>` : "";
    corpo.innerHTML = vista === "evolucao" ? telaEvolucao() : telaCatalogo();
    corpo.scrollTop = topo; vigiar();
  }
  janela.addEventListener("click", async e => {
    if (e.target === janela || e.target.closest("#fecharEvo")) { fechar(); return; }
    const b = e.target.closest("button"); if (!b) return;
    const d = b.dataset, c = E.itens.find(x => x.id === aberto);
    if (d.v) { vista = d.v; if (d.v === "catalogo") aberto = ""; desenhar(); }
    else if (d.sel !== undefined) { escolhido = d.sel; desenhar(); }
    else if (d.abrir) { aberto = d.abrir; ultima = ""; desenhar(); }
    else if (d.voltar !== undefined) { const id = aberto; aberto = ""; desenhar(); const x = corpo.querySelector(`[data-abrir="${id}"]`); if (x) { x.scrollIntoView({ block: "center" }); x.focus({ preventScroll: true }); } }
    else if (d.evolucao) { vista = "evolucao"; escolhido = d.evolucao; desenhar(); }
    else if (d.estudio !== undefined) { estudio = !estudio; if (!est) await buscarEstudio(); desenhar(); const s = corpo.querySelector(".evo-estudio"); if (s) s.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
    else if (d.gerar !== undefined) { const p = corpo.querySelector("[data-prompt]").value; rascunhos[c.id] = p; b.disabled = true; b.focus(); await pedir({ acao: "gerar", motor, qualidade, pedidos: [{ id: c.id, prompt: p }] }); b.disabled = false; }
    else if (d.original !== undefined) { rascunhos[c.id] = E.pedido(c); corpo.querySelector("[data-prompt]").value = rascunhos[c.id]; }
    else if (d.faltam !== undefined) {
      const lista = E.itens.filter(x => !((est.itens[x.id] || {}).versoes || []).length && !est.fila.includes(x.id) && !(est.fazendo && est.fazendo.id === x.id));
      if (!d.conf) { d.conf = "1"; b.textContent = `Confirmar: ${lista.length} ${lista.length === 1 ? "imagem" : "imagens"}, ${custo(lista.length)}`; return; }
      await pedir({ acao: "gerar", motor, qualidade, pedidos: lista.map(x => ({ id: x.id, prompt: pedidoDe(x) })) });
    }
    else if (d.cancelar !== undefined) await pedir({ acao: "cancelar" });
    else if (d.definir !== undefined) await pedir({ acao: "definir", id: c.id, arq: d.definir });
    else if (d.apagar) { if (!d.conf) { d.conf = "1"; b.textContent = "Apagar mesmo?"; return; } await pedir({ acao: "apagar", id: c.id, arq: d.apagar }); }
    else if (d.zoom) { const z = el(`<button type="button" class="liso" id="zoomImg" aria-label="Fechar a imagem"><img src="${esc(d.zoom)}" alt=""></button>`); z.onclick = () => { z.remove(); b.focus(); }; document.body.appendChild(z); z.focus(); }
  });
  janela.addEventListener("change", e => {
    if (e.target.matches("[data-motor]")) { motor = e.target.value; e.target.blur(); desenhar(); }
    if (e.target.matches("[data-qualidade]")) { qualidade = e.target.value; e.target.blur(); desenhar(); }
  });
  janela.addEventListener("input", e => { if (e.target.matches("[data-prompt]")) rascunhos[aberto] = e.target.value; });
  document.addEventListener("keydown", e => {
    if (janela.hidden) return;
    const z = document.getElementById("zoomImg");
    if (e.key === "Escape") { e.stopPropagation(); if (z) z.remove(); else fechar(); return; }
    if (e.key !== "Tab" || z) return;                                /* o Tab fica dentro da janela */
    const f = [...janela.querySelectorAll("button, select, textarea, [tabindex='0']")].filter(x => !x.disabled && x.offsetParent);
    if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  }, true);
  /* pelo teclado, a explicação aparece ao lado do que está em foco */
  janela.addEventListener("focusin", e => {
    const a = e.target.closest("[data-dica]");
    if (!a || !a.matches(":focus-visible") || typeof dica === "undefined") return;
    dica.classList.remove("folha"); dica.textContent = a.dataset.dica; dica.style.opacity = 1;
    const r = a.getBoundingClientRect(), t = dica.getBoundingClientRect();
    dica.style.left = Math.max(8, Math.min(r.left, innerWidth - t.width - 8)) + "px";
    dica.style.top = (r.bottom + t.height + 12 > innerHeight ? Math.max(8, r.top - t.height - 8) : r.bottom + 8) + "px";
  });

  return {
    abrir,
    /* a ficha mudou (o Narrador escreveu nela, ou outro personagem foi escolhido) */
    ficha(f) {
      const novo = E.ler(f); temFicha = !!f;
      if (novo.nome !== eu.nome) escolhido = null;
      const mudou = JSON.stringify(novo) !== JSON.stringify(eu); eu = novo;
      const ficha = document.getElementById("fichaCorpo");
      if (f && ficha && !ficha.querySelector(".evo-atalho")) {       /* no celular, a barra de baixo não tem lugar para mais uma aba */
        const b = el(`<button type="button" class="sec evo-atalho">🌳 Evolução e ${esc(E.plural.toLowerCase())}</button>`);
        b.onclick = () => abrir("evolucao"); ficha.prepend(b);
      }
      if (mudou && !janela.hidden && vista === "evolucao") desenhar();
    },
  };
})();

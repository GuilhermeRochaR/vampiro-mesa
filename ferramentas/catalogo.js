/* Evolução (a árvore de poderes do personagem) e catálogo ilustrado (clãs, raças, classes, profissões), com o estúdio de
   imagens do dono da mesa. Vale para todas as mesas: o que é do jogo vem de window.EVOLUCAO (evolucao.js). */
window.CATALOGO = (() => {
  const E = window.EVOLUCAO;
  if (!E) return null;
  const el = (h) => { const t = document.createElement("template"); t.innerHTML = h.trim(); return t.content.firstElementChild; };
  const ICONE = { tem: "✓", pode: "◆", falta: '<svg viewBox="0 0 24 24"><path d="M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 017 0v3"/></svg>', outro: "◇", escolhido: "★" };
  const LEGENDA = { ...E.legenda, escolhido: "sua escolha" };
  const [UM, VARIOS] = E.unidade || ["poder", "poderes"];
  let eu = E.ler(null), temFicha = false, imagens = {}, dono = false, est = null, relogio = 0, focoAntes = null;
  let vista = "evolucao", escolhido = null, aberto = "", estudio = false, motor = "", qualidade = "medium";
  let ultimaTela = "";
  const buscas = {};                          /* o que se digitou na busca de cada lista comprida */
  let fila = [], resp = {}, foco = "", info = {}, confirmando = false, mandando = false, aviso = "", ganhos = null;   /* upar pela árvore */
  const rascunhos = {};                      // item -> texto do pedido ainda não enviado

  /* ---------- botões que abrem ---------- */
  const janela = el(`<div class="janela" id="janelaEvo" role="dialog" aria-modal="true" aria-label="Evolução e ${esc(E.plural)}" hidden><div class="caixa">
    <header class="evo-topo"><div class="evo-abas" role="tablist">
        <button type="button" class="liso" role="tab" data-v="evolucao">Evolução</button><button type="button" class="liso" role="tab" data-v="catalogo">${esc(E.plural)}</button></div>
      <div class="evo-quem"></div><button type="button" class="sec" id="fecharEvo" aria-label="Fechar">✕</button></header>
    <div class="evo-corpo" tabindex="-1"></div><aside class="evo-painel" aria-live="polite" hidden></aside><div class="evo-barra" hidden></div><div class="evo-certeza" hidden></div></div></div>`);
  document.body.appendChild(janela);
  const corpo = janela.querySelector(".evo-corpo"), painel = janela.querySelector(".evo-painel"), barra = janela.querySelector(".evo-barra"), certeza = janela.querySelector(".evo-certeza");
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
    janela.hidden = false; foco = ""; desenhar(); corpo.focus({ preventScroll: true }); buscar(); buscarMomento();
  }
  function fechar() {
    janela.hidden = true; clearTimeout(relogio); esconder(); confirmando = false; certeza.hidden = true;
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

  /* ---------- evolução: a árvore ---------- */
  let arquivo = "";
  const estreita = () => matchMedia("(max-width: 900px)").matches, passaMouse = () => matchMedia("(hover: hover)").matches;
  const meus = () => eu.meus || (eu.item ? [{ id: eu.item, rotulo: "seu " + E.singular }] : []);
  const rotuloMeu = id => (meus().find(m => m.id === id) || {}).rotulo || "";
  const vistas = () => E.visoes || [];
  const agora = () => fila.reduce((e, f) => E.simular ? E.simular(e, f.up, resp) : e, eu);           /* a ficha como ficaria com as escolhas */

  /* desenhos dos poderes: traço simples, escolhidos pelo que o texto diz (ou n.icone) */
  const TRACO = {
    espada: "M14.5 4.5 20 4l-.5 5.5L10 19l-5-5zM5 14l-1.5 1.5M8 21l-5-5M4 20l2.5-2.5", escudo: "M12 3l7 2.500v6c0 4.5-3 8-7 9.5-4-1.5-7-5-7-9.500v-6z",
    olho: "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM12 9a3 3 0 100 6 3 3 0 000-6z", chama: "M12 3c1 4 5.5 5.5 5.5 11a5.5 5.5 0 01-11 0c0-2.5 1.5-3.5 2-5.5 1.5 1 2 2 2 3.500C12 10 12.5 6.5 12 3z",
    gota: "M12 3s6.5 7 6.5 11.500a6.5 6.5 0 01-13 0C5.5 10 12 3 12 3z", folha: "M5 19C4 10 9 4 20 4c0 11-6 16-15 15zM5 19l8-8", garra: "M6 4c-1 6 0 11 3 16M12 3c-1 6 0 11 2 17M18 4c0 6 0 10 1 15",
    mente: "M12 4a6.5 6.5 0 00-4 11.500V20h7v-3h2l1-4 1.5-1-1.5-3A6.5 6.5 0 0012 4zM10 9.500h4M12 7.500v4", musica: "M9 18V6l10-2v12M9 18a2.5 2.5 0 11-5 0 2.5 2.5 0 015 0zM19 16a2.5 2.5 0 11-5 0 2.5 2.5 0 015 0z",
    raio: "M13 2.5 5 14h6l-1 7.500L19 10h-6z", gelo: "M12 2.500v19M4 7.500l16 9M20 7.500l-16 9M9.5 4 12 6.5 14.5 4M9.5 20l2.5-2.5 2.5 2.5", cura: "M12 20S4 15 4 9.500A4.200 4.200 0 0112 8a4.200 4.200 0 018 1.500C20 15 12 20 12 20zM12 10v5M9.5 12.500h5",
    lua: "M19 14.500A8 8 0 1110 5a6.5 6.5 0 009 9.500z", livro: "M12 6.500C10 5 7 4.5 4 5v13c3-.5 6 0 8 1.5 2-1.5 5-2 8-1.500V5c-3-.5-6 0-8 1.500zM12 6.500v13", pata: "M12 12c-3 0-5 3-5 5 0 3 3.5 2 5 2s5 1 5-2c0-2-2-5-5-5zM5 10.500v1M9 6.500v1.500M15 6.500v1.500M19 10.500v1",
    sombra: "M12 3a7 7 0 00-7 7v11l3-2 2 2 2-2 2 2 2-2 3 2V10a7 7 0 00-7-7zM9.5 10v1M14.5 10v1", estrela: "M12 3l2.600 6 6.400.6-4.800 4.300 1.400 6.300L12 17l-5.600 3.200 1.400-6.300L3 9.600 9.400 9z", mao: "M7 12V6.500a1.5 1.5 0 013 0V11V4.500a1.5 1.5 0 013 0V11V6a1.5 1.5 0 013 0v7c0 5-2 8-5.5 8S6 18 4 14c1-1.5 2-1.5 3 0z",
    flecha: "M4 20 19 5M19 5h-6M19 5v6M4 20l1-4M4 20l4-1", voz: "M4 10v4h4l5 4V6L8 10zM16 9.500c1 1.5 1 3.5 0 5M18.5 7c2.200 3 2.200 7 0 10", moeda: "M12 4a8 8 0 100 16 8 8 0 000-16zM14.5 9.500c-1-1.300-5-1.300-5 .7 0 2 5 1.300 5 3.5 0 2-4 2-5.200.5M12 7v10",
    veloz: "M13 5l6 7-6 7M5 5l6 7-6 7", cranio: "M12 3.500a7.5 7.5 0 00-5 13V20h10v-3.500a7.5 7.5 0 00-5-13zM9 11v1.500M15 11v1.500M11 16.500h2", runa: "M12 3l8 9-8 9-8-9zM12 8v8M9 11l3-3 3 3", corpo: "M12 3.500a2.5 2.5 0 100 5 2.5 2.5 0 000-5zM5 11l7-1.5 7 1.500M12 9.500V15l-3.5 6M12 15l3.5 6",
    pessoas: "M9 5a3 3 0 100 6 3 3 0 000-6zM3 20c0-4 2.5-6 6-6s6 2 6 6M16 5.500a3 3 0 010 5.500M17.5 14.500c2.200.8 3.5 2.5 3.5 5.5", chave: "M8 8a4 4 0 104 4 4 4 0 00-4-4zM12 12h9M18 12v3M21 12v2", ferramenta: "M14 6a4 4 0 005 5l-9 9-4-4zM14 6l3-3M6 16l2 2" };
  const PALAVRAS = [["cura", /cura|recupera|regenera|\bpv a mais|primeiros socorros|medicina|vida/i], ["gelo", /gelo|frio|congel|nevasca/i], ["raio", /raio|el[ée]tri|rel[âa]mpago|choque|tempestade/i], ["chama", /\bfogo|\bchamas?\b|brasa|inc[êe]ndi|queima|f[úu]ria|raiva/i], ["gota", /sangue|sangr|[áa]gua|veneno/i],
    ["musica", /m[úu]sica|melodia|canç|canta|dança|inspira/i], ["voz", /\bgrit[oa]|chamado|rugido|uivo|palavra|fala|convenc|insult|persua|l[íi]ngua/i], ["sombra", /sombra|escurid|esconde|invis|furtiv|dispist|sil[êe]ncio|camufl|disfar/i], ["cranio", /morto|morte|esp[íi]rito|fantasma|alma|medo|terror/i], ["garra", /garra|presa|mordida|dentes|bestial/i],
    ["pata", /animal|animais|lobo|besta|montaria|cavalo|raposa/i], ["folha", /planta|natureza|floresta|\berva|frutos?|\bterra/i], ["escudo", /defesa|armadura|escudo|resist|proteg|prote[çc]|imune|\bca\b/i], ["flecha", /flecha|tiro|dist[âa]ncia|arremess|disparo|arma de fogo/i], ["veloz", /veloc|r[áa]pid|\bcorre|\bsalt|desloc|\bvoa|teleport|\basas/i], ["espada", /ataque|golpe|dano|\barmas?\b|\blut|combate/i],
    ["olho", /\bvê|\bver\b|enxerg|perce[bp]|olho|vis[ãa]o|rastre|\bsent[ei]/i], ["mente", /mente|vontade|intelig|pensa|emo[çc]/i], ["runa", /magia|runa|selo|feiti|ritual|encant/i], ["livro", /conhec|estud|livro|hist[óo]ria|ci[êe]ncia/i], ["moeda", /dinheiro|moeda|com[ée]rcio|cr[ée]dito/i], ["pessoas", /aliad|grupo|pessoa/i], ["chave", /fechadura|abr[ei]/i], ["ferramenta", /consert|m[áa]quina|ferrament/i], ["corpo", /for[çc]a|pot[êe]ncia|fortitude|vigor|corpo|peso|agilidade/i]];
  function icone(n, r) {
    const k = n.icone || r.icone || (PALAVRAS.find(([, re]) => re.test(n.nome)) || PALAVRAS.find(([, re]) => re.test(n.texto)) || ["estrela"])[0];
    return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${TRACO[k] || TRACO.estrela}"/></svg>`;
  }

    const idNo = (n, r) => n.id || r.nome + "|" + n.nome + "|" + n.nivel;
  const estadoDe = (n, r) => fila.some(f => f.id === idNo(n, r)) ? "escolhido" : n.estado;
  const legendaNo = n => n.rotulo || (n.nivel ? "nível " + n.nivel : "");
  const dicaNo = (n, r) => `${n.nome}${n.nivel || n.rotulo ? ` (${r.nome}, ${legendaNo(n)})` : ""}\n${n.texto[0].toUpperCase() + n.texto.slice(1)}\n\n${n.requisito}`;

  function no(n, r, onde) {
    const e = estadoDe(n, r), id = idNo(n, r);
    return `<button type="button" class="liso evo-no e-${e} ${n.forma || ""}${id === foco ? " foco" : ""}" data-no="${attr(id)}" ${onde || ""}${passaMouse() ? ` data-dica="${attr(dicaNo(n, r))}"` : ""}>
      <span class="gema">${icone(n, r)}</span><b class="sel" aria-hidden="true">${ICONE[e]}</b><span class="n">${esc(n.nome)}</span><small>${esc(n.custo && e !== "tem" ? n.custo : legendaNo(n))}</small>
      <span class="so-leitor">. ${esc(LEGENDA[e])}</span></button>`;
  }
  /* cada ramo é uma árvore: quem vem antes fica em cima, com uma linha até quem depende dele */
  const LARG = 116, ALT = 128, MEIO = 33;
  function arvoreHtml(r) {
    const nos = r.nos, por = {}; nos.forEach((n, i) => { por[idNo(n, r)] = { n, i, filhos: [], prof: 0, x: null }; });
    const lista = Object.values(por);
    lista.forEach((q, i) => { q.pais = (q.n.de || (i && !r.solto ? [idNo(nos[i - 1], r)] : [])).map(p => por[p]).filter(p => p && p !== q); if (q.pais[0]) q.pais[0].filhos.push(q); });
    const funda = (q, v = 0) => v > 12 ? 0 : q.pais.length ? 1 + Math.max(...q.pais.map(p => funda(p, v + 1))) : 0;
    lista.forEach(q => { q.prof = funda(q); });
    /* cada galho encosta no vizinho só até onde não bate nele, andar por andar: a árvore fica estreita e equilibrada */
    let livre = 0;
    const juntar = (galhos, folga) => {
      const todos = [], esq = {}, dir = {};
      for (const g of galhos) {
        const anda = todos.length ? Math.max(...(folga ? [Math.max(...Object.values(dir)) + 1 - Math.min(...Object.values(g.esq))] : Object.keys(g.esq).filter(p => p in dir).map(p => dir[p] + 1 - g.esq[p]))) : 0;
        g.todos.forEach(q => { q.x += anda; todos.push(q); });
        for (const p in g.esq) { esq[p] = Math.min(esq[p] ?? Infinity, g.esq[p] + anda); dir[p] = Math.max(dir[p] ?? -Infinity, g.dir[p] + anda); }
      }
      return { todos, esq, dir };
    };
    const pousar = q => {
      const g = juntar(q.filhos.map(f => { const y = pousar(f); for (let p = q.prof + 1; p < f.prof; p++) y.esq[p] = y.dir[p] = f.x; return y; }));
      q.x = q.filhos.length ? (q.filhos[0].x + q.filhos[q.filhos.length - 1].x) / 2 : 0; g.todos.push(q); g.esq[q.prof] = g.dir[q.prof] = q.x; return g;
    };
    const chao = juntar(lista.filter(q => !q.pais.length).map(pousar), true), menor = Math.min(...Object.values(chao.esq));
    lista.forEach(q => { if (q.x !== null) { q.x -= menor; livre = Math.max(livre, q.x + 1); } }); lista.forEach(q => { if (q.x === null) q.x = livre++; });
    const larg = Math.max(1, livre) * LARG, alt = (Math.max(...lista.map(q => q.prof)) + 1) * ALT;
    const linhas = lista.flatMap(q => q.pais.map(p => {
      const x1 = (p.x + .5) * LARG, y1 = p.prof * ALT + MEIO * 2 + 4, x2 = (q.x + .5) * LARG, y2 = q.prof * ALT + 2, m = y2 - 12, tem = e => e === "tem" || e === "escolhido";
      const a = estadoDe(p.n, r), b = estadoDe(q.n, r), luz = tem(a) && tem(b) ? "acesa" : tem(a) && b === "pode" ? "perto" : "";
      return `<path class="${luz}" d="M${x1} ${y1 - 6}V${m - 4}${x1 === x2 ? "" : `L${x2} ${m - 4}`}V${y2}"/>`; }));
    return `<div class="evo-tela" style="width:${larg}px;height:${alt}px"><svg width="${larg}" height="${alt}" aria-hidden="true">${linhas.join("")}</svg>${lista.map(q => no(q.n, r, `style="left:${q.x * LARG}px;top:${q.prof * ALT}px"`)).join("")}</div>`;
  }
  function ramoHtml(r) {
    if (r.pontos) return `<div class="evo-linha"><span class="n" ${r.texto ? `tabindex="0" data-dica="${attr(r.nome + "\n" + r.texto)}"` : ""}>${esc(r.nome)}</span><span class="pips">${r.nos.map(n => { const e = estadoDe(n, r), id = idNo(n, r);
      return `<button type="button" class="liso pip e-${e}${id === foco ? " foco" : ""}" data-no="${attr(id)}" aria-label="${attr(`${r.nome} ${n.nivel}: ${LEGENDA[e]}`)}"${passaMouse() ? ` data-dica="${attr(dicaNo(n, r))}"` : ""}><i></i></button>`; }).join("")}</span></div>`;
    const nota = r.nota ? `<small>${esc(r.nota)}</small>` : "", larga = r.solto ? " largo" : "";
    return `<div class="evo-ramo${larga}"><div class="evo-cab"${passaMouse() ? "" : ` tabindex="0"`} data-dica="${attr(`${r.nome}${r.pagina ? ` (p. ${r.pagina})` : ""}\n${r.texto}${r.extra ? "\n\n" + r.extra : ""}`)}"><b>${esc(r.nome)}</b>${nota}<p>${esc(r.texto)}</p></div>
      ${r.solto ? `<div class="evo-soltos">${r.nos.map(n => no(n, r)).join("")}</div>` : `<div class="evo-rola">${arvoreHtml(r)}</div>`}</div>`;
  }

  let ultimosNos = new Map();                /* id -> [nó, ramo] do que está na tela */
  const gruposDe = (id, e) => { const v = vistas().find(x => x.id === id); return v ? v.ramos(e) : E.ramos(id, e); };
  function telaEvolucao() {
    if (!temFicha) return `<div class="vazio">Escolha ou crie um personagem para ver a evolução dele.</div>`;
    const sel = escolhido === null ? (eu.item || "") : escolhido, sou = meus();
    const chip = (id, nome, extra) => `<button type="button" class="liso evo-chip${id === sel ? " atual" : ""}" data-sel="${id}" aria-pressed="${id === sel}">${esc(nome)}${extra ? `<small>${esc(extra)}</small>` : ""}</button>`;
    const outros = E.itens.filter(c => !rotuloMeu(c.id)), muitos = outros.length > 7;
    const grupos = gruposDe(sel, agora());
    ultimosNos = new Map(grupos.flatMap(g => g.ramos.flatMap(r => r.nos.map(n => [idNo(n, r), [n, r]]))));
    const usados = Object.keys(LEGENDA).filter(k => [...ultimosNos.values()].some(x => estadoDe(...x) === k));
    const lista = muitos ? `<select class="evo-ver${outros.some(c => c.id === sel) ? " atual" : ""}" data-ver aria-label="${attr(E.verOutro || "Ver outro " + E.singular)}"><option value="${attr(sel)}">${esc(E.verOutro || "Ver outro " + E.singular)}</option>${[...new Set(outros.map(c => c.grupo))].map(g => `<optgroup label="${attr(g)}">${outros.filter(c => c.grupo === g).map(c => `<option value="${c.id}"${c.id === sel ? " selected" : ""}>${esc(c.nome)}</option>`).join("")}</optgroup>`).join("")}</select>` : outros.map(c => chip(c.id, c.nome)).join("");
    return `<div class="evo-chips" role="group" aria-label="${attr(E.verOutro || "Ver outro " + E.singular)}">${sou.map(m => { const c = E.itens.find(x => x.id === m.id); return c ? chip(c.id, c.nome, m.rotulo) : ""; }).join("")}${vistas().map(v => chip(v.id, v.nome, v.extra)).join("")}${E.todas ? chip("", E.todas) : ""}${lista}</div>
      <div class="evo-legenda">${usados.map(k => `<span class="e-${k}"><i></i>${esc(LEGENDA[k])}</span>`).join("")}</div>
      ${extrasHtml()}
      ${grupos.map(g => `<section><h3>${esc(g.titulo)}</h3><div class="${g.ramos.every(r => r.pontos) ? "evo-linhas" : "evo-ramos"}">${g.ramos.map(ramoHtml).join("")}</div></section>`).join("")}
      ${E.comoGastar ? `<p class="evo-nota">${esc(E.comoGastar)}</p>` : ""}`;
  }

  /* ---------- upar ---------- */
  const extras = () => temFicha && E.extras ? E.extras(eu, fila.map(f => f.up), resp) : [];
  function extrasHtml() {                     /* o que se escolhe junto (ex.: ao subir de nível: PV ou Mana, atributos) */
    const g = extras(); if (!g.length) return "";
    return `<section class="evo-extras"><h3>${esc(g.titulo || "Para completar")}</h3>${g.map(x => `<fieldset data-pede="${attr(x.id)}"><legend>${esc(x.titulo)}${x.quantos > 1 ? ` <small>(escolha ${x.quantos})</small>` : ""}</legend>${x.texto ? `<p>${esc(x.texto)}</p>` : ""}
      ${x.opcoes.length > 14 ? `<input type="search" data-busca="${attr(x.id)}" value="${attr(buscas[x.id] || "")}" placeholder="Procurar entre ${x.opcoes.length}" aria-label="${attr("Procurar em " + x.titulo)}">` : ""}<div class="ops${x.opcoes.length > 14 ? " longa" : ""}" data-lista="${attr(x.id)}">${x.opcoes.map((o, i) => { const on = (resp[x.id] || []).includes(o.id); return `${o.grupo && o.grupo !== (x.opcoes[i - 1] || {}).grupo ? `<h4>${esc(o.grupo)}</h4>` : ""}<button type="button" class="liso op${on ? " on" : ""}" data-extra="${attr(x.id)}" data-op="${attr(o.id)}" aria-pressed="${on}"><b>${esc(o.nome)}</b>${o.texto ? `<small>${esc(o.texto)}</small>` : ""}</button>`; }).join("")}</div></fieldset>`).join("")}</section>`;
  }
  function podar() {                          /* mudou uma escolha: o que só valia com a anterior sai também */
    for (let volta = 0; volta < 12; volta++) {
      const antes = JSON.stringify(resp), g = extras(), novo = {};
      for (const x of g) { const v = (resp[x.id] || []).filter(id => x.opcoes.some(o => o.id === id)).slice(0, x.quantos || 1); if (v.length) novo[x.id] = v; }
      resp = novo; if (JSON.stringify(resp) === antes) return;
    }
  }
  const suave = () => matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
  const irPara = x => { if (x) x.scrollIntoView({ block: "start", behavior: suave() }); };
  /* árvore mais larga que a tela: começa no meio do que interessa (o próximo passo, o último que já tem ou a raiz) */
  function centrar(antes) {
    corpo.querySelectorAll(".evo-rola").forEach((x, i) => {
      if (antes) { x.scrollLeft = antes[i] || 0; return; }
      if (x.scrollWidth <= x.clientWidth) return;
      const nos = [...x.querySelectorAll(".evo-no")], tem = nos.filter(n => n.matches(".e-tem")), b = nos.find(n => n.matches(".e-escolhido, .e-pode")) || tem.filter(n => n.matches(".maior")).pop() || tem.pop() || nos[0];
      if (b) x.scrollLeft = b.offsetLeft + b.offsetWidth / 2 - x.clientWidth / 2;
    });
  }
  function filtrar(campo) {                   /* a busca das listas compridas (magias, talentos) */
    const lista = corpo.querySelector(`[data-lista="${campo.dataset.busca}"]`), q = semAcento(campo.value).split(/\s+/).filter(Boolean); if (!lista) return;
    buscas[campo.dataset.busca] = campo.value; let titulo = null, algum = false;
    for (const x of lista.children) {
      if (x.matches("h4")) { titulo = x; x.hidden = true; continue; }
      const t = semAcento(x.textContent), some = !q.every(p => t.includes(p)) && !x.classList.contains("on");
      x.hidden = some; if (!some) { algum = true; if (titulo) titulo.hidden = false; }
    }
    lista.classList.toggle("nada", !algum);
  }
  const semAcento = s => String(s).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const falta = () => { const g = extras().find(x => !x.opcional && (resp[x.id] || []).length !== (x.quantos || 1)); return g ? "Falta escolher: " + g.titulo : E.falta ? E.falta(eu, fila.map(f => f.up)) : ""; };
  const minhaFicha = () => info.arquivo && info.arquivo === arquivo;
  function porQueNao() {                      /* "" = dá para upar agora */
    if (!info.arquivo) return "Vendo se o momento permite upar…";
    if (!minhaFicha()) return "Esta ficha é de outro jogador: aqui é só para consultar.";
    return info.pode ? "" : info.motivo;
  }
  async function buscarMomento() {
    if (!temFicha) return;
    try { const j = await (await api("api/evolucao?ficha=" + encodeURIComponent(arquivo))).json(); if (JSON.stringify(j) !== JSON.stringify(info)) {
      const outra = JSON.stringify([j.mestres, j.feitos]) !== JSON.stringify([info.mestres, info.feitos]); info = j;
      if (outra) eu = Object.assign({}, eu, { mestres: j.mestres || [], feitos: j.feitos || {} });
      if (!janela.hidden) { if (outra) desenhar(); else { desenharPainel(); desenharBarra(); } } } } catch (e) {}
  }
  setInterval(() => { if (!janela.hidden && vista === "evolucao" && !document.hidden) buscarMomento(); }, 5000);

  function desenharPainel() {
    const par = vista === "evolucao" && foco && ultimosNos.get(foco);
    painel.hidden = !par; janela.classList.toggle("com-painel", !!par);
    if (!par) return;
    const [n, r] = par, e = estadoDe(n, r), nao = porQueNao();
    const botao = e === "escolhido" ? `<button type="button" class="sec" data-tirar>Tirar da escolha</button>` : e === "pode" && n.up ? (nao ? `<p class="trava">🔒 ${esc(nao)}</p>` : `<button type="button" data-escolher>${esc(n.botao || "Escolher")}</button>`) : "";
    painel.innerHTML = `<button type="button" class="liso x" data-sair aria-label="Fechar os detalhes">✕</button><div class="topo e-${e}"><span class="gema">${icone(n, r)}</span><div><b>${esc(n.nome)}</b><small>${esc([r.nome, legendaNo(n)].filter(Boolean).join(" · "))}</small></div></div>
      <span class="estado e-${e}">${esc(LEGENDA[e])}</span><p class="txt">${esc(n.texto[0].toUpperCase() + n.texto.slice(1))}</p>
      ${n.custo && e !== "tem" ? `<p class="custo"><small>Custo</small> ${esc(n.custo)}</p>` : ""}<p class="req">${esc(n.requisito)}</p>${n.pagina || r.pagina ? `<p class="pg">Livro: p. ${n.pagina || r.pagina}</p>` : ""}${botao}`;
  }
  function desenharBarra() {
    barra.hidden = vista !== "evolucao" || !temFicha;
    if (barra.hidden) return;
    const nao = porQueNao(), quantos = new Set([...ultimosNos.values()].filter(x => estadoDe(...x) === "pode" && x[0].up).map(x => x[0].up.k)).size, f = fila.length ? falta() : "";
    const longe = !fila.length && !nao && !quantos ? [...eu.meus.map(m => ({ id: m.id, nome: (E.itens.find(i => i.id === m.id) || {}).nome })), ...vistas()].find(v => v.nome && v.id !== escolhido && gruposDe(v.id, eu).some(g => g.ramos.some(r => r.nos.some(n => n.estado === "pode" && n.up)))) : null;
    barra.innerHTML = fila.length ? `<div><b>${fila.length === 1 ? "1 escolha" : fila.length + " escolhas"}</b><small>${f ? `<button type="button" class="liso ir" data-ir>${esc(f)}</button>` : esc(E.saldo ? E.saldo(eu, agora()) : "")}</small></div><button type="button" class="sec" data-limpar aria-label="Limpar as escolhas">Limpar</button><button type="button" data-confirmar${f || nao ? " disabled" : ""}>Confirmar</button>`
      : `<div>${nao ? `<span>🔒 ${esc(nao)}</span>` : `<span>${quantos ? `${quantos === 1 ? `1 ${UM}` : `${quantos} ${VARIOS}`} ao seu alcance. Toque para ver e escolher.` : longe ? `Nesta página, nada ao alcance. Em ${esc(longe.nome)}, sim.` : esc(E.nadaAgora || "Nada ao alcance com a experiência de agora.")}</span>`}</div>${quantos ? `<button type="button" class="sec" data-achar>Mostrar</button>` : longe ? `<button type="button" class="sec" data-evolucao="${attr(longe.id)}">Ir para lá</button>` : ""}`;
    barra.classList.toggle("cheia", !!fila.length);
  }
  function desenharCerteza() {
    certeza.hidden = !(confirmando || ganhos);
    if (certeza.hidden) { const b = barra.querySelector("[data-confirmar]"); if (b) b.focus(); return; }
    const op = extras().flatMap(x => (resp[x.id] || []).map(id => { const o = x.opcoes.find(y => y.id === id); return o ? `${x.titulo}: ${o.nome}` : ""; })).filter(Boolean);
    certeza.innerHTML = ganhos ? `<div class="evo-cx ganhou" role="alertdialog" aria-label="Upado"><span class="gema"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${TRACO.estrela}"/></svg></span><h3>${esc(E.festa || "Evoluiu!")}</h3><ul>${ganhos.map(g => `<li>${esc(g)}</li>`).join("")}</ul><p>Já está na ficha, e o Narrador vai saber.</p><div class="bts"><button type="button" data-ok>Continuar</button></div></div>`
      : `<div class="evo-cx" role="alertdialog" aria-label="Tem certeza?"><h3>Tem certeza?</h3><ul>${fila.map(f => `<li>${esc(f.nome)}${f.custo ? ` <small>${esc(f.custo)}</small>` : ""}</li>`).join("")}${op.map(o => `<li>${esc(o)}</li>`).join("")}</ul>
        <p>${esc(E.semVolta || "Depois de confirmar, não dá para desfazer.")}</p><p class="erro-msg" role="alert">${esc(aviso)}</p><div class="bts"><button type="button" class="sec" data-nao>Não, voltar</button><button type="button" data-sim${mandando ? " disabled" : ""}>${mandando ? "Aplicando…" : "Sim, upar"}</button></div></div>`;
    const b = certeza.querySelector(ganhos ? "[data-ok]" : "[data-nao]"); if (b) b.focus();
  }
  function marcarFoco() { corpo.querySelectorAll("[data-no]").forEach(b => b.classList.toggle("foco", b.dataset.no === foco)); esconder(); desenharPainel(); }
  function refazer(novas) {                   /* tirou uma escolha: as que dependiam dela saem também */
    const antes = novas; fila = [];
    for (const f of antes) {
      const e = agora(), todos = [...new Set([escolhido === null ? eu.item || "" : escolhido, f.vista])].flatMap(v => gruposDe(v, e)).flatMap(g => g.ramos.flatMap(r => r.nos.map(n => [n, r])));
      if (todos.some(([n, r]) => n.up && idNo(n, r) === f.id && n.estado === "pode")) fila.push(f);
    }
    if (!fila.length) resp = {}; else podar();
  }
  function cliqueArvore(d) {
    if (d.no !== undefined) { foco = foco === d.no ? "" : d.no; marcarFoco(); return true; }
    if (d.sair !== undefined) { foco = ""; marcarFoco(); return true; }
    const [n] = ultimosNos.get(foco) || [];
    if (d.escolher !== undefined && n) {
      if (E.umPorVez) { fila = []; }
      fila.push({ id: foco, up: n.up, nome: n.up.nome || n.nome, custo: n.custo || "", vista: escolhido === null ? eu.item || "" : escolhido }); if (estreita()) foco = ""; desenhar(); irPara(corpo.querySelector(".evo-extras")); return true; }
    if (d.ir !== undefined) { const x = extras().find(y => !y.opcional && (resp[y.id] || []).length !== (y.quantos || 1)); irPara(x && corpo.querySelector(`[data-pede="${x.id}"]`)); return true; }
    if (d.tirar !== undefined && n) { refazer(fila.filter(f => f.id !== foco)); desenhar(); return true; }
    if (d.achar !== undefined) {              /* leva até o próximo que dá para pegar */
      const lista = [...corpo.querySelectorAll(".e-pode[data-no]")], i = lista.findIndex(b => b.dataset.no === foco), b = lista[(i + 1) % lista.length];
      if (b) { foco = b.dataset.no; marcarFoco(); b.scrollIntoView({ block: "center", inline: "center", behavior: suave() }); } return true; }
    if (d.limpar !== undefined) { fila = []; resp = {}; desenhar(); return true; }
    if (d.extra !== undefined) {
      const x = extras().find(y => y.id === d.extra), v = resp[d.extra] || [], q = x.quantos || 1;
      resp[d.extra] = v.includes(d.op) ? v.filter(o => o !== d.op) : [...v, d.op].slice(-q); desenhar(); return true;
    }
    if (d.confirmar !== undefined) { aviso = ""; confirmando = true; desenharCerteza(); return true; }
    if (d.nao !== undefined) { confirmando = false; desenharCerteza(); return true; }
    if (d.ok !== undefined) { ganhos = null; desenharCerteza(); return true; }
    if (d.sim !== undefined) { upar(); return true; }
    return false;
  }
  async function upar() {
    if (mandando) return;
    mandando = true; aviso = ""; desenharCerteza();
    let j;
    try { j = await (await api("api/evoluir", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ arquivo, marca: info.marca, escolhas: fila.map(f => f.up), extras: resp }) })).json(); }
    catch (e) { j = { erro: "A mesa não respondeu. Confira a ficha antes de tentar de novo." }; }
    mandando = false;
    if (j.erro) { aviso = j.erro; desenharCerteza(); buscarMomento(); return; }
    fila = []; resp = {}; foco = ""; confirmando = false; ganhos = j.resumo; info = j.info || info;
    if (j.ficha) { eu = Object.assign(E.ler(j.ficha), { mestres: info.mestres || [], feitos: info.feitos || {} }); document.dispatchEvent(new Event("ficha-mudou")); }
    desenhar(); desenharCerteza();
  }

  /* ---------- catálogo ---------- */
  function telaCatalogo() {
    const c = E.itens.find(x => x.id === aberto);
    if (c) return telaItem(c);
    const grupos = [...new Set(E.itens.map(x => x.grupo))];
    return `${dono ? barraEstudio() : ""}${grupos.map(g => `<section><h3>${esc(g)}</h3><div class="evo-grade">${E.itens.filter(x => x.grupo === g).map(x => `
      <button type="button" class="liso evo-cartao" data-abrir="${x.id}"><span class="fig">${figura(x)}${selo(x)}</span>
        <span class="txt"><b>${esc(x.nome)}</b>${rotuloMeu(x.id) ? `<em>${esc(rotuloMeu(x.id))}</em>` : x.apelido ? `<em>${esc(x.apelido)}</em>` : ""}<small>${esc(x.texto)}</small></span></button>`).join("")}</div></section>`).join("")}`;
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
    const lados = topo || onde === ultimaTela ? [...corpo.querySelectorAll(".evo-rola")].map(x => x.scrollLeft) : null; ultimaTela = onde;
    const listas = Object.fromEntries([...corpo.querySelectorAll("[data-lista]")].map(x => [x.dataset.lista, x.scrollTop])), f = document.activeElement, tecla = f && corpo.contains(f) && f.dataset.op !== undefined ? [f.dataset.extra, f.dataset.op] : null;
    if (vista === "evolucao" && fila.length) podar();
    corpo.innerHTML = vista === "evolucao" ? telaEvolucao() : telaCatalogo();
    centrar(lados); corpo.querySelectorAll("[data-busca]").forEach(filtrar);
    corpo.querySelectorAll("[data-lista]").forEach(x => { x.scrollTop = listas[x.dataset.lista] || 0; });
    if (tecla) { const b = [...corpo.querySelectorAll("[data-op]")].find(x => x.dataset.extra === tecla[0] && x.dataset.op === tecla[1]); if (b) b.focus({ preventScroll: true }); }
    corpo.scrollTop = topo; desenharPainel(); desenharBarra(); vigiar();
  }
  janela.addEventListener("click", async e => {
    if (e.target === janela || e.target.closest("#fecharEvo")) { fechar(); return; }
    const b = e.target.closest("button"); if (!b) return;
    const d = b.dataset, c = E.itens.find(x => x.id === aberto);
    if (cliqueArvore(d)) return;
    if (d.v) { vista = d.v; if (d.v === "catalogo") aberto = ""; desenhar(); corpo.scrollTop = 0; }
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
    if (e.target.matches("[data-ver]")) { escolhido = e.target.value; foco = ""; desenhar(); return; }
    if (e.target.matches("[data-motor]")) { motor = e.target.value; e.target.blur(); desenhar(); }
    if (e.target.matches("[data-qualidade]")) { qualidade = e.target.value; e.target.blur(); desenhar(); }
  });
  janela.addEventListener("input", e => { if (e.target.matches("[data-busca]")) filtrar(e.target); if (e.target.matches("[data-prompt]")) rascunhos[aberto] = e.target.value; });
  document.addEventListener("keydown", e => {
    if (janela.hidden) return;
    const z = document.getElementById("zoomImg");
    if (e.key === "Escape") { e.stopPropagation(); if (z) z.remove(); else if (confirmando) { confirmando = false; desenharCerteza(); } else if (ganhos) { ganhos = null; desenharCerteza(); } else if (foco && !painel.hidden && estreita()) { foco = ""; marcarFoco(); } else fechar(); return; }
    if (e.key !== "Tab" || z) return;                                /* o Tab fica dentro da janela */
    const f = [...(certeza.hidden ? janela : certeza).querySelectorAll("button, select, textarea, [tabindex='0']")].filter(x => !x.disabled && x.offsetParent);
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
      const mudou = JSON.stringify(novo) !== JSON.stringify(Object.assign({}, eu, { mestres: undefined, feitos: undefined })); arquivo = (f && f.arquivo) || "";
      const i = info.arquivo === arquivo ? info : {}; eu = Object.assign(novo, { mestres: i.mestres || [], feitos: i.feitos || {} });
      if (mudou) { fila = []; resp = {}; }                             /* a ficha é outra: as escolhas de antes não valem mais */
      if (!janela.hidden) buscarMomento();
      const ficha = document.getElementById("fichaCorpo");
      if (f && ficha && !ficha.querySelector(".evo-atalho")) {       /* no celular, a barra de baixo não tem lugar para mais uma aba */
        const b = el(`<button type="button" class="sec evo-atalho">🌳 Evolução e ${esc(E.plural.toLowerCase())}</button>`);
        b.onclick = () => abrir("evolucao"); ficha.prepend(b);
      }
      if (mudou && !janela.hidden && vista === "evolucao") desenhar();
    },
  };
})();

/* O que a interface tem de próprio do SISTEMA DE JOGO: Vampiro: A Máscara (3ª edição).
   O motor (interface.html) chama estas funções; cada mesa (Vampiro, Lobisomem, Cthulhu) tem o seu sistema.js.
     cenaTopo(cena)            a frase da cena no topo (tempo · local)
     fichaHtml(f, cena)        a ficha no painel (f vem de sistema.py: ler_ficha)
     hudPartes(f)              os vitais resumidos no alto da cena (celular)
     lerRolagens(texto)        a saída do rolar.py -> rolagens
     NOMES_ROL, infoRolagem(r), pecasRolagem(r), classeDado(r, v, extra), rotuloFace(r, v, extra),
     faceAleatoria(r, v, extra), resultadoRolagem(r)   como cada rolagem aparece e cai na mesa
   Ajudantes do motor que pode usar: esc, attr, D (explicação do glossário), pontos, caixas, semPag, grupoHtml, etiquetas. */

const SISTEMA = {
  mesa: "Mesa de Vampiro",
  campoTempo: "Noite no jogo",
  rotuloTempo: "Noite",
  opcao1Solo: "gasto 1 Força de Vontade",
  opcao2Solo: "minha especialização vale",
};

/* ---------------- cena e ficha ---------------- */
function cenaTopo(cena) {
  return [cena[SISTEMA.campoTempo], cena["Local"]].filter(Boolean).map(s => s.split(";")[0]).join(" · ");
}

function ferimentoAtual(f) {
  const danos = (f.vitalidade || []).filter(v => v.dano);
  const ultimo = danos.length ? danos[danos.length - 1] : null;
  return { ultimo, pen: ultimo ? ultimo.pen : "0" };
}

function fichaHtml(f, cena) {
  const cab = Object.fromEntries(f.cabecalho);
  const s = f.sangue, w = f.fdv;
  const danos = f.vitalidade.filter(v => v.dano);
  const { ultimo, pen: penAtual } = ferimentoAtual(f);
  return `
    <h2>${esc(f.nome)}</h2>
    <div class="sub">${[
      cab["Clã"] && `<span${D(cab["Clã"]) || D("Clã")}>${esc(cab["Clã"])}</span>`,
      cab["Geração"] && `<span${D("Geração")}>${esc(cab["Geração"])} geração</span>`,
      cab["Seita"] && `<span${D(cab["Seita"]) || D("Seita")}>${esc(cab["Seita"])}</span>`].filter(Boolean).join(" · ")}</div>
    ${cab["Senhor (Sire)"] ? `<div class="sub"><span${D("Senhor")}>Senhor:</span> ${esc(cab["Senhor (Sire)"])}</div>` : ""}
    <div class="sub"><span${D(semPag(cab["Natureza"]), GLOSSARIO["Natureza"])}>${esc(semPag(cab["Natureza"]))}</span> /
      <span${D(semPag(cab["Comportamento"]), GLOSSARIO["Comportamento"])}>${esc(semPag(cab["Comportamento"]))}</span></div>

    <div class="bloco"><h3>Cena</h3><div class="cena-card">
      ${cena[SISTEMA.campoTempo] ? `<div><b>${SISTEMA.rotuloTempo}:</b> ${esc(cena[SISTEMA.campoTempo])}</div>` : ""}
      ${cena["Local"] ? `<div><b>Local:</b> ${esc(cena["Local"])}</div>` : ""}
    </div></div>

    <div class="bloco"><h3>Vitais</h3>
      ${s ? `<div class="vital" data-k="sangue" data-v="${s.atual}"${D("Pontos de Sangue")}><div class="trilha"><span class="rot">Pontos de Sangue</span>
        <span class="num">${s.atual} / ${s.max} · gasta ${s.turno} por turno</span></div>${caixas(s.atual, s.max)}</div>` : ""}
      ${w ? `<div class="vital" data-k="fdv" data-v="${w.atual}/${w.perm}"${D("Força de Vontade")}><div class="trilha"><span class="rot">Força de Vontade</span>
        <span class="num">${w.atual} de ${w.perm} para gastar</span></div>
        <div class="subtrilha"><small>permanente</small>${pontos(w.perm, 10)}</div>
        <div class="subtrilha"><small>atual</small><div class="caixas">${Array.from({ length: 10 }, (_, i) =>
          `<span class="cx fdv ${i < w.atual ? "cheia" : ""} ${i >= w.perm ? "fora" : ""}"></span>`).join("")}</div></div></div>` : ""}
      ${f.humanidade != null ? `<div class="vital trilha" data-k="hum" data-v="${f.humanidade}"${D("Humanidade")}>
        <span class="rot">Humanidade <span class="num">${f.humanidade}</span></span>${pontos(f.humanidade, 10)}</div>` : ""}
    </div>

    <div class="bloco" data-k="vit" data-v="${danos.map(d => d.dano).join("")}"><h3${D("Vitalidade")}>Vitalidade</h3>
      <div class="vit">${f.vitalidade.map(v => `
        <span class="${ultimo === v ? "atual" : ""}"${D(v.nivel)}>${esc(v.nivel)}</span><span class="pen">${esc(v.pen)}</span>
        <span class="cx ${v.dano ? "dano" : ""}">${v.dano === "X" ? "✕" : v.dano ? "/" : ""}</span>`).join("")}</div>
      <div class="penalidade"${D("Penalidade atual")}>Penalidade atual: <b>${esc(penAtual === "—" ? "não pode agir" : penAtual)}</b></div>
    </div>

    <div class="bloco"><h3>Atributos</h3>${grupoHtml(f.atributos, "at")}</div>

    <div class="bloco ${ocultarZeros ? "oculta-zero" : ""}" id="blocoHab"><h3>Habilidades
      <span class="alternar" id="altZeros">${ocultarZeros ? "mostrar todas" : "ocultar zeradas"}</span></h3>
      ${grupoHtml(f.habilidades, "hab")}
      ${f.especializacoes ? `<div class="vant" style="margin-top:8px"><span class="k"${D("Especializações")}>Especializações</span>${esc(f.especializacoes)}</div>` : ""}
    </div>

    <div class="bloco"><h3>Vantagens</h3>${f.vantagens.map(([k, v]) =>
      `<div class="vant" data-k="vant:${attr(k)}" data-v="${attr(v)}"><span class="k"${D(k)}>${esc(k)}</span>${etiquetas(v)}</div>`).join("")}</div>

    <div class="bloco" data-k="xp" data-v="${f.xp.disp}/${f.xp.total}"><h3${D("Experiência")}>Experiência</h3>
      <div class="trilha"><span class="rot">Disponível</span><span class="num">${f.xp.disp} (total ganho ${f.xp.total})</span></div></div>

    ${Object.entries(f.extras).map(([k, v]) => `<div class="bloco"><details><summary${D(k)}>${esc(k)}</summary><div class="txt">${esc(v)}</div></details></div>`).join("")}
  `;
}

/* vitais resumidos no alto da cena (celular): [classe, html, valor que, se mudar, pisca] */
function hudPartes(f) {
  const s = f.sangue, w = f.fdv;
  const { ultimo, pen } = ferimentoAtual(f);
  const ferido = !!ultimo;
  return [
    s && ["h-sangue", `<svg width="11" height="13" viewBox="0 0 12 14"><path d="M6 0C8 3.4 11 6.2 11 9a5 5 0 0 1-10 0C1 6.2 4 3.4 6 0z" fill="#d62828"/></svg><b>${s.atual}</b>/${s.max}`, s.atual],
    w && ["h-fdv", `FdV <b>${w.atual}</b>/${w.perm}`, w.atual],
    ["h-vit" + (ferido ? " h-ferido" : ""), ferido ? `<b>${esc(ultimo.nivel)}</b>${pen && pen !== "0" ? " " + esc(pen === "—" ? "" : pen) : ""}` : "Ileso", ferido ? ultimo.nivel : ""],
    f.humanidade != null && ["h-hum", `Hum <b>${f.humanidade}</b>`, f.humanidade],
  ];
}

/* ---------------- dados: lê a saída do rolar.py e mostra d10 de verdade ---------------- */
function lerRolagens(texto) {
  const rols = []; let r = null;
  for (const bruta of texto.replace(/\r/g, "").split("\n")) {
    const l = bruta.trim().replace(/^🎲\s*/, ""); let m;
    if (r && (m = l.match(/^1d10 = (\d+) \+ (-?\d+)/))) { r.dados = [+m[1]]; r.bonus = +m[2]; continue; }
    if ((m = l.match(/^(TESTE|DANO|ABSORÇÃO|INICIATIVA)\b(.*)$/) || l.match(/^(\d+d10)(\s+—\s+.*)?$/))) {
      const [cab, motivo] = (m[2] || "").split(/\s+—\s+/);
      r = { tipo: m[1], cab: (cab || "").trim(), motivo: (motivo || "").trim(), dados: [], extras: [], dif: 6, res: "", fdv: / \+FdV/.test(cab || ""), esp: / \+esp/.test(cab || "") };
      if (r.tipo === "TESTE") { const d = (cab || "").match(/dif (\d+)/); if (d) r.dif = +d[1]; }
      rols.push(r); continue;
    }
    if (!r) continue;
    if ((m = l.match(/^Dados:\s*(\[[\d,\s]*\])/))) r.dados = JSON.parse(m[1]);
    else if ((m = l.match(/^Re-rolagens[^:]*:\s*(\[[\d,\s]*\])/))) r.extras = JSON.parse(m[1]);
    else if ((m = l.match(/^=>\s*(.*)$/))) { r.res = m[1]; if (/^\[[\d,\s]*\]$/.test(m[1])) r.dados = JSON.parse(m[1]); }
    else if (/^Parada com 0 dados/.test(l)) r.res = "Sem dados: não dá para tentar";
    else if (/:\s*0 dados/.test(l)) r.res = l;
  }
  return rols.filter(x => x.res || x.dados.length);
}
const NOMES_ROL = { TESTE: "Teste", DANO: "Dano", "ABSORÇÃO": "Absorção", INICIATIVA: "Iniciativa" };
function infoRolagem(r) {
  return r.tipo === "TESTE" ? [`${r.dados.length} dados`, `dificuldade ${r.dif}`, r.esp && "especialização: 10 rola de novo", r.fdv && "+1 sucesso de Força de Vontade"]
    : r.tipo === "INICIATIVA" ? ["1d10 + Destreza + Raciocínio"]
    : /d10$/.test(r.tipo) ? [] : [`${r.dados.length} dados`, "dificuldade 6, sem falha crítica"];
}
/* os dados na ordem em que aparecem; {sep: "texto"} é um separador entre eles */
function pecasRolagem(r) {
  const p = r.dados.map(v => ({ v }));
  if (r.extras.length) p.push({ sep: "10 rola de novo →" }, ...r.extras.map(v => ({ v, extra: true })));
  if (r.bonus != null) p.push({ sep: `+ ${r.bonus}` });
  return p;
}
function classeDado(r, v, extra) {
  if (r.tipo === "INICIATIVA" || /d10$/.test(r.tipo)) return "neutro";
  if (v === 1 && r.tipo === "TESTE" && !extra) return "um";      // nas re-rolagens da especialização, 1 não cancela
  if (v >= r.dif) return v === 10 ? "suc dez" : "suc";
  return "";
}
function rotuloFace(r, v) { return v; }
function faceAleatoria() { return 1 + Math.floor(Math.random() * 10); }
function resultadoRolagem(r) {
  const t = r.res || "";
  let m;
  if (/FALHA CRÍTICA/.test(t)) return { cls: "critica", txt: "Falha crítica", sub: "algo dá errado de verdade" };
  if (/^FALHA/.test(t)) return { cls: "falha", txt: "Falha", sub: "não sobrou nenhum sucesso" };
  if ((m = t.match(/^SUCESSO:\s*(\d+)\s*\((.*)\)/))) return { cls: "sucesso", txt: `Sucesso · ${m[1]}`, sub: m[2] };
  if ((m = t.match(/^(Dano|Absorvido):\s*(\d+)/))) return { cls: "sucesso", txt: `${m[1] === "Dano" ? "Dano" : "Absorve"} · ${m[2]}`, sub: m[1] === "Dano" ? "níveis de dano, antes da absorção" : "níveis de dano a menos" };
  if ((m = t.match(/^Iniciativa (\d+)/))) return { cls: "neutro", txt: `Iniciativa · ${m[1]}`, sub: r.bonus != null ? `${r.dados[0]} no dado + ${r.bonus}` : "" };
  if (/^\[/.test(t)) return { cls: "neutro", txt: "", sub: "" };
  return { cls: "neutro", txt: t, sub: "" };
}

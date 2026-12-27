/* Evolução e catálogo desta mesa: Vampiro: A Máscara. A tela é o catalogo.js (igual em todas as mesas); aqui fica o que é
   do jogo: os clãs, como ler a ficha, quanto custa cada passo e o pedido das ilustrações. As Disciplinas e os poderes
   vêm do glossario.js. Textos curtos, nas nossas palavras; a página do livro vai junto. */
window.EVOLUCAO = (() => {
  const CLAS = [
    { id: "brujah", nome: "Brujah", apelido: "Ralé", grupo: "Camarilla", trilhas: ["Rapidez", "Potência", "Presença"], p: 68, cor: "#b3352f",
      texto: "Rebeldes e idealistas, sempre com uma causa e pouca paciência.", bom: "Briga de perto, discursos inflamados e personagens que não aceitam ordens.",
      fraqueza: "Dificuldade +2 nos testes para resistir ao frenesi.",
      img: "a defiant street revolutionary vampire woman with cropped hair and a worn leather jacket, standing on the hood of a wrecked car during a night protest, clenched fist, red flares behind her" },
    { id: "gangrel", nome: "Gangrel", apelido: "", grupo: "Camarilla", trilhas: ["Animalismo", "Fortitude", "Metamorfose"], p: 70, cor: "#7d6a3a",
      texto: "Andarilhos selvagens, à vontade longe das cidades e perto da Besta.", bom: "Sobreviver sozinho, lutar com garras e viajar entre cidades.",
      fraqueza: "Cada frenesi deixa um traço animal; a cada 5 traços permanentes, perde 1 ponto num Atributo Social.",
      img: "a feral wandering vampire man with long tangled hair, amber animal eyes and clawed hands, heavy travel coat, crouching at the edge of a dark forest road with a wolf beside him, moonlight" },
    { id: "malk", nome: "Malkavianos", apelido: "Lunáticos", grupo: "Camarilla", trilhas: ["Auspícios", "Demência", "Ofuscação"], p: 72, cor: "#7a5aa8",
      texto: "Profetas loucos. A insanidade às vezes enxerga o que os outros não veem.", bom: "Descobrir segredos, visões e personagens imprevisíveis.",
      fraqueza: "Começa com pelo menos uma perturbação permanente (p. 222). Força de Vontade só a suprime por um tempo.",
      img: "a haunted prophetic vampire in a buttoned old coat, mismatched eyes, surrounded by fractured mirrors each showing a different expression, scattered handwritten notes, uneasy smile" },
    { id: "nosf", nome: "Nosferatu", apelido: "Ratos de Esgoto", grupo: "Camarilla", trilhas: ["Animalismo", "Ofuscação", "Potência"], p: 74, cor: "#5f7a52",
      texto: "Deformados pelo Abraço, vivem nos esgotos e negociam segredos.", bom: "Espionar, saber de tudo e agir sem ser visto.",
      fraqueza: "Aparência 0 para sempre. Ações sociais de primeira impressão (exceto intimidar) falham.",
      img: "a hideous hairless vampire with leathery grey skin, pointed ears and long fingers, hooded rags, lit by an old monitor in a brick sewer tunnel, rats around, shrewd intelligent eyes" },
    { id: "tor", nome: "Toreador", apelido: "Degenerados", grupo: "Camarilla", trilhas: ["Auspícios", "Rapidez", "Presença"], p: 76, cor: "#c0506f",
      texto: "Artistas e mecenas, obcecados pela beleza.", bom: "Encantar pessoas, vida social e personagens ligados à arte.",
      fraqueza: "Diante de algo realmente belo: Autocontrole (dif. 6) ou fica fascinado pela cena inteira.",
      img: "an elegant vampire sculptor in a dark velvet suit, holding a marble rose, in a candlelit private gallery full of unfinished statues, melancholic beauty" },
    { id: "tre", nome: "Tremere", apelido: "Feiticeiros", grupo: "Camarilla", trilhas: ["Auspícios", "Dominação", "Taumaturgia"], p: 78, cor: "#a8322a",
      texto: "Magos do sangue, com a hierarquia mais rígida dos clãs.", bom: "Magia, estudo do oculto e política de bastidores.",
      fraqueza: "Um passo rumo ao Laço de Sangue com os anciões do clã; a Dominação deles contra você tem dificuldade −1.",
      img: "a stern vampire occult scholar in a high-collared dark robe, drops of blood floating above an open palm and forming geometric symbols, old library with brass instruments" },
    { id: "ven", nome: "Ventrue", apelido: "Sangue Azul", grupo: "Camarilla", trilhas: ["Dominação", "Fortitude", "Presença"], p: 80, cor: "#4a6a9c",
      texto: "Aristocratas que comandam a Camarilla.", bom: "Liderar, dar ordens e mexer com dinheiro e poder.",
      fraqueza: "Só se alimenta de um tipo de mortal, escolhido na criação (ex.: médicos, loiros, fiéis de uma igreja).",
      img: "an aristocratic vampire executive in an immaculate dark suit with a signet ring, seated at the head of a long table in a penthouse at night, city lights behind, commanding gaze" },
    { id: "las", nome: "Lasombra", apelido: "Guardiões", grupo: "Sabá", trilhas: ["Dominação", "Tenebrosidade", "Potência"], p: 84, cor: "#5a5f73",
      texto: "Senhores das sombras e líderes do Sabá.", bom: "Comandar pelo medo e lutar com as próprias trevas.",
      fraqueza: "Sem reflexo em espelhos, fotos e câmeras. Sofre 1 nível extra de dano do sol.",
      img: "a noble sinister vampire woman in black clerical-inspired clothes, tendrils of living shadow rising from the floor around her, empty mirror behind her with no reflection, ruined cathedral" },
    { id: "tzi", nome: "Tzimisce", apelido: "Demônios", grupo: "Sabá", trilhas: ["Animalismo", "Auspícios", "Vicissitude"], p: 86, cor: "#8c3f4c",
      texto: "Moldam a carne como argila. Territoriais e eruditos.", bom: "Terror corporal, disfarces perfeitos e personagens inumanos.",
      fraqueza: "Precisa dormir com dois punhados de terra importante da vida mortal; sem isso, as paradas caem pela metade a cada 24 h.",
      img: "an alien, unnaturally symmetrical vampire noble with sculpted cheekbones and subtle bone ridges along the brow, embroidered eastern european coat, holding a handful of earth, cold ancestral manor" },
    { id: "ass", nome: "Assamitas", apelido: "Assassinos", grupo: "Independente", trilhas: ["Rapidez", "Ofuscação", "Quietus"], p: 90, cor: "#a2622f",
      texto: "Assassinos de aluguel com código próprio.", bom: "Ataques silenciosos, honra e contratos perigosos.",
      fraqueza: "Ao provar sangue de vampiro: Autocontrole (dif. pontos bebidos +3) ou se vicia.",
      img: "a silent vampire assassin in dark layered modern clothes and a scarf, curved blade glistening with dark blood, balanced on a rooftop ledge above a sleeping city" },
    { id: "set", nome: "Seguidores de Set", apelido: "Serpentes", grupo: "Independente", trilhas: ["Ofuscação", "Presença", "Serpentis"], p: 92, cor: "#4f8a6b",
      texto: "Corruptores, devotos de um deus antigo.", bom: "Tentar, corromper e descobrir a fraqueza dos outros.",
      fraqueza: "Luz do sol causa +2 níveis de dano; luz muito forte tira 1 dado de todas as paradas.",
      img: "a charismatic vampire cult leader with slit serpent pupils and gold jewelry, a cobra coiled along the arm, incense smoke in an underground temple beneath a nightclub" },
    { id: "gio", nome: "Giovanni", apelido: "Necromantes", grupo: "Independente", trilhas: ["Dominação", "Necromancia", "Potência"], p: 94, cor: "#6d7f86",
      texto: "Família de mercadores que negocia com os mortos.", bom: "Falar com fantasmas, negócios de família e muito dinheiro.",
      fraqueza: "O Beijo causa o dobro de dano ao mortal (2 níveis por ponto de sangue).",
      img: "a well-dressed vampire from an old merchant family in a family mausoleum, translucent ghosts gathering behind his shoulders, ledger and silver coins on a stone table" },
    { id: "rav", nome: "Ravnos", apelido: "Enganadores", grupo: "Independente", trilhas: ["Animalismo", "Quimerismo", "Fortitude"], p: 96, cor: "#c98a35",
      texto: "Andarilhos ilusionistas e trapaceiros.", bom: "Golpes, ilusões e viver na estrada.",
      fraqueza: "Têm um vício (mentir, roubar, jogar...). Diante da chance: Autocontrole (dif. 6) ou cede.",
      img: "a roguish wandering vampire illusionist in a dusty long coat, juggling flames that turn into birds of light, roadside carnival at night, sly grin" },
    { id: "cait", nome: "Caitiff", apelido: "Sem clã", grupo: "Anarquistas", trilhas: [], p: 105, cor: "#77706c",
      texto: "Sangue fraco, sem clã e sem lugar. Desprezados por quase todos.", bom: "Montar o personagem do seu jeito e começar por baixo.",
      fraqueza: "Sem fraqueza de clã, mas sem apoio de ninguém. Escolhem qualquer Disciplina; na experiência, cada nível custa ×6.",
      img: "a lonely clanless young vampire in a hooded jacket under a flickering streetlight, rain, looking at their own pale hands, empty alley" },
  ];
  const norm = s => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
  /* "Tzimisce", "Malkaviano", "Setita"... -> o clã do catálogo */
  function achar(nome) {
    const n = norm(nome).replace(/s$/, "");
    if (!n) return null;
    if (/^set|setita/.test(n)) return CLAS.find(c => c.id === "set");
    return CLAS.find(c => norm(c.nome).replace(/s$/, "") === n) || CLAS.find(c => n.startsWith(norm(c.nome).replace(/s$/, ""))) || null;
  }

  /* da ficha (sistema.py: ler_ficha) para o que a evolução precisa */
  function ler(f) {
    const cab = Object.fromEntries((f && f.cabecalho) || []), cla = achar(cab["Clã"]), tem = {};
    const linha = ((f && f.vantagens) || []).find(v => /^Disciplinas/.test(v[0]));
    /* "Auspícios 1 · Vicissitude 2 (Moldar a Carne, ...)" ou "Rapidez 1, Potência 1" */
    for (const m of (linha ? linha[1] : "").replace(/\([^)]*\)/g, "").matchAll(/([^\d,;·]+?)\s*(\d+)/g)) {
      const nome = Object.keys(DISCIPLINAS).find(d => norm(d) === norm(m[1]));
      if (nome) tem[nome] = +m[2];
    }
    return { nome: f ? f.nome : "", item: cla ? cla.id : "", tem, xp: (f && f.xp && f.xp.disp) || 0,
             recurso: `${(f && f.xp && f.xp.disp) || 0} de experiência` };
  }

  /* custo do nível n (regras/resumo.md, Experiência, p. 141-143) */
  const fator = (doCla, caitiff) => caitiff ? 6 : doCla ? 5 : 7;
  const custo = (n, k) => n === 1 ? 10 : (n - 1) * k;

  function ramo(nome, eu, doCla) {
    const d = DISCIPLINAS[nome], atual = eu.tem[nome] || 0, caitiff = eu.item === "cait", k = fator(doCla, caitiff), nos = [];
    for (let n = 1; n <= 5; n++) {
      const pod = d.passiva ? [`${nome} ${n}`, d.passiva] : d.poderes[n - 1], c = custo(n, k);
      let estado = "falta", requisito;
      if (n <= atual) { estado = "tem"; requisito = "Você já tem."; }
      else if (n === atual + 1) {
        const falta = c - eu.xp;
        requisito = `Custa ${c} de experiência: você tem ${eu.xp}` + (falta > 0 ? `, faltam ${falta}.` : ".");
        if (falta <= 0) estado = "pode";
        if (!atual) requisito += " Disciplina nova também pede um professor ou muito estudo: combine com o Narrador.";
      } else {
        let soma = 0; for (let i = atual + 1; i <= n; i++) soma += custo(i, k);
        requisito = `Primeiro o nível ${n - 1}. Este passo custa ${c} de experiência; de onde você está até aqui, ${soma}.`;
      }
      if (!doCla && !atual && !caitiff && estado !== "tem") estado = estado === "pode" ? "pode" : "outro";
      nos.push({ nome: pod[0], nivel: n, texto: pod[1], estado, custo: n <= atual ? "" : c + " XP", requisito });
    }
    return { nome, texto: d.d, pagina: d.p, nos,
             nota: caitiff ? "" : doCla ? "do seu clã" : "de outro clã",
             extra: nome === "Taumaturgia" || nome === "Necromancia" ? "Aqui está a trilha principal. Uma trilha nova custa 7; subir uma secundária, o nível atual × 4." : "" };
  }

  /* os ramos que aparecem ao escolher um clã ("" = todas as Disciplinas) */
  function ramos(id, eu) {
    const meu = CLAS.find(c => c.id === eu.item), alvo = CLAS.find(c => c.id === id);
    const doCla = n => !!meu && meu.trilhas.includes(n);
    const grupo = (titulo, nomes) => ({ titulo, ramos: nomes.map(n => ramo(n, eu, doCla(n))) });
    const todas = Object.keys(DISCIPLINAS), aprendidas = todas.filter(n => eu.tem[n]);
    if (!alvo || !alvo.trilhas.length) {
      const g = [grupo("Todas as Disciplinas", todas.filter(n => !eu.tem[n]))];
      if (aprendidas.length) g.unshift(grupo("As que você já tem", aprendidas));
      return g;
    }
    const g = [grupo(alvo === meu ? "Disciplinas do seu clã" : "Disciplinas de " + alvo.nome, alvo.trilhas)];
    const fora = aprendidas.filter(n => !alvo.trilhas.includes(n));
    if (alvo === meu && fora.length) g.push(grupo("Suas outras Disciplinas", fora));
    return g;
  }

  return {
    aba: "EVOLUÇÃO", plural: "Clãs", singular: "clã", todas: "Todas as Disciplinas", itens: CLAS, ler, ramos,
    resumoMenu: "Disciplinas, poderes e os clãs",
    comoGastar: "Aqui é só para consultar. Para gastar experiência, diga ao Narrador na cena o que quer aprender.",
    legenda: { tem: "já tem", pode: "pode pegar agora", falta: "ainda falta", outro: "de outro clã" },
    /* a ficha do clã no catálogo */
    detalhes: c => [
      ["Bom para", c.bom],
      ["Disciplinas", c.trilhas.length ? c.trilhas.map(n => ({ nome: n, dica: `${DISCIPLINAS[n].d} (p. ${DISCIPLINAS[n].p})` })) : "Qualquer uma, à sua escolha."],
      ["Vantagem", c.trilhas.length ? "Subir uma Disciplina do clã custa o nível atual × 5 de experiência (as de fora custam × 7)." : "Pode começar com três pontos em quaisquer Disciplinas, mesmo as raras."],
      ["Fraqueza", c.fraqueza],
    ],
    /* o pedido inicial de cada ilustração (em inglês, que os dois geradores entendem melhor). Arte original, um estilo só. */
    pedido: c => `Full-length character portrait: ${c.img}. Style: gothic-punk oil painting, dramatic chiaroscuro, visible brushwork, muted palette with deep crimson and old gold accents, modern world of darkness at night, single main figure, vertical composition with the face in the upper third. Original character design. No text, no letters, no logo, no frame.`,
  };
})();

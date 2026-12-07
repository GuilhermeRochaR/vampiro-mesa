/* Glossário da mesa: explicações que aparecem ao passar o mouse na ficha e nos termos da narração.
   Nomes dos poderes conforme o capítulo 4 do livro (p. 144-189). Textos curtos, com as palavras da mesa. */

const GLOSSARIO = {
  // Atributos
  "Força": "Força física bruta. Soma no dano de socos, chutes e armas brancas, e define quanto peso você ergue.",
  "Destreza": "Agilidade, coordenação e reflexos. Base dos ataques, da esquiva e de tudo que pede mãos precisas.",
  "Vigor": "Resistência do corpo. Vampiros usam o Vigor para absorver dano de contusão e letal.",
  "Carisma": "Capacidade de atrair, cativar e fazer os outros gostarem de você.",
  "Manipulação": "Capacidade de convencer, enganar e levar os outros a fazer o que você quer.",
  "Aparência": "O impacto da sua imagem. Nosferatu têm Aparência 0 e falham em testes que dependem dela (p. 75).",
  "Percepção": "Notar o que está ao redor: detalhes, sons, cheiros, algo fora do lugar.",
  "Inteligência": "Memória, raciocínio lógico e capacidade de aprender e resolver problemas.",
  "Raciocínio": "Pensar rápido e reagir a imprevistos. Entra na iniciativa do combate (Raciocínio + Prontidão).",
  "Físicos": "Força, Destreza e Vigor.", "Sociais": "Carisma, Manipulação e Aparência.", "Mentais": "Percepção, Inteligência e Raciocínio.",
  // Talentos
  "Talentos": "Habilidades intuitivas: dá para tentar mesmo sem pontos.",
  "Prontidão": "Estar atento ao perigo. Entra na iniciativa e em testes para perceber emboscadas.",
  "Esportes": "Correr, saltar, escalar, nadar, arremessar.",
  "Briga": "Luta desarmada: socos, chutes, agarrar, imobilizar.",
  "Esquiva": "Sair do caminho de golpes e tiros. Cada sucesso cancela um sucesso do ataque.",
  "Empatia": "Perceber o que os outros sentem e se estão mentindo.",
  "Expressão": "Comunicar ideias e emoções: escrita, poesia, discursos.",
  "Intimidação": "Fazer os outros terem medo de você, de forma sutil ou explícita.",
  "Liderança": "Fazer os outros seguirem você e obedecerem às suas ordens.",
  "Manha": "Conhecimento das ruas: gírias, quem vende o quê, como se virar na noite.",
  "Lábia": "Enganar, blefar e enrolar com conversa.",
  // Perícias
  "Perícias": "Habilidades treinadas: sem pontos, a dificuldade sobe.",
  "Empatia c/ Animais": "Entender e lidar com animais, acalmá-los ou treiná-los.",
  "Ofícios": "Trabalhos manuais e técnicos: marcenaria, mecânica, consertos.",
  "Condução": "Dirigir veículos em situações difíceis: perseguições, fugas, manobras.",
  "Etiqueta": "Saber se portar em cada ambiente, da corte do Príncipe a um culto.",
  "Armas de Fogo": "Usar, manter e reconhecer armas de fogo.",
  "Armas Brancas": "Lutar com facas, bastões, espadas e outras armas de mão.",
  "Performance": "Atuar, cantar, tocar instrumentos, dançar diante de um público.",
  "Segurança": "Fechaduras, alarmes, câmeras: abrir, desativar, contornar.",
  "Furtividade": "Mover-se sem ser visto nem ouvido; seguir alguém sem ser notado.",
  "Sobrevivência": "Virar-se em ambientes hostis: mata, mangue, abrigo, rastros.",
  // Conhecimentos
  "Conhecimentos": "Habilidades estudadas: sem pontos, quase nunca dá para tentar.",
  "Acadêmicos": "Cultura geral: história, artes, filosofia, literatura.",
  "Computador": "Usar, programar e invadir sistemas e redes.",
  "Finanças": "Dinheiro, contabilidade, investimentos, seguir o rastro de transações.",
  "Investigação": "Procurar pistas, examinar cenas, ligar os pontos.",
  "Direito": "Leis, processos, polícia e burocracia da justiça.",
  "Linguística": "Outras línguas. Cada ponto é um idioma a mais além do nativo.",
  "Medicina": "Primeiros socorros, anatomia, tratamento de ferimentos e doenças.",
  "Ocultismo": "Saber sobre o sobrenatural, lendas, rituais. Nem tudo é verdade.",
  "Política": "Como o poder funciona: governo, partidos e, na noite, a política dos Membros.",
  "Ciência": "Física, química, biologia e o método científico.",
  // Vitais
  "Pontos de Sangue": "O sangue no seu corpo. Perde 1 ao despertar a cada noite. Gasta-se para curar dano (1 ponto = 1 nível de contusão ou letal), aumentar um Atributo Físico e ativar Disciplinas. O máximo e o gasto por turno dependem da Geração (p. 138-139).",
  "Força de Vontade": "Determinação. Os círculos são o valor permanente (o que se rola); os quadrados são os pontos atuais (o que se gasta). Gastar 1 ponto dá 1 sucesso automático, ou segura a Besta por um turno num frenesi (p. 136-137).",
  "Humanidade": "Quanto do ser humano ainda resta em você. Cai quando você comete pecados (teste de Consciência). Quanto mais baixa, mais perto da Besta (p. 134-136, 221).",
  "Vitalidade": "Os níveis de dano. Cada nível marcado dá a penalidade da linha mais baixa ferida a todas as ações. / = contusão ou letal, X = agravado (fogo, sol, presas e garras sobrenaturais).",
  "Penalidade atual": "Dados que você perde em todas as ações por causa dos ferimentos.",
  "Escoriado": "Arranhões e hematomas. Sem penalidade.",
  "Machucado": "Ferimentos leves. -1 dado nas ações.",
  "Ferido": "Ferimentos que atrapalham. -1 dado nas ações.",
  "Ferido gravemente": "Ferimentos sérios. -2 dados nas ações.",
  "Espancado": "Muito ferido. -2 dados nas ações.",
  "Aleijado": "Mal consegue se mexer. -5 dados nas ações, e só se arrasta.",
  "Incapacitado": "Não pode agir. Um vampiro abaixo disso entra em torpor ou sofre a Morte Final (p. 216).",
  "Experiência": "Pontos ganhos ao fim de cada sessão para melhorar a ficha (custos na p. 141-143).",
  "Especializações": "Uma área em que você é especialmente bom (só com 4+ na Característica): cada 10 conta e é rolado de novo.",
  // Cabeçalho
  "Clã": "A linhagem vampírica, herdada do seu Senhor. Define as Disciplinas do clã e a sua maldição.",
  "Geração": "A distância até Caim. Quanto mais baixa, mais sangue você guarda e mais pode gastar por turno (tabela p. 139).",
  "Seita": "O grupo político de Membros a que você pertence.",
  "Senhor": "O vampiro que fez o seu Abraço.",
  "Natureza": "Quem você é por dentro. Agir de acordo com ela pode recuperar Força de Vontade.",
  "Comportamento": "A máscara que você mostra aos outros. Pode ser diferente da Natureza.",
  // Seitas
  "Camarilla": "A grande seita que defende a Máscara e as Tradições e governa as cidades através do Príncipe.",
  "Sabá": "Fanáticos que rejeitam a humanidade e guerreiam contra a Camarilla.",
  "Anarquistas": "Jovens que rejeitam os anciões e lutam por cidades livres.",
  "Independente": "Sem seita: o seu clã, ou você mesmo, negocia com todos.",
  // Vantagens
  "Disciplinas": "Os poderes sobrenaturais do sangue. Cada ponto libera um poder novo.",
  "Antecedentes": "Recursos e relações fora da ficha: contatos, dinheiro, aliados, mentor.",
  "Virtudes": "A base moral. Consciência e Autocontrole definem a Humanidade inicial; Coragem, a Força de Vontade.",
  "Contatos": "Pessoas que te passam informação. Cada ponto é uma rede de fontes.",
  "Mentor": "Um Membro mais velho que te orienta e protege, por interesse próprio.",
  "Recursos": "Dinheiro e bens. 1 ponto: o suficiente para viver modestamente.",
  "Aliados": "Mortais que te ajudam de verdade, quando você precisa.",
  "Rebanho": "Mortais dos quais você se alimenta com facilidade e segurança.",
  "Influência": "Poder sobre instituições mortais: polícia, imprensa, governo.",
  "Status": "Prestígio entre os Membros da cidade.",
  "Lacaios": "Servos leais, muitas vezes carniçais.",
  "Fama": "Você é conhecido entre os mortais.",
  "Consciência": "Senso de certo e errado. Rola-se para não perder Humanidade depois de um pecado.",
  "Autocontrole": "Domínio sobre a Besta. Rola-se para resistir ao frenesi (a parada nunca passa dos Pontos de Sangue).",
  "Coragem": "Enfrentar o medo. Rola-se contra o Rötschreck, o pavor do fogo e do sol.",
  "Fraqueza": "A maldição do seu clã: um preço que o sangue cobra sempre.",
  "Qualidades": "Vantagens e defeitos especiais comprados na criação (p. 295-302).",
  "Perturbações": "Loucuras que a mente do vampiro carrega (p. 222-224).",
  // Termos do jogo (também marcados na narração)
  "Membros": "Como os vampiros chamam a si mesmos.",
  "Cainita": "Outro nome para vampiro: descendente de Caim.",
  "Besta": "O lado animal do vampiro: fome, fúria e medo. Quando vence, vem o frenesi.",
  "Máscara": "A Primeira Tradição: esconder dos mortais que os vampiros existem. Quebrá-la é o crime mais grave.",
  "Frenesi": "A Besta assume o controle: fúria ou fome cega. Resiste-se com Autocontrole (p. 228-229).",
  "Rötschreck": "O Terror Vermelho: pânico diante do fogo ou do sol. Resiste-se com Coragem (p. 229).",
  "Abraço": "O ato de transformar um mortal em vampiro.",
  "Beijo": "A mordida do vampiro. Dá prazer à vítima, que raramente resiste.",
  "Príncipe": "O vampiro que governa a cidade em nome da Camarilla.",
  "Elísio": "Território neutro (teatros, museus) onde a violência entre Membros é proibida.",
  "Laço de Sangue": "Beber o sangue do mesmo vampiro em três noites diferentes cria lealdade e amor forçados por ele (p. 218-220).",
  "Diablerie": "Beber a alma de outro vampiro até a Morte Final. Crime terrível; pode baixar a sua Geração (p. 224-226).",
  "Carniçal": "Mortal que bebe sangue de vampiro sem ser Abraçado: não envelhece e ganha um pouco de poder.",
  "Torpor": "Um sono parecido com a morte, quando o vampiro é ferido demais ou fica sem sangue (p. 216).",
  "Morte Final": "A destruição definitiva do vampiro.",
  "Vitae": "O sangue dos vampiros.",
  "Refúgio": "O lugar onde o vampiro dorme de dia, longe do sol.",
  "Caçada": "Sair para se alimentar. Teste conforme o lugar (p. 201).",
  "Sucesso automático": "Parada maior ou igual à dificuldade, fora de combate e sem pressa: passa sem rolar, com 1 sucesso (p. 193).",
  "Falha crítica": "Nenhum sucesso e pelo menos um 1 nos dados: algo dá errado de verdade (p. 192).",
  "Dificuldade": "O número que cada dado precisa alcançar para ser sucesso. Padrão 6; vai de 2 a 10 (p. 191-192).",
  "Especialização": "Uma área em que você é muito bom: cada 10 conta e é rolado de novo (p. 117).",
  "Contusão": "Dano de socos e pancadas. Vampiros absorvem com Vigor e o curam com sangue facilmente.",
  "Dano letal": "Dano de facas e balas. Vampiros absorvem com Vigor e curam com sangue.",
  "Agravado": "Dano de fogo, sol, presas e garras sobrenaturais. Só Fortitude absorve; cura devagar (p. 217-218).",
  "Iniciativa": "Quem age primeiro no turno: 1d10 + Raciocínio + Prontidão (p. 207).",
  "Absorção": "Rolar Vigor (e Fortitude) para reduzir o dano recebido (p. 209).",
  "Gehenna": "O fim dos tempos profetizado, quando os Antediluvianos despertarão para devorar os seus descendentes.",
  "Caitiff": "Vampiros sem clã, de sangue fraco e desprezados. Sem fraqueza de clã; escolhem qualquer Disciplina, mas pagam caro (×6) para evoluí-las com experiência (p. 105).",
};

/* Clãs: o que são e a maldição (fraqueza) */
for (const [nome, apelido, disc, texto, fraqueza, pag] of [
  ["Brujah", "Ralé", "Rapidez, Potência, Presença", "Rebeldes e idealistas, sempre com uma causa e pouca paciência.", "Dificuldade +2 nos testes para resistir ao frenesi.", 68],
  ["Gangrel", "", "Animalismo, Fortitude, Metamorfose", "Andarilhos selvagens, à vontade longe das cidades e perto da Besta.", "Cada frenesi deixa um traço animal; a cada 5 traços, perde 1 ponto num Atributo Social.", 70],
  ["Malkavianos", "Lunáticos", "Auspícios, Demência, Ofuscação", "Profetas loucos. A insanidade às vezes enxerga o que os outros não veem.", "Pelo menos uma perturbação permanente (p. 222).", 72],
  ["Nosferatu", "Ratos de Esgoto", "Animalismo, Ofuscação, Potência", "Deformados pelo Abraço, vivem nos esgotos e negociam segredos.", "Aparência 0 para sempre.", 74],
  ["Toreador", "Degenerados", "Auspícios, Rapidez, Presença", "Artistas e mecenas, obcecados pela beleza.", "Diante de algo realmente belo: Autocontrole (dif. 6) ou fica fascinado pela cena.", 76],
  ["Tremere", "Feiticeiros", "Auspícios, Dominação, Taumaturgia", "Magos do sangue, com a hierarquia mais rígida dos clãs.", "Um passo de Laço de Sangue com os anciões do clã.", 78],
  ["Ventrue", "Sangue Azul", "Dominação, Fortitude, Presença", "Aristocratas que comandam a Camarilla.", "Só se alimenta de um tipo de mortal.", 80],
  ["Lasombra", "Guardiões", "Dominação, Tenebrosidade, Potência", "Senhores das sombras e líderes do Sabá.", "Sem reflexo em espelhos e câmeras; o sol fere mais.", 84],
  ["Tzimisce", "Demônios", "Animalismo, Auspícios, Vicissitude", "Moldam a carne como argila. Territoriais e eruditos.", "Precisa dormir com dois punhados de terra importante da vida mortal; sem isso, as paradas caem pela metade.", 86],
  ["Assamitas", "Assassinos", "Rapidez, Ofuscação, Quietus", "Assassinos de aluguel com código próprio.", "Vicia-se fácil no sangue de outros vampiros.", 90],
  ["Seguidores de Set", "Serpentes", "Ofuscação, Presença, Serpentis", "Corruptores, devotos de um deus antigo.", "A luz forte enfraquece e o sol fere mais.", 92],
  ["Giovanni", "Necromantes", "Dominação, Necromancia, Potência", "Família de mercadores que negocia com os mortos.", "O Beijo causa o dobro de dano ao mortal.", 94],
  ["Ravnos", "Enganadores", "Animalismo, Quimerismo, Fortitude", "Andarilhos ilusionistas e trapaceiros.", "Têm um vício (mentir, roubar...) a que custam a resistir.", 96],
]) GLOSSARIO[nome] = `${apelido ? apelido + ". " : ""}${texto}\nDisciplinas do clã: ${disc}.\nFraqueza: ${fraqueza} (p. ${pag})`;
GLOSSARIO["Setitas"] = GLOSSARIO["Seguidores de Set"];

/* Arquétipos (Natureza e Comportamento, p. 112-115) */
for (const [n, t] of [["Arquiteto", "quer construir algo que dure"], ["Autocrata", "quer o controle"], ["Bon Vivant", "vive pelo prazer"],
  ["Valentão", "impõe-se pela força"], ["Celebrante", "vive por uma paixão ou causa"], ["Criança", "quer ser cuidado"],
  ["Competidor", "precisa vencer"], ["Conformista", "segue um líder e evita se destacar"], ["Filantropo", "protege e ajuda os outros"],
  ["Esperto", "consegue tudo pelos outros"], ["Ranzinza", "vê o pior em tudo"], ["Excêntrico", "despreza as regras"],
  ["Diretor", "organiza e comanda"], ["Fanático", "vive por uma causa maior"], ["Galante", "precisa ser notado"],
  ["Juiz", "busca a justiça e a verdade"], ["Solitário", "prefere estar só"], ["Mártir", "sofre pelos outros"],
  ["Masoquista", "testa os próprios limites"], ["Monstro", "abraça a maldade da Besta"], ["Pedagogo", "ensina e orienta"],
  ["Penitente", "busca expiar culpas"], ["Perfeccionista", "exige o impecável"], ["Rebelde", "é contra o sistema"],
  ["Gozador", "alivia a dor com humor"], ["Malandro", "pensa primeiro em si"], ["Caçador de Emoções", "busca adrenalina"],
  ["Tradicionalista", "preserva o costume e o que já deu certo"], ["Visionário", "vê além do óbvio"], ["Sobrevivente", "supera tudo, nunca desiste"]])
  GLOSSARIO[n] = `Arquétipo: ${t}. Como Natureza, agir assim recupera Força de Vontade; como Comportamento, é a máscara que você mostra.`;

/* Disciplinas: o que fazem e o poder de cada nível. "passiva": não tem poderes com nome. */
const DISCIPLINAS = {
  "Animalismo": { p: 146, d: "Domínio sobre os animais e sobre a Besta interior.", poderes: [
    ["Sussurros Selvagens", "olhando nos olhos de um animal, você conversa com ele e pode dar ordens simples."],
    ["O Chamado", "um grito ou uivo chama os animais de um tipo que estejam por perto."],
    ["Acalmar a Besta", "amansa as emoções de um mortal ou acalma a Besta de um vampiro."],
    ["Dominar o Espírito", "olho no olho, você passa a mente para o corpo de um animal."],
    ["Expulsando a Besta", "você joga a própria Besta (o frenesi) em outra criatura."]] },
  "Auspícios": { p: 149, d: "Sentidos sobrenaturais. Também enxerga através da Ofuscação e do Quimerismo de quem tem nível menor.", poderes: [
    ["Sentidos Aguçados", "visão, audição e olfato ficam duas vezes mais fortes; luz e barulho fortes podem ofuscar."],
    ["Percepção da Aura", "você vê a aura: emoções, se a pessoa mente, se é vampiro ou se cometeu diablerie."],
    ["O Toque do Espírito", "tocando um objeto, você vê quem o usou e as emoções ligadas a ele."],
    ["Telepatia", "você ouve os pensamentos de alguém e fala dentro da mente dele."],
    ["Projeção Psíquica", "a mente sai do corpo e viaja livre pelo plano astral."]] },
  "Rapidez": { p: 153, d: "Velocidade sobrenatural.", passiva: "Gaste 1 Ponto de Sangue: no turno seguinte você ganha tantas ações físicas extras quanto o seu nível em Rapidez, sem a penalidade de ações múltiplas." },
  "Quimerismo": { p: 153, d: "Ilusões que enganam os sentidos. Auspícios pode atravessá-las.", poderes: [
    ["Ignis Fatuus", "uma ilusão pequena e parada que engana um sentido só (um cheiro, uma imagem, um som)."],
    ["Fata Morgana", "uma ilusão parada que engana todos os sentidos."],
    ["Aparição", "dá movimento a uma ilusão."],
    ["Permanência", "a ilusão continua mesmo quando você não está mais prestando atenção nela."],
    ["Cruel Realidade", "a ilusão pode ferir de verdade quem acredita nela."]] },
  "Demência": { p: 155, d: "Espalhar a loucura na mente dos outros.", poderes: [
    ["Paixão", "amplia ou embota as emoções de alguém (você não escolhe qual)."],
    ["Assombrar a Alma", "a vítima passa a ver e ouvir coisas que não existem, pelo canto dos olhos."],
    ["Olhos do Caos", "você enxerga padrões escondidos: a verdadeira natureza de alguém, mensagens no acaso."],
    ["A Voz da Loucura", "com a voz, joga quem ouve em fúria ou pânico."],
    ["Insanidade Total", "enlouquece a vítima por um tempo, com várias perturbações ao mesmo tempo."]] },
  "Dominação": { p: 156, d: "Controlar mentes pelo olhar e pela voz. Precisa olhar nos olhos; não funciona em vampiros de Geração mais baixa que a sua.", poderes: [
    ["O Comando", "uma ordem curta, de uma palavra, obedecida na hora."],
    ["Hipnotizar", "implanta uma ordem mais longa, que pode ficar guardada para depois."],
    ["Ordenar Esquecimentos", "apaga ou reescreve lembranças."],
    ["Condicionamento", "com tempo, torna alguém cada vez mais obediente e leal a você."],
    ["Possessão", "você toma o corpo de um mortal."]] },
  "Fortitude": { p: 160, d: "Resistência sobrenatural.", passiva: "Some o nível ao Vigor para absorver dano de contusão e letal, e use-o para absorver dano agravado (fogo, sol, garras), que normalmente não se absorve." },
  "Necromancia": { p: 161, d: "Magia sobre a morte e os fantasmas, dividida em trilhas. A principal é a Trilha do Sepulcro (abaixo); há também a Trilha dos Ossos e a Trilha das Cinzas.", poderes: [
    ["Visão Cadavérica", "olhando nos olhos de um morto, você vê a última coisa que ele viu."],
    ["Invocar o Espírito", "chama um fantasma (precisa do nome dele e de algo que ele tocou em vida)."],
    ["Compelir", "obriga um fantasma a obedecer."],
    ["Assombração", "prende um fantasma a um lugar ou objeto."],
    ["Tormento", "fere um fantasma."]] },
  "Ofuscação": { p: 166, d: "Esconder-se da mente dos outros. Não engana câmeras e gravações; Auspícios de nível maior enxerga através.", poderes: [
    ["Manto das Sombras", "fica oculto enquanto estiver parado, em silêncio, perto de sombra ou cobertura."],
    ["Presença Invisível", "anda sem ser visto; atacar ou chamar atenção quebra o efeito."],
    ["A Máscara das Mil Faces", "os outros veem você como outra pessoa, comum ou escolhida."],
    ["Desaparecimento do Olho da Mente", "some de vista mesmo diante de quem está olhando para você."],
    ["Cobrindo o Grupo", "oculta outras pessoas junto com você."]] },
  "Tenebrosidade": { p: 168, d: "Controle sobre as trevas, a Disciplina dos Lasombra.", poderes: [
    ["Jogo de Sombras", "estende e molda as sombras que já existem: cria trechos de escuridão ou envolve alguém para assustá-lo."],
    ["Mortalha das Trevas", "cria uma nuvem de escuridão sobrenatural que apaga a luz e abafa o som dentro dela."],
    ["Braços do Abismo", "tentáculos de sombra que agarram, apertam e prendem."],
    ["Metamorfose Sombria", "o corpo se enche de trevas e brotam tentáculos de sombra que atacam por você."],
    ["Corpo de Sombras", "vira uma sombra viva, que desliza por frestas e quase não sofre dano físico."]] },
  "Potência": { p: 170, d: "Força sobrenatural.", passiva: "Cada nível dá 1 sucesso automático em testes de Força; em briga e armas brancas, os sucessos entram no dano." },
  "Presença": { p: 170, d: "Atrair, encantar ou aterrorizar quem está por perto.", poderes: [
    ["Fascínio", "todos por perto ficam atraídos e simpáticos a você."],
    ["Olhar Aterrorizante", "você mostra a Besta: quem vê se encolhe ou foge de medo."],
    ["Transe", "alguém fica devotado a você por um tempo, como um fã apaixonado."],
    ["Convocação", "chama alguém que você já conheceu, que vem até você."],
    ["Majestade", "ninguém consegue agir contra você sem um esforço enorme."]] },
  "Metamorfose": { p: 173, d: "Mudar o corpo à maneira dos animais, a Disciplina dos Gangrel.", poderes: [
    ["Os Olhos da Besta", "olhos vermelhos que enxergam no escuro total."],
    ["Garras da Besta", "garras que causam dano agravado."],
    ["Fusão com a Terra", "afunda na terra e dorme lá, protegido do sol."],
    ["A Forma da Besta", "vira lobo ou morcego."],
    ["Forma de Névoa", "vira névoa."]] },
  "Quietus": { p: 175, d: "As artes assassinas dos Assamitas: silêncio e sangue venenoso.", poderes: [
    ["Silêncio Mortal", "abafa todo som ao seu redor."],
    ["O Toque do Escorpião", "o seu sangue vira veneno que tira o Vigor da vítima."],
    ["O Chamado de Dagon", "afoga a vítima no próprio sangue, de longe, depois de tocá-la."],
    ["A Carícia de Baal", "o seu sangue envenena uma arma, que passa a causar dano agravado."],
    ["O Gosto da Morte", "cospe sangue cáustico que causa dano agravado."]] },
  "Serpentis": { p: 176, d: "Os poderes de serpente dos Seguidores de Set.", poderes: [
    ["Os Olhos da Serpente", "olhar hipnótico de cobra que paralisa mortais."],
    ["A Língua da Serpente", "uma língua bífida e longa, que ataca e causa dano agravado."],
    ["A Pele da Víbora", "pele de escamas, resistente, e corpo flexível que passa por frestas."],
    ["A Forma da Serpente", "vira uma cobra enorme."],
    ["O Coração das Trevas", "arranca o próprio coração e o esconde: uma estaca no peito não o paralisa mais."]] },
  "Taumaturgia": { p: 178, d: "A magia do sangue dos Tremere, dividida em trilhas (e rituais, p. 182). A principal é a Trilha do Sangue (abaixo).", poderes: [
    ["Um Gosto por Sangue", "provando o sangue de alguém, sabe quanto sangue ele tem, a Geração e se cometeu diablerie."],
    ["Fúria do Sangue", "com um toque, força alguém a gastar sangue."],
    ["Potência do Sangue", "concentra o próprio sangue e baixa a sua Geração por um tempo."],
    ["Furto de Vitae", "puxa o sangue de alguém pelo ar, de longe."],
    ["Caldeirão de Sangue", "com um toque, ferve o sangue da vítima."]] },
  "Vicissitude": { p: 185, d: "Moldar carne e osso como argila, a Disciplina dos Tzimisce.", poderes: [
    ["Aspecto Maleável", "muda o próprio rosto, voz, altura e pele (mudanças pequenas)."],
    ["Moldar a Carne", "molda a carne de outra pessoa com as mãos."],
    ["Moldar os Ossos", "molda ossos: deforma, fere ou cria espinhos e armaduras de osso."],
    ["Forma Horripilante", "vira um monstro enorme, com garras e muito mais força."],
    ["Forma Sanguínea", "o corpo vira uma poça de sangue."]] },
};
/* poderes de outras trilhas (aparecem se a ficha os citar) */
const OUTROS_PODERES = {
  "Tremor": "Necromancia (Trilha dos Ossos) 1: faz um cadáver se mexer.",
  "Vassoura do Aprendiz": "Necromancia (Trilha dos Ossos) 2: anima cadáveres para tarefas simples.",
  "Hordas Trôpegas": "Necromancia (Trilha dos Ossos) 3: ergue cadáveres que lutam por você.",
  "Roubar Almas": "Necromancia (Trilha dos Ossos) 4: arranca a alma de um mortal do corpo.",
  "Possessão Demoníaca": "Necromancia (Trilha dos Ossos) 5: põe uma alma num corpo recém-morto.",
  "Visão Além da Mortalha": "Necromancia (Trilha das Cinzas) 1: vê o mundo dos mortos.",
  "Línguas Inanimadas": "Necromancia (Trilha das Cinzas) 2: fala com fantasmas.",
  "Mão Morta": "Necromancia (Trilha das Cinzas) 3: toca e afeta coisas do mundo dos mortos.",
  "Ex Nihilo": "Necromancia (Trilha das Cinzas) 4: entra fisicamente no mundo dos mortos.",
  "Domínio da Mortalha": "Necromancia (Trilha das Cinzas) 5: engrossa ou afina a barreira entre os vivos e os mortos.",
  "Invocando a Forma Simples": "Taumaturgia (Trilha da Conjuração) 1: cria objetos simples do nada, por pouco tempo.",
  "Magia do Ferreiro": "Taumaturgia (Trilha da Conjuração) 3: cria objetos complexos.",
  "Conjuração Reversa": "Taumaturgia (Trilha da Conjuração) 4: desfaz o que foi conjurado.",
  "Poder sobre a Vida": "Taumaturgia (Trilha da Conjuração) 5: cria criaturas e pessoas sem alma.",
  "Decadência": "Taumaturgia 1: faz um objeto apodrecer ou se desfazer.",
  "Dobrar a Madeira": "Taumaturgia 2: dobra, racha ou molda madeira.",
  "Toque Ácido": "Taumaturgia 3: o suor vira ácido que causa dano agravado.",
  "Atrofia": "Taumaturgia 4: murcha um braço ou perna da vítima.",
  "Tornar ao Pó": "Taumaturgia 5: envelhece a vítima depressa, até virar pó.",
};
/* "Permanência" existe em Quimerismo e na Trilha da Conjuração da Taumaturgia */
OUTROS_PODERES["Permanência"] = "Quimerismo 4: a ilusão continua sozinha.\nTaumaturgia (Trilha da Conjuração) 2: o objeto conjurado passa a ser permanente.";

const NIVEL = ["", "•", "••", "•••", "••••", "•••••"];
for (const [nome, d] of Object.entries(DISCIPLINAS)) {
  GLOSSARIO[nome] = `${d.d} (p. ${d.p})` + (d.passiva ? "\n" + d.passiva : "");
  (d.poderes || []).forEach(([poder, txt], i) => {
    if (!OUTROS_PODERES[poder]) GLOSSARIO[poder] = `${nome} ${i + 1}: ${txt}`;
  });
}
Object.assign(GLOSSARIO, OUTROS_PODERES);

/* Explicação de uma Disciplina na ficha: o que faz + os poderes que você já tem e o próximo */
function dicaDisciplina(nome, nivel) {
  const d = DISCIPLINAS[nome];
  if (!d) return "";
  if (d.passiva) return `${d.d} (p. ${d.p})\n${d.passiva}`;
  const linhas = d.poderes.map(([p, t], i) => i < nivel ? `${NIVEL[i + 1]} ${p}: ${t}` : null).filter(Boolean);
  const prox = d.poderes[nivel];
  return `${d.d} (p. ${d.p})` + (linhas.length ? "\n\nVocê tem:\n" + linhas.join("\n") : "")
    + (prox ? `\n\nPróximo nível: ${prox[0]}.` : "");
}

/* Termos marcados na narração. Começa com maiúscula: só casa com maiúscula ("Besta", não "besta").
   Em minúscula: casa de qualquer jeito. O valor é a chave no GLOSSARIO. */
const TERMOS = {
  "Membros": "Membros", "Membro": "Membros", "Cainita": "Cainita", "Cainitas": "Cainita", "Besta": "Besta",
  "Máscara": "Máscara", "frenesi": "Frenesi", "Rötschreck": "Rötschreck", "Abraço": "Abraço", "Beijo": "Beijo",
  "Príncipe": "Príncipe", "Elísio": "Elísio", "laço de sangue": "Laço de Sangue", "diablerie": "Diablerie",
  "carniçal": "Carniçal", "carniçais": "Carniçal", "torpor": "Torpor", "morte final": "Morte Final", "vitae": "Vitae",
  "Gehenna": "Gehenna", "refúgio": "Refúgio",
  "pontos de sangue": "Pontos de Sangue", "ponto de sangue": "Pontos de Sangue", "força de vontade": "Força de Vontade",
  "Humanidade": "Humanidade", "Vitalidade": "Vitalidade", "Geração": "Geração",
  "sucesso automático": "Sucesso automático", "falha crítica": "Falha crítica", "dificuldade": "Dificuldade",
  "especialização": "Especialização", "contusão": "Contusão", "dano letal": "Dano letal", "agravado": "Agravado",
  "iniciativa": "Iniciativa", "absorção": "Absorção",
  "Consciência": "Consciência", "Autocontrole": "Autocontrole", "Coragem": "Coragem",
  "Rebanho": "Rebanho", "Contatos": "Contatos", "Aliados": "Aliados", "Mentor": "Mentor", "Recursos": "Recursos",
  "Influência": "Influência", "Status": "Status", "Lacaios": "Lacaios",
  "Camarilla": "Camarilla", "Sabá": "Sabá", "Anarquistas": "Anarquistas", "Caitiff": "Caitiff",
  "Setitas": "Seguidores de Set",
};
for (const k of Object.keys(DISCIPLINAS)) TERMOS[k] = k;
for (const d of Object.values(DISCIPLINAS)) for (const [p] of d.poderes || []) if (p.length > 6) TERMOS[p] = p;
for (const k of ["Brujah", "Gangrel", "Malkavianos", "Nosferatu", "Toreador", "Tremere", "Ventrue", "Lasombra",
  "Tzimisce", "Assamitas", "Seguidores de Set", "Giovanni", "Ravnos"]) TERMOS[k] = k;

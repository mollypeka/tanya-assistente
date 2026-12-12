"use strict";
// Todo texto do banco entra com textContent/append: nunca é interpretado como HTML.
const $ = (id) => document.getElementById(id);
const CATEGORIAS = ["fato_usuario", "preferencia", "assunto", "projeto", "ensinamento",
  "correcao", "objetivo", "conhecimento", "contexto"];
const ESTADOS = ["ativa", "desatualizada", "arquivada"];
let token = sessionStorage.getItem("token") || "";
let abaAtual = "Visão geral";

function el(tag, props = {}, ...filhos) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...filhos.filter((f) => f !== null && f !== undefined));
  return e;
}
const botao = (texto, acao, classe = "") =>
  el("button", { type: "button", textContent: texto, className: classe, onclick: () => tentar(acao) });
const data = (s) => (s ? new Date(s).toLocaleString("pt-BR") : "");
const avisar = (texto) => { $("aviso").textContent = texto; };
const opcoes = (lista, atual, vazio) => {
  const s = el("select");
  if (vazio) s.append(el("option", { value: "", textContent: vazio }));
  s.append(...lista.map((v) => el("option", { value: v, textContent: v })));
  s.value = atual || "";
  return s;
};

async function api(caminho, corpo) {
  const cab = token ? { Authorization: "Bearer " + token } : {};
  if (corpo !== undefined) cab["Content-Type"] = "application/json";
  const r = await fetch(caminho, {
    method: corpo === undefined ? "GET" : "POST", headers: cab,
    body: corpo === undefined ? undefined : JSON.stringify(corpo),
  });
  const dados = await r.json().catch(() => ({ erro: "Resposta inválida." }));
  if (r.status === 401 && caminho !== "/entrar") { encerrar(); }
  if (!r.ok) throw new Error(dados.erro || "Falhou.");
  return dados;
}

async function tentar(acao) {
  try { avisar(""); await acao(); } catch (e) { avisar(e.message); }
}

function encerrar() {
  token = "";
  sessionStorage.removeItem("token");
  $("conteudo").replaceChildren();
  $("abas").hidden = $("sair").hidden = true;
  $("entrada").hidden = false;
}

function item(texto, meta, ...acoes) {
  return el("div", { className: "item" }, el("div", { textContent: texto }),
    meta ? el("div", { className: "meta", textContent: meta }) : null,
    acoes.length ? el("div", { className: "acoes" }, ...acoes) : null);
}

const apagarBotao = (tipo, id) => botao("Apagar", async () => {
  if (!confirm("Apagar de vez? Não dá para desfazer.")) return;
  await api("/api/apagar", { tipo, id });
  await mostrar();
}, "perigo");

const decidirBotoes = (rota, id, sim, nao) => [sim, nao].map((texto, i) => botao(texto, async () => {
  await api(rota, { id, aceitar: i === 0 });
  await mostrar();
}));

async function lista(tipo, desenhar) {
  const linhas = await api("/api/lista?tipo=" + tipo);
  return linhas.length ? linhas.map(desenhar) : [el("p", { className: "meta", textContent: "Nada registrado." })];
}

const ROTULOS = {
  memorias: "Memórias", conhecimentos: "Conhecimentos", experiencias: "Experiências",
  documentos: "Documentos", preferencias: "Preferências", reflexoes: "Reflexões",
  conversas: "Conversas", mensagens: "Mensagens", correcoes_pendentes: "Correções a decidir",
  sugestoes_pendentes: "Sugestões a decidir",
};

function memoria(m) {
  const caixa = item(m.conteudo,
    `${m.categoria} · ${m.estado} · importância ${m.importancia} · confiança ${Math.round(m.confianca * 100)}% · ${m.origem} · ${data(m.atualizada_em)}`);
  const editar = () => {
    const texto = el("textarea", { value: m.conteudo });
    const cat = opcoes(CATEGORIAS, m.categoria);
    const est = opcoes(ESTADOS, m.estado);
    const imp = opcoes(["1", "2", "3", "4", "5"], String(m.importancia));
    caixa.replaceChildren(texto, el("div", { className: "acoes" }, cat, est, imp,
      botao("Salvar", async () => {
        await api("/api/memoria", { id: m.id, conteudo: texto.value, categoria: cat.value,
          estado: est.value, importancia: Number(imp.value) });
        await mostrar();
      }), botao("Cancelar", mostrar)));
  };
  caixa.append(el("div", { className: "acoes" }, botao("Editar", editar), apagarBotao("memorias", m.id)));
  return caixa;
}

const filtro = { texto: "", categoria: "", estado: "ativa" };

const ABAS = {
  async "Visão geral"() {
    const r = await api("/api/resumo");
    return [
      el("div", { className: "cartoes" }, ...Object.entries(r.contagens).map(([k, n]) =>
        el("div", { className: "cartao" }, el("strong", { textContent: n }), ROTULOS[k]))),
      el("h2", { textContent: "Pedidos pagos nas últimas 24 horas" }),
      ...Object.entries(r.uso_24h).map(([s, u]) => item(`${s}: ${u.usado} de ${u.limite}`)),
    ];
  },
  async "Memórias"() {
    const texto = el("input", { type: "search", placeholder: "Pesquisar", value: filtro.texto });
    const cat = opcoes(CATEGORIAS, filtro.categoria, "todas as categorias");
    const est = opcoes(ESTADOS, filtro.estado, "todos os estados");
    const busca = el("form", { className: "linha" }, texto, cat, est, el("button", { textContent: "Buscar" }));
    busca.onsubmit = (ev) => {
      ev.preventDefault();
      Object.assign(filtro, { texto: texto.value, categoria: cat.value, estado: est.value });
      tentar(mostrar);
    };
    const linhas = await api("/api/memorias?" + new URLSearchParams(filtro));
    return [busca, ...(linhas.length ? linhas.map(memoria)
      : [el("p", { className: "meta", textContent: "Nenhuma memória encontrada." })])];
  },
  async "Conhecimento"() {
    const texto = el("textarea", { placeholder: "Ensine algo. Nada é guardado antes de você aprovar." });
    return [texto, botao("Organizar para revisão", async () => {
      avisar("Organizando...");
      await api("/api/ensinar", { texto: texto.value });
      avisar("");
      await mostrar();
    }),
    el("h2", { textContent: "Aguardando sua aprovação" }),
    ...await lista("ensinos", (e) => item(
      (e.proposta.itens || []).map((i) => "• " + (i.titulo ? i.titulo + ": " : "") + i.conteudo).join("\n")
      + ((e.proposta.duvidas || []).length ? "\n\nDúvidas: " + e.proposta.duvidas.join("; ") : ""),
      data(e.criado_em), ...decidirBotoes("/api/ensino", e.id, "Aprovar", "Descartar"))),
    el("h2", { textContent: "Guardado" }),
    ...await lista("conhecimentos", (c) => item(c.titulo + "\n" + c.conteudo,
      `${c.categoria} · fonte: ${c.fonte} · ${data(c.criada_em)}`, apagarBotao("conhecimentos", c.id)))];
  },
  async "Experiências"() {
    return lista("experiencias", (x) => item(x.resumo,
      `${x.tipo} · ${data(x.ocorrida_em)}${x.projetos.length ? " · " + x.projetos.join(", ") : ""}`,
      apagarBotao("experiencias", x.id)));
  },
  async "Aprendizado"() {
    return [el("h2", { textContent: "Correções" }),
    ...await lista("correcoes", (c) => item(
      `Antes: ${c.antes || "(sem registro anterior)"}\nAgora: ${c.proposta}`,
      `${c.estado} · ${data(c.criada_em)}`,
      ...(c.estado === "pendente" ? decidirBotoes("/api/correcao", c.id, "Vale a nova", "Manter") : []))),
    el("h2", { textContent: "Preferências" }),
    ...await lista("preferencias", (p) => item(`${p.chave}: ${p.valor}`, data(p.atualizada_em),
      apagarBotao("preferencias", p.id)))];
  },
  async "Reflexões"() {
    return [botao("Rodar manutenção agora", async () => {
      await api("/api/manutencao", {});
      await mostrar();
    }),
    el("h2", { textContent: "Sugestões (nada muda sem você aceitar)" }),
    ...await lista("recomendacoes", (r) => item(r.detalhe, r.tipo,
      ...decidirBotoes("/api/recomendacao", r.id, "Aceitar", "Ignorar"))),
    el("h2", { textContent: "Reflexões" }),
    ...await lista("reflexoes", (r) => item(r.conteudo, `${r.origem} · ${data(r.criada_em)}`,
      apagarBotao("reflexoes", r.id))),
    el("h2", { textContent: "Execuções" }),
    ...await lista("execucoes", (x) => item(x.erro ? "Falhou: " + x.erro : JSON.stringify(x.resultado),
      `${x.tarefa} · ${data(x.iniciada_em)}`))];
  },
  async "Documentos"() {
    const arquivo = el("input", { type: "file", accept: ".pdf,.txt,.md,.docx,.csv" });
    return [el("div", { className: "linha" }, arquivo, botao("Enviar", async () => {
      const f = arquivo.files[0];
      if (!f) throw new Error("Escolha um arquivo.");
      if (f.size > 20 * 1024 * 1024) throw new Error("Arquivo maior que 20 MB.");
      const base64 = await new Promise((ok, erro) => {
        const l = new FileReader();
        l.onload = () => ok(l.result.split(",")[1] || "");
        l.onerror = () => erro(new Error("Não consegui ler o arquivo."));
        l.readAsDataURL(f);
      });
      const r = await api("/api/documento", { nome: f.name, base64 });
      await mostrar();
      avisar(r.novo ? "Documento guardado." : "Esse conteúdo já estava guardado.");
    })),
    ...await lista("documentos", (d) => item(d.nome, `${d.tipo} · ${d.estado} · ${data(d.criado_em)}`,
      apagarBotao("documentos", d.id)))];
  },
  async "Configurações"() {
    const { valores, modelos, modelo_do_servidor } = await api("/api/config");
    const rotulos = {
      aprendizado_automatico: "Aprender sozinha com o que eu digo",
      guardar_memorias: "Guardar as conversas (desligado: não são gravadas nem viram aprendizado)",
      manutencao_ativa: "Manutenção periódica", reflexao_ativa: "Reflexão sobre as conversas",
      intervalo_horas: "Revisar a cada quantas horas",
      limite_conversa_dia: "Respostas por dia", limite_claude_dia: "Pedidos ao Claude em segundo plano por dia",
      limite_voyage_dia: "Pedidos à Voyage por dia", modelo_conversa: "Modelo das respostas",
    };
    const campos = Object.entries(rotulos).map(([nome, rotulo]) => {
      const v = valores[nome];
      const entrada = nome === "modelo_conversa" ? opcoes(modelos, v, `do servidor (${modelo_do_servidor})`)
        : typeof v === "boolean" ? el("input", { type: "checkbox", checked: v })
          : el("input", { type: "number", value: v, min: 0 });
      entrada.onchange = () => tentar(async () => {
        const novo = entrada.type === "checkbox" ? entrada.checked
          : entrada.type === "number" ? Number(entrada.value) : entrada.value;
        await api("/api/config", { [nome]: novo });
        avisar("Salvo.");
      });
      return el("label", { className: "linha" }, entrada, rotulo);
    });
    const senha = el("input", { type: "password", placeholder: "Sua senha", autocomplete: "current-password" });
    const apagarTudo = (rota, pergunta, depois) => botao(pergunta, async () => {
      if (!confirm(pergunta + "? Não dá para desfazer.")) return;
      await api(rota, { senha: senha.value });
      await depois();
    }, "perigo");
    const atividade = await lista("auditoria", (a) => item(a.acao.replaceAll("_", " "), `${data(a.criado_em)} · ${a.ip || ""}`));
    return [...campos,
    el("h2", { textContent: "Seus dados" }),
    botao("Exportar tudo (JSON)", async () => {
      const blob = new Blob([JSON.stringify(await api("/api/exportar"), null, 2)], { type: "application/json" });
      const a = el("a", { href: URL.createObjectURL(blob), download: "cerebro.json" });
      a.click();
      URL.revokeObjectURL(a.href);
    }),
    el("h2", { textContent: "Apagar" }),
    el("div", { className: "linha" }, senha,
      apagarTudo("/api/apagar-dados", "Apagar todos os meus dados", async () => { await mostrar(); avisar("Dados apagados."); }),
      apagarTudo("/api/apagar-conta", "Apagar minha conta", async () => { encerrar(); avisar("Conta apagada."); })),
    el("h2", { textContent: "Atividade da conta" }), ...atividade];
  },
};

async function mostrar() {
  const aba = abaAtual;
  const partes = await ABAS[aba]();
  if (aba !== abaAtual || !token) return; // a pessoa já trocou de aba
  $("conteudo").replaceChildren(...partes);
  for (const b of $("abas").children) b.toggleAttribute("aria-current", b.textContent === aba);
}

async function abrir() {
  $("entrada").hidden = true;
  $("abas").hidden = $("sair").hidden = false;
  $("abas").replaceChildren(...Object.keys(ABAS).map((nome) =>
    botao(nome, async () => { abaAtual = nome; await mostrar(); })));
  await mostrar();
}

$("entrada").onsubmit = (ev) => {
  ev.preventDefault();
  const f = ev.target;
  tentar(async () => {
    token = (await api("/entrar", { nome: f.nome.value, senha: f.senha.value })).token;
    sessionStorage.setItem("token", token);
    f.reset();
    await abrir();
  });
};
$("sair").onclick = () => tentar(async () => { try { await api("/sair", {}); } finally { encerrar(); } });

if (token) tentar(abrir); else encerrar();

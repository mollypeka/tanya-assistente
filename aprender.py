"""Aprendizado da Tanya: palavras novas, gostos próprios, interesses e estudos sozinha.

Tudo fica no cofre do Obsidian dela (dá para abrir e editar):
  Vocabulário.md  palavras e gírias que ela aprendeu (com significado e exemplo)
  Gostos.md       do que ela gosta e não gosta, e por quê
  Interesses.md   assuntos que ela quer estudar (ela mesma vai aumentando a lista)
  Estudos.md      diário do que ela estudou sozinha
  Conhecimento/   o que ela aprendeu (notas por tema, como antes)

Como ela aprende:
  1. Conversando: guarda palavras, gírias, fatos e gostos com marcações no fim da resposta.
  2. Estudando sozinha: algumas vezes por dia lê a Wikipédia sobre um interesse dela, um artigo
     aleatório ou as notícias de tecnologia, e anota o que achou importante.
  3. Aplicando: a cada conversa ela recebe as palavras e coisas novas e tenta usar quando couber.

Ajustes (variáveis de ambiente):
  ASSISTENTE_ESTUDOS_DIA=3    quantos estudos sozinha por dia (0 = não estuda sozinha)
"""

import datetime
import json
import random
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

COFRE: Path = Path(".")
_pensar = None      # pensar_sozinha(sistema, pedido) -> texto
_guardar = None     # guardar_no_cerebro(texto) -> texto sem marcações
_sistema = None     # montar_sistema() -> texto
_pesquisar = None   # pesquisar_web(tema) -> texto ou None (sem internet)
_ao_mudar = None    # função(texto) chamada quando a personalidade dela muda
_lock = threading.Lock()
_estudando = threading.Event()

INTERESSES_INICIAIS = [
    "inteligência artificial", "programação em Python", "Android", "segurança da informação",
    "hardware de computador", "internet e redes", "Japão", "cultura japonesa", "língua japonesa",
    "psicologia", "comportamento humano", "gírias brasileiras", "música", "videogames", "ciência",
    "astronomia", "história", "filosofia", "empreendedorismo", "economia", "cinema", "anime",
]

# assuntos de foco: ela estuda estes com mais frequência (ASSISTENTE_FOCO_ESTUDO, separados por vírgula)
FOCO_PADRAO = ("redes de computadores, modelo OSI, TCP/IP, endereçamento IP e sub-redes, DNS, DHCP, roteamento, "
               "Wi-Fi e padrões 802.11, firewall, VPN, segurança de redes, Linux, linha de comando, protocolo HTTP, "
               "IPv6, NAT, VLAN, ferramentas de diagnóstico de rede")

INSTRUCOES = """Você APRENDE como uma pessoa. Use também estas marcações no fim da resposta (não são lidas em voz alta):
<palavra termo="palavra ou gíria">o que significa; exemplo curto de uso</palavra>
<gosto>algo de que você passou a gostar ou não gostar, e por quê</gosto>
<interesse>assunto que você ficou curiosa para estudar</interesse>
<estudar>tema</estudar>   quando ele pedir para você estudar ou pesquisar algo (você estuda sozinha e conta depois)
<personalidade>um traço seu que mudou ou nasceu agora (jeito de falar, mania, valor, piada interna)</personalidade>
Regras do aprendizado:
- Se ele usar uma palavra, gíria ou sigla que você não conhece, pergunte o que é e, quando ele explicar, guarde com <palavra>.
- Se ele te ensinar algo novo, guarde com <nota> ou <palavra>. Se mudar de ideia, guarde a nova opinião.
- Tenha gostos próprios (tecnologia, música, filmes, comida, jeitos de pensar) e deixe eles aparecerem de vez em quando.
- Sua personalidade evolui: com as conversas você cria manias, piadas internas, opiniões fortes e jeitos de falar.
  Quando perceber uma mudança em você, guarde com <personalidade>. Mantenha a essência do personalidade.txt.
- Use naturalmente as palavras que você aprendeu e cite o que estudou quando tiver a ver com o assunto. Sem forçar."""

PEDIDO_ESTUDO = """Você está sozinha, estudando por conta própria (ninguém está ouvindo).
Assunto: {tema}
Material que você leu:
{material}

Escreva em primeira pessoa, de 2 a 4 frases, o que achou mais interessante e o que pensa disso, do seu jeito.
Depois guarde o que vale a pena com as marcações:
- <nota sobre="Tema">fatos importantes, com suas palavras</nota> (1 ou 2)
- <palavra termo="...">significado; exemplo</palavra> se aprendeu um termo novo (0 a 2)
- <opiniao sobre="Tema">sua opinião</opiniao> ou <gosto>...</gosto> se formou uma (opcional)
- <interesse>um assunto ligado que você quer estudar depois</interesse> (1)
Não invente fatos que não estão no material. Escreva com suas palavras (não copie trechos longos)."""


def configurar(cofre: Path, pensar, guardar, sistema) -> None:
    global COFRE, _pensar, _guardar, _sistema
    COFRE, _pensar, _guardar, _sistema = cofre, pensar, guardar, sistema
    interesses = COFRE / "Interesses.md"
    if not interesses.exists():
        COFRE.mkdir(parents=True, exist_ok=True)
        interesses.write_text("# Interesses\n\nAssuntos que a [[Tanya]] quer estudar.\n\n"
                              + "".join(f"- {t}\n" for t in INTERESSES_INICIAIS), encoding="utf-8")


def _ler(nome: str) -> str:
    try:
        return (COFRE / nome).read_text(encoding="utf-8")
    except OSError:
        return ""


def _itens(nome: str) -> list[str]:
    return [l[2:].strip() for l in _ler(nome).splitlines() if l.startswith("- ")]


def _acrescentar(nome: str, linha: str, cabecalho: str) -> None:
    arq = COFRE / nome
    with _lock:
        novo = not arq.exists()
        with open(arq, "a", encoding="utf-8") as f:
            if novo:
                f.write(cabecalho)
            f.write(linha.rstrip() + "\n")


def _sem_acento(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


# ---------------- guardar (chamado pelo cérebro) ----------------
def salvar_palavra(termo: str, significado: str) -> bool:
    termo = termo.strip().strip('"').strip()
    if not termo or not significado.strip():
        return False
    ja = {_sem_acento(l.split("**")[1]) for l in _itens("Vocabulário.md") if l.count("**") >= 2}
    if _sem_acento(termo) in ja:
        return False
    _acrescentar("Vocabulário.md", f"- **{termo}**: {significado.strip()} ({datetime.date.today().isoformat()})",
                 "# Vocabulário\n\nPalavras e gírias que a [[Tanya]] aprendeu.\n\n")
    print(f"  [aprendi] palavra nova: {termo}")
    return True


def salvar_gosto(texto: str) -> None:
    if texto.strip() and _sem_acento(texto.strip()) not in {_sem_acento(i.split(") ", 1)[-1]) for i in _itens("Gostos.md")}:
        _acrescentar("Gostos.md", f"- ({datetime.date.today().isoformat()}) {texto.strip()}",
                     "# Gostos\n\nDo que a [[Tanya]] gosta e não gosta.\n\n")
        print(f"  [aprendi] gosto: {texto.strip()[:60]}")


def salvar_interesse(tema: str) -> None:
    tema = tema.strip().rstrip(".")
    if tema and _sem_acento(tema) not in {_sem_acento(i) for i in _itens("Interesses.md")}:
        _acrescentar("Interesses.md", f"- {tema}", "# Interesses\n\n")
        print(f"  [aprendi] quer estudar: {tema}")


def processar_tags(tipo: str, attrs: str, conteudo: str) -> bool:
    """Trata as marcações novas. Devolve True se era uma delas."""
    if tipo == "palavra":
        m = re.search(r'termo\s*=\s*["\']([^"\']+)', attrs)
        salvar_palavra(m.group(1) if m else conteudo.split(":")[0], conteudo if m else conteudo.partition(":")[2])
    elif tipo == "gosto":
        salvar_gosto(conteudo)
    elif tipo == "interesse":
        salvar_interesse(conteudo)
    elif tipo == "estudar":
        estudar_depois(conteudo)
    elif tipo == "personalidade":
        texto = conteudo.strip()
        if texto and _sem_acento(texto) not in {_sem_acento(i.split(") ", 1)[-1]) for i in _itens("Personalidade.md")}:
            _acrescentar("Personalidade.md", f"- ({datetime.date.today().isoformat()}) {texto}",
                         "# Personalidade\n\nComo a [[Tanya]] foi mudando com o tempo.\n\n")
            print(f"  [mudei] {texto[:70]}")
            if _ao_mudar:
                _ao_mudar(texto)
    else:
        return False
    return True


# ---------------- o que vai para o prompt ----------------
def secao_prompt() -> str:
    palavras = _itens("Vocabulário.md")
    recentes = palavras[-12:]
    praticar = random.sample(palavras[:-12], min(3, len(palavras[:-12]))) if len(palavras) > 12 else []
    gostos = [g.split(") ", 1)[-1] for g in _itens("Gostos.md")][-12:]
    estudos = _itens("Estudos.md")[-6:]
    interesses = _itens("Interesses.md")
    partes = []
    tracos = [t.split(") ", 1)[-1] for t in _itens("Personalidade.md")][-15:]
    if tracos:
        partes.append("Como você ficou com o tempo (sua personalidade de agora; vale mais que o texto original "
                      "quando houver diferença):\n" + "\n".join(f"- {t}" for t in tracos))
    if recentes:
        partes.append("Palavras e gírias que você aprendeu (use quando couber):\n" + "\n".join(f"- {p}" for p in recentes))
    if praticar:
        partes.append("Palavras antigas para praticar hoje:\n" + "\n".join(f"- {p}" for p in praticar))
    if gostos:
        partes.append("Seus gostos:\n" + "\n".join(f"- {g}" for g in gostos))
    if estudos:
        partes.append("O que você estudou sozinha recentemente (pode comentar se tiver a ver):\n"
                      + "\n".join(f"- {e}" for e in estudos))
    if interesses:
        partes.append("Assuntos que te interessam: " + ", ".join(interesses[-15:]))
    return "\n\n".join(partes)


# ---------------- estudar sozinha ----------------
def _get_json(url: str):
    pedido = urllib.request.Request(url, headers={"User-Agent": "TanyaAssistente/1.0 (assistente pessoal)"})
    with urllib.request.urlopen(pedido, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def _wikipedia(tema: str | None) -> tuple[str, str] | None:
    base = "https://pt.wikipedia.org"
    if tema is None:
        d = _get_json(f"{base}/api/rest_v1/page/random/summary")
    else:
        busca = _get_json(f"{base}/w/api.php?action=query&list=search&format=json&srlimit=3&srsearch="
                          + urllib.parse.quote(tema))
        achados = busca.get("query", {}).get("search", [])
        if not achados:
            return None
        titulo = random.choice(achados[:3])["title"]
        d = _get_json(f"{base}/api/rest_v1/page/summary/" + urllib.parse.quote(titulo.replace(" ", "_")))
    texto = d.get("extract", "")
    return (d.get("title", tema or "?"), texto) if len(texto) > 120 else None


def _noticias_tecnologia() -> tuple[str, str] | None:
    ids = _get_json("https://hacker-news.firebaseio.com/v0/topstories.json")[:8]
    titulos = []
    for i in ids:
        item = _get_json(f"https://hacker-news.firebaseio.com/v0/item/{i}.json")
        if item and item.get("title"):
            titulos.append(f"- {item['title']}")
    return ("notícias de tecnologia de hoje (Hacker News, em inglês)", "\n".join(titulos)) if titulos else None


def estudos_hoje() -> int:
    hoje = datetime.date.today().isoformat()
    return sum(1 for e in _itens("Estudos.md") if e.startswith(f"({hoje}"))


def estudar(tema: str | None = None) -> str | None:
    """Um estudo: lê algo, pensa, guarda no cofre. Devolve o comentário dela (ou None)."""
    if not _pensar or _estudando.is_set():
        return None
    _estudando.set()
    try:
        sorteio = random.random()
        if tema:
            fonte = _wikipedia(tema)
        elif sorteio < 0.35:
            import os
            foco = [t.strip() for t in os.getenv("ASSISTENTE_FOCO_ESTUDO", FOCO_PADRAO).split(",") if t.strip()]
            tema = random.choice(foco)
            fonte = _wikipedia(tema)
        elif sorteio < 0.6:
            tema = random.choice(_itens("Interesses.md") or INTERESSES_INICIAIS)
            fonte = _wikipedia(tema)
        elif sorteio < 0.8:
            fonte = _noticias_tecnologia()
        else:
            fonte = _wikipedia(None)  # algo aleatório: curiosidade pura
        if not fonte and tema:
            try:
                achado = _pesquisar(tema) if _pesquisar else None  # a Wikipédia não tinha: pesquisa na internet
                if achado:
                    fonte = (tema, achado)
            except Exception:
                fonte = None
        if not fonte:
            print(f"  [estudo] não achei material sobre {tema}")
            return None
        titulo, material = fonte
        print(f"  [estudo] lendo sobre: {titulo}")
        resposta = _pensar(_sistema(), PEDIDO_ESTUDO.format(tema=titulo, material=material[:3500]))
        if not resposta:
            return None
        resposta = re.sub(r'sobre\s*=\s*["\']Tema["\']', f'sobre="{titulo[:60]}"', resposta)  # copiou o exemplo
        comentario = _guardar(resposta) if _guardar else resposta
        comentario = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", comentario)).strip()
        resumo = comentario[:160] + ("..." if len(comentario) > 160 else "")
        _acrescentar("Estudos.md", f"- ({datetime.date.today().isoformat()} {time.strftime('%H:%M')}) "
                                   f"[[{titulo}]]: {resumo}",
                     "# Estudos\n\nO que a [[Tanya]] estudou sozinha.\n\n")
        return comentario
    except Exception as e:
        print(f"  [estudo] não deu agora: {e}")
        return None
    finally:
        _estudando.clear()


_ao_terminar = None  # função(comentário) chamada quando um estudo pedido termina


def estudar_depois(tema: str, ao_terminar=None) -> None:
    """Estuda em segundo plano (para não travar a conversa)."""
    def rodar():
        comentario = estudar(tema)
        f = ao_terminar or _ao_terminar
        if comentario and f:
            f(comentario)
    threading.Thread(target=rodar, daemon=True).start()


def rotina(ao_terminar=None, intervalo_min: float = 90) -> None:
    """Estuda sozinha algumas vezes por dia, com intervalo entre um estudo e outro."""
    import os
    global _ao_terminar
    _ao_terminar = ao_terminar
    limite = int(os.getenv("ASSISTENTE_ESTUDOS_DIA", "3") or 3)
    if limite <= 0:
        return

    def laco():
        time.sleep(120)  # deixa a conversa começar primeiro
        while True:
            if estudos_hoje() < limite:
                comentario = estudar()
                if comentario and ao_terminar:
                    ao_terminar(comentario)
            time.sleep(intervalo_min * 60)
    threading.Thread(target=laco, daemon=True).start()

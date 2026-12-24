"""
Assistente de voz feminina estilo "Jarvis".

- Cérebro: Gemini (Google, grátis) e/ou OpenRouter (modelos grátis); senão Claude (Anthropic, pago).
  Se um falhar, ela tenta o próximo. A memória fica num cofre do Obsidian.
- Ouvido: reconhecimento de voz do Google (na nuvem).
- Voz: Microsoft Edge Neural TTS, voz feminina pt-BR (na nuvem, grátis).
- Memória: aprende fatos sobre você e guarda em memoria.json.

Uso no PC:
    python assistente.py           -> modo voz (fale o nome dela para chamar)
    python assistente.py --texto   -> modo digitado (sem microfone)

Uso no celular Android (Termux + app Termux:API):
    python assistente.py           -> aperte Enter e fale
    python assistente.py --continuo -> mãos livres (fale o nome dela para chamar)
    python assistente.py --texto   -> modo digitado
"""

import asyncio
import datetime
import json
import os
import queue
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import acoes
import atalhos as atalhos_mod
import controle
import memoria_tarefa
import ponte_chat
import nuvem
import aprender as aprendizado  # (o nome aprender já é uma função daqui)
import avatar as avatar_mod
import microfone
import sentidos
import voz

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

# ------------------------------ CONFIGURAÇÃO ------------------------------
NOME = os.getenv("ASSISTENTE_NOME", "Tanya Degurechaff")
VERSAO = "2026.12.15-ouvido"
# palavras que a chamam (o reconhecimento de voz às vezes escreve "Tânia")
CHAMADAS = [p.strip().lower() for p in os.getenv("ASSISTENTE_CHAMADA", "tanya,tânia,tania,tânya,tanja,tanha,degurechaff").split(",")]

# Voz expressiva (OpenAI). Usada se a variável OPENAI_API_KEY existir.
VOZ_OPENAI = os.getenv("ASSISTENTE_VOZ_OPENAI", "marin")  # femininas: marin, coral, nova, shimmer, sage
VOZ_OPENAI_MODELO = os.getenv("ASSISTENTE_VOZ_MODELO", "gpt-4o-mini-tts-2025-12-15")
TOM_DE_VOZ = os.getenv("ASSISTENTE_TOM", (
    "Fale em português do Brasil, com sotaque brasileiro natural. "
    "Voz de uma garota de 16 anos, esperta e debochada: tom seco e irônico, natural, "
    "com um pouco de tédio fingido e orgulho. Nunca soe militar, fofa nem infantil."
))
# Voz grátis (Microsoft Edge). Estilos de garota jovem: teste com  tanya --testar-voz
ESTILOS_VOZ = {
    #     voz                               tom      velocidade
    "1": ("pt-BR-ThalitaMultilingualNeural", "+20Hz", "+5%"),
    "2": ("pt-BR-ThalitaMultilingualNeural", "+40Hz", "+8%"),
    "3": ("pt-BR-FranciscaNeural", "+35Hz", "+5%"),
    "4": ("pt-BR-FranciscaNeural", "+60Hz", "+10%"),
    "5": ("pt-BR-ThalitaMultilingualNeural", "+60Hz", "+12%"),
}
ESTILO_VOZ = os.getenv("ASSISTENTE_ESTILO_VOZ", "2")
# Estilo "6" = voz Dora (Kokoro, código aberto, roda no aparelho). Instale com instalar-dora.sh
USAR_DORA = ESTILO_VOZ == "6"
DORA_VELOCIDADE = float(os.getenv("ASSISTENTE_DORA_VELOCIDADE", "1.05"))
VOZ, TOM_HZ, VELOCIDADE = ESTILOS_VOZ.get(ESTILO_VOZ, ESTILOS_VOZ["2"])
VOZ = os.getenv("ASSISTENTE_VOZ", VOZ)
MODELO = os.getenv("ASSISTENTE_MODELO", "claude-opus-5-5")
SEGUNDOS_CONVERSA = 40      # depois de chamar, ela escuta sem precisar do nome por X segundos
MAX_MENSAGENS = 60          # depois disso a conversa recomeça (a memória permanente continua)

NO_CELULAR = "com.termux" in os.environ.get("PREFIX", "")  # rodando no Termux (Android)

PASTA = Path(__file__).resolve().parent
ARQ_MEMORIA = PASTA / "memoria.json"
ARQ_PERSONALIDADE = PASTA / "personalidade.txt"  # edite este arquivo para mudar o jeito dela
DORA_PASTA = PASTA / "dora"


# ------------------------------ CÉREBRO NO SERVIDOR (opcional) ------------------------------
# Com TANYA_CEREBRO_URL definida, quem pensa e lembra é o servidor do cérebro (CEREBRO.md).
# Sem ela, tudo funciona como antes, com o cofre do Obsidian.
ARQ_TOKEN = PASTA / ".cerebro-token"
_conversa_id = None


def url_cerebro() -> str:
    return os.getenv("TANYA_CEREBRO_URL", "").strip().rstrip("/")


def _chamar_cerebro(caminho: str, corpo: dict, token: str = "") -> dict:
    import urllib.parse
    import urllib.request

    url = url_cerebro()
    partes = urllib.parse.urlsplit(url)
    local = partes.hostname in ("127.0.0.1", "localhost", "::1")
    if partes.scheme != "https" and not (partes.scheme == "http" and local):
        raise ValueError("TANYA_CEREBRO_URL precisa usar https (http só neste próprio aparelho).")
    cabecalhos = {"Content-Type": "application/json"}
    if token:
        cabecalhos["Authorization"] = f"Bearer {token}"
    pedido = urllib.request.Request(url + caminho, json.dumps(corpo).encode(), cabecalhos)
    with urllib.request.urlopen(pedido, timeout=120) as r:
        return json.loads(r.read())


def entrar_no_cerebro() -> None:
    """python assistente.py --entrar : guarda o acesso neste aparelho (vale 30 dias)."""
    import getpass

    nome = input("Nome: ").strip()
    try:
        token = _chamar_cerebro("/entrar", {"nome": nome, "senha": getpass.getpass("Senha: ")})["token"]
    except Exception as e:
        print(f"Não consegui entrar: {e}")
        return
    ARQ_TOKEN.touch(mode=0o600, exist_ok=True)
    ARQ_TOKEN.write_text(token, encoding="utf-8")
    print("Pronto. Este aparelho está ligado ao cérebro.")


def pensar_cerebro(fala: str) -> str:
    import urllib.error

    global _conversa_id
    token = ler(ARQ_TOKEN).strip()
    if not token:
        return "Este aparelho ainda não entrou no meu cérebro. Rode o comando com entrar."
    corpo = {"fala": fala[:4000], "dispositivo": "celular" if NO_CELULAR else "computador"}
    if _conversa_id:
        corpo["conversa_id"] = _conversa_id
    try:
        r = _chamar_cerebro("/conversar", corpo, token)
    except urllib.error.HTTPError as e:
        print(f"  [cérebro] erro {e.code}")
        return {401: "Meu acesso ao cérebro venceu. Rode o comando com entrar.",
                429: "Atingimos o limite de hoje, Comandante."}.get(
            e.code, "Meu cérebro teve um problema. Tente de novo.")
    except Exception as e:  # sem rede, endereço errado...
        print(f"  [cérebro] {e}")
        return "Não consegui falar com o meu cérebro."
    _conversa_id = r["conversa_id"]
    if r.get("fontes"):
        print(f"  [documentos] {', '.join(r['fontes'])}")
    return limpar_para_fala(r["resposta"])


# ------------------------------ CÉREBRO NO OBSIDIAN ------------------------------
# A memória dela é um cofre do Obsidian: notas em Markdown ligadas com [[links]].
# No celular fica em Armazenamento interno/Obsidian/Tanya (abra no app Obsidian).
def achar_cofre() -> Path:
    if os.getenv("TANYA_COFRE"):
        return Path(os.path.expanduser(os.environ["TANYA_COFRE"]))
    if NO_CELULAR:
        compartilhado = Path.home() / "storage" / "shared"
        if compartilhado.exists():
            return compartilhado / "Obsidian" / "Tanya"
        return PASTA / "cerebro"  # sem permissão de armazenamento (rode termux-setup-storage)
    return PASTA / "Cerebro-Tanya"


COFRE = achar_cofre()
PASTAS_COFRE = {"nota": "Conhecimento", "opiniao": "Opiniões"}


def hoje_str() -> str:
    return datetime.date.today().isoformat()


def agora_str() -> str:
    return datetime.datetime.now().strftime("%H:%M")


def nome_seguro(titulo: str) -> str:
    """Título de nota sem caracteres que quebram o Obsidian (nem caminhos)."""
    t = re.sub(r'[\\/:*?"<>|#^\[\]]', "", titulo)
    t = re.sub(r"\.{2,}", ".", t).strip().strip(".")
    return t[:60].strip() or "Sem título"


def ler(arq: Path) -> str:
    try:
        return arq.read_text(encoding="utf-8")
    except OSError:
        return ""


def acrescentar(arq: Path, texto: str, cabecalho: str = "") -> None:
    arq.parent.mkdir(parents=True, exist_ok=True)
    novo = not arq.exists()
    with arq.open("a", encoding="utf-8") as f:
        if novo and cabecalho:
            f.write(cabecalho)
        f.write(texto)


def preparar_cofre() -> None:
    """Cria o cofre na primeira vez e traz a memória antiga (memoria.json)."""
    COFRE.mkdir(parents=True, exist_ok=True)
    leia = COFRE / "Leia-me.md"
    if not leia.exists():
        leia.write_text(
            "# Cérebro da Tanya\n\n"
            "Este cofre é a memória da [[Tanya]]. Ela escreve aqui sozinha.\n\n"
            "- [[Tanya]]: quem ela é e o que descobriu sobre si mesma\n"
            "- [[Comandante]]: o que ela sabe sobre você\n"
            "- [[Estado]]: o humor dela agora\n"
            "- Conhecimento/: coisas que ela aprendeu\n"
            "- Opiniões/: opiniões próprias dela\n"
            "- Diário/: o que aconteceu em cada dia\n"
            "- Reflexões/: o que ela pensou sozinha depois das conversas\n"
            "- Skills/: habilidades. Coloque aqui arquivos .md ou .txt (ou pastas com SKILL.md).\n"
            "  Podem ser enormes: ela lê só os pedaços que servem para cada pedido.\n\n"
            "Você pode editar qualquer nota: ela passa a saber o que estiver escrito.\n"
            "Abra o Gráfico (Graph view) para ver as conexões da mente dela.\n",
            encoding="utf-8",
        )
    if not (COFRE / "Tanya.md").exists():
        (COFRE / "Tanya.md").write_text(
            "# Tanya\n\nSou a Tanya Degurechaff, 16 anos, assistente do [[Comandante]].\n"
            "Meu humor atual fica em [[Estado]].\n\n## O que descobri sobre mim\n",
            encoding="utf-8",
        )
    cmd = COFRE / "Comandante.md"
    if not cmd.exists():
        antigos = []
        if ARQ_MEMORIA.exists():  # memória da versão anterior
            try:
                antigos = json.loads(ARQ_MEMORIA.read_text(encoding="utf-8")).get("fatos", [])
            except (json.JSONDecodeError, OSError):
                pass
        cmd.write_text(
            "# Comandante\n\nO que a [[Tanya]] sabe sobre você.\n\n"
            + "".join(f"- {f}\n" for f in antigos),
            encoding="utf-8",
        )


def fatos_comandante() -> list[str]:
    return [l[2:].strip() for l in ler(COFRE / "Comandante.md").splitlines() if l.startswith("- ")]


def aprender(novos: list[str]) -> None:
    conhecidos = {f.lower() for f in fatos_comandante()}
    for f in novos:
        f = " ".join(f.split())
        if f and f.lower() not in conhecidos:
            acrescentar(COFRE / "Comandante.md", f"- {f}\n")
            conhecidos.add(f.lower())
            print(f"  [cérebro] aprendi: {f}")


def esquecer_comandante() -> None:
    """Não apaga de vez: guarda uma cópia em Lixeira/ (dá para recuperar)."""
    cmd = COFRE / "Comandante.md"
    if cmd.exists():
        lixo = COFRE / "Lixeira" / f"Comandante {datetime.datetime.now():%Y-%m-%d %H-%M}.md"
        lixo.parent.mkdir(parents=True, exist_ok=True)
        cmd.replace(lixo)
    if ARQ_MEMORIA.exists():
        ARQ_MEMORIA.unlink()
    preparar_cofre()


def anotar_diario(fala: str, resposta: str) -> None:
    links = "".join(f"  - (anotei sobre [[{t}]])\n" for t in ligados)
    ligados.clear()
    acrescentar(
        COFRE / "Diário" / f"{hoje_str()}.md",
        f"- **{agora_str()}** Comandante: {fala[:300]}\n  - Tanya: {resposta[:400]}\n{links}",
        cabecalho=f"# Diário {hoje_str()}\n\nConversas com o [[Comandante]].\n\n",
    )


TAG = re.compile(r'<(lembrar|nota|opiniao|eu|humor|skill|palavra|gosto|interesse|estudar|personalidade)\b([^>]*)>(.*?)</\1>', re.S | re.I)


def ja_escrito(arq: Path, conteudo: str) -> bool:
    return " ".join(conteudo.split()).lower() in " ".join(ler(arq).split()).lower()


ligados: list[str] = []  # notas tocadas nesta fala (viram [[links]] no diário)


def guardar_no_cerebro(texto: str) -> str:
    """Grava no cofre o que ela marcou com tags e devolve o texto sem as tags."""
    for tipo, attrs, conteudo in TAG.findall(texto):
        tipo, conteudo = tipo.lower(), conteudo.strip()
        if not conteudo:
            continue
        if tipo == "lembrar":
            aprender([conteudo])
        elif tipo in PASTAS_COFRE:
            m = re.search(r'sobre\s*=\s*["\']([^"\']+)', attrs)
            titulo = nome_seguro(m.group(1) if m else "Geral")
            arq = COFRE / PASTAS_COFRE[tipo] / f"{titulo}.md"
            if ja_escrito(arq, conteudo):
                continue
            acrescentar(arq, f"- ({hoje_str()}) {conteudo}\n", cabecalho=f"# {titulo}\n\n")
            if titulo not in ligados:
                ligados.append(titulo)
            print(f"  [cérebro] {'opinião' if tipo == 'opiniao' else 'nota'} sobre {titulo}")
        elif tipo == "skill":
            m = re.search(r'nome\s*=\s*["\']([^"\']+)', attrs)
            titulo = nome_seguro(m.group(1) if m else "Nova skill")
            arq = COFRE / "Skills" / f"{titulo}.md"
            if ja_escrito(arq, conteudo):
                continue
            acrescentar(
                arq,
                f"\n## Atualizado em {hoje_str()}\n{conteudo}\n",
                cabecalho=f"---\nname: {titulo}\ndescription: criada pela Tanya\n---\n# {titulo}\n",
            )
            print(f"  [cérebro] skill criada/atualizada: {titulo}")
        elif tipo == "eu":
            if ja_escrito(COFRE / "Tanya.md", conteudo):
                continue
            acrescentar(COFRE / "Tanya.md", f"- ({hoje_str()}) {conteudo}\n")
            print(f"  [cérebro] sobre mim: {conteudo}")
        elif tipo in ("palavra", "gosto", "interesse", "estudar", "personalidade"):
            aprendizado.processar_tags(tipo, attrs, conteudo)
        elif tipo == "humor":
            (COFRE / "Estado.md").write_text(
                f"# Estado\n\nHumor da [[Tanya]] em {hoje_str()} {agora_str()}:\n\n{conteudo}\n",
                encoding="utf-8",
            )
            print(f"  [cérebro] humor: {conteudo}")
            if AVATAR:
                AVATAR.humor(conteudo)
    texto = TAG.sub("", texto)
    return re.sub(r"</?(lembrar|nota|opiniao|eu|humor|skill|palavra|gosto|interesse|estudar|personalidade)\b[^>]*>", "", texto, flags=re.I)


def sem_acento(s: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


PALAVRAS_VAZIAS = set("""para pelo pela como mais mas porque quando onde voce voces isso esse essa este
esta estou estava tenho tinha sobre entao aqui agora muito pouco qual quais quem tudo nada ainda
fazer faz fala falar quero queria pode podia seria sera tanya major comandante""".split())


_indice: dict = {}
_indice_quando = 0.0


def _indice_notas() -> list:
    """As notas do cofre na memória (relê só as que mudaram, no máximo a cada 60 s): o cofre fica no
    armazenamento do Android, que é lento, e ler tudo a cada frase deixava ela lenta."""
    global _indice_quando
    if time.time() - _indice_quando > 60:
        fixas = {"Tanya.md", "Comandante.md", "Estado.md", "Leia-me.md", "Memória por tarefa.md", "Atalhos.md"}
        vistos = set()
        for arq in COFRE.rglob("*.md"):
            if arq.name in fixas or "Lixeira" in arq.parts:
                continue
            try:
                mtime = arq.stat().st_mtime
            except OSError:
                continue
            vistos.add(arq)
            if arq not in _indice or _indice[arq][0] != mtime:
                conteudo = ler(arq)
                _indice[arq] = (mtime, conteudo, sem_acento(conteudo))
        for velho in set(_indice) - vistos:
            _indice.pop(velho, None)
        _indice_quando = time.time()
    return [(a, m, c, sa) for a, (m, c, sa) in _indice.items()]


def buscar_notas(texto: str, limite: int = 3, max_chars: int = 2400) -> str:
    """Procura no cofre as notas que têm a ver com o que o Comandante disse."""
    palavras = {w for w in re.findall(r"\w{4,}", sem_acento(texto))} - PALAVRAS_VAZIAS
    if not palavras or not COFRE.exists():
        return ""
    achadas = []
    for arq, mtime, conteudo, corpo in _indice_notas():
        titulo = sem_acento(arq.stem)
        pontos = sum(corpo.count(w) for w in palavras) + sum(5 for w in palavras if w in titulo)
        if arq.parent.name == "Diário":
            pontos *= 0.5  # conversas antigas valem menos que conhecimento
        if pontos:
            achadas.append((pontos, mtime, arq, conteudo))
    achadas.sort(key=lambda x: (x[0], x[1]), reverse=True)
    partes, total = [], 0
    for _, _, arq, conteudo in achadas[:limite]:
        trecho = conteudo[-900:]  # o mais recente fica no fim da nota
        partes.append(f"[{arq.parent.name}/{arq.stem}]\n{trecho}")
        total += len(trecho)
        if total > max_chars:
            break
    return "\n\n".join(partes)


# --- Skills: habilidades em Skills/ (um .md, ou uma pasta com SKILL.md e outros arquivos) ---
# Skills enormes (até milhões de palavras) funcionam: ela só lê os pedaços que servem.
_cache_skills: dict = {}


def dividir_em_pedacos(texto: str, tamanho: int = 3000) -> list[str]:
    secoes, atual = [], []
    for linha in texto.splitlines():
        if linha.startswith("#") and atual:
            secoes.append("\n".join(atual))
            atual = []
        atual.append(linha)
    if atual:
        secoes.append("\n".join(atual))
    pedacos = []
    for s in secoes:
        while len(s) > tamanho:
            corte = s.rfind("\n", 0, tamanho)
            corte = corte if corte > tamanho // 2 else tamanho
            pedacos.append(s[:corte])
            s = s[corte:]
        if s.strip():
            pedacos.append(s)
    return pedacos


def descricao_skill(texto: str) -> str:
    m = re.search(r"^description:\s*(.+)$", texto[:3000], re.M | re.I)
    if m:
        return m.group(1).strip().strip("\"'")[:200]
    for linha in texto.splitlines():
        linha = linha.strip()
        if linha and not linha.startswith(("#", "---")) and ":" not in linha[:15]:
            return linha[:200]
    return ""


def carregar_skills() -> dict:
    """Devolve {nome: {"descricao": str, "pedacos": [(arquivo, texto, texto_sem_acento)]}}."""
    pasta = COFRE / "Skills"
    skills: dict = {}
    if not pasta.exists():
        return skills
    for arq in sorted(pasta.rglob("*")):
        if not arq.is_file() or arq.suffix.lower() not in (".md", ".txt"):
            continue
        rel = arq.relative_to(pasta)
        nome = rel.parts[0] if len(rel.parts) > 1 else arq.stem
        mtime = arq.stat().st_mtime
        cache = _cache_skills.get(str(arq))
        if not cache or cache[0] != mtime:
            texto = ler(arq)
            cache = (mtime, descricao_skill(texto),
                     [(arq.name, p, sem_acento(p)) for p in dividir_em_pedacos(texto)])
            _cache_skills[str(arq)] = cache
        s = skills.setdefault(nome, {"descricao": "", "pedacos": []})
        if cache[1] and (not s["descricao"] or arq.stem.upper() == "SKILL"):
            s["descricao"] = cache[1]
        s["pedacos"] += cache[2]
    return skills


def catalogo_skills() -> str:
    skills = carregar_skills()
    if not skills:
        return "(nenhuma ainda)"
    return "\n".join(f"- {n}: {s['descricao'] or 'sem descrição'}" for n, s in list(skills.items())[:40])


def buscar_skills(texto: str, max_chars: int = 6000) -> str:
    """Escolhe a skill que combina com o pedido e traz só os pedaços úteis dela."""
    t = sem_acento(texto)
    palavras = {w for w in re.findall(r"\w{4,}", t)} - PALAVRAS_VAZIAS
    if not palavras:
        return ""
    escolhidas = []
    for nome, s in carregar_skills().items():
        n, d = sem_acento(nome), sem_acento(s["descricao"])
        pontos = (10 if n in t else 0) + 4 * sum(w in n for w in palavras) + 2 * sum(w in d for w in palavras)
        trechos = sorted(
            ((sum(pa.count(w) for w in palavras), i) for i, (_, _, pa) in enumerate(s["pedacos"])),
            reverse=True,
        )
        melhor = trechos[0][0] if trechos else 0
        if pontos + min(melhor, 6) >= 4:
            escolhidas.append((pontos + min(melhor, 6), nome, s, trechos))
    escolhidas.sort(key=lambda x: x[0], reverse=True)
    partes, total = [], 0
    for _, nome, s, trechos in escolhidas[:2]:
        usados = [i for p, i in trechos if p > 0][:4] or [0]
        for i in sorted(usados):  # mantém a ordem original da skill
            arq, pedaco, _ = s["pedacos"][i]
            if total + len(pedaco) > max_chars:
                break
            partes.append(f"[skill {nome} / {arq}]\n{pedaco}")
            total += len(pedaco)
        print(f"  [skill] usando: {nome}")
    return "\n\n".join(partes)


def ultima_reflexao() -> str:
    pasta = COFRE / "Reflexões"
    arqs = sorted(pasta.glob("*.md")) if pasta.exists() else []
    return ler(arqs[-1])[-1500:] if arqs else ""


# ------------------------------ CÉREBRO ------------------------------
# Grátis: Gemini (Google), se a variável GEMINI_API_KEY existir.
# Pago: Claude (Anthropic), se não houver chave do Gemini.
# o flash-lite tem muito mais pedidos grátis por dia (o hydrogen só ~20): ele vem primeiro
GEMINI_MODELOS = [os.getenv("ASSISTENTE_GEMINI_MODELO", "gemini-3.5-flash-lite"), "gemini-4-hydrogen"]


def usa_gemini() -> bool:
    return bool(os.getenv("GEMINI_API_KEY", "").strip())


# Outras IAs: OpenRouter (tem modelos grátis) ou qualquer serviço compatível com a OpenAI
# (Groq, Ollama, API da OpenAI...). Configure IA_URL, IA_CHAVE e IA_MODELO para usar outro.
COMPAT_URL = os.getenv("IA_URL", "https://openrouter.ai/api/v1").rstrip("/")


def chave_compat() -> str:
    return (os.getenv("OPENROUTER_API_KEY") or os.getenv("IA_CHAVE") or "").strip()


def usa_compat() -> bool:
    return bool(chave_compat())


class FalhaCerebro(Exception):
    """Um cérebro não respondeu; a mensagem é o que ela fala se nenhum outro funcionar."""


_modelos_compat: list[str] = []


def modelos_compat() -> list[str]:
    """Escolhe os modelos. No OpenRouter, procura sozinha os que estão grátis hoje."""
    global _modelos_compat
    if _modelos_compat:
        return _modelos_compat
    escolhido = os.getenv("IA_MODELO") or os.getenv("OPENROUTER_MODELO")
    if escolhido:
        _modelos_compat = [m.strip() for m in escolhido.split(",") if m.strip()]
        return _modelos_compat
    if "openrouter.ai" in COMPAT_URL:
        try:
            import httpx

            dados = httpx.get(f"{COMPAT_URL}/models", timeout=30).json().get("data", [])
            gratis = [
                m for m in dados
                if str(m.get("id", "")).endswith(":free")
                or (str(m.get("pricing", {}).get("prompt")) == "0"
                    and str(m.get("pricing", {}).get("completion")) == "0")
            ]
            gratis = [m for m in gratis if "text" in str(m.get("architecture", {}).get("output_modalities", ["text"]))]
            gratis.sort(key=lambda m: m.get("context_length") or 0, reverse=True)
            _modelos_compat = [m["id"] for m in gratis[:5]]
        except Exception as e:
            print(f"  [outra IA] não consegui ver a lista de modelos grátis: {e}")
    if _modelos_compat:
        print(f"  [outra IA] modelos: {', '.join(_modelos_compat)}")
    else:
        print("  [outra IA] nenhum modelo grátis encontrado. Escolha um com IA_MODELO.")
    return _modelos_compat


def pedir_compat(mensagens: list) -> str:
    import httpx

    modelos = modelos_compat()
    if not modelos:  # nunca usa modelo pago sem você escolher
        raise FalhaCerebro("Não achei nenhuma IA grátis disponível agora, Comandante.")
    erro = "Tive um problema com a outra IA. Tenta de novo."
    for modelo in list(modelos):
        try:
            r = httpx.post(
                f"{COMPAT_URL}/chat/completions",
                headers={"Authorization": f"Bearer {chave_compat()}", "X-Title": "Tanya"},
                json={"model": modelo, "messages": mensagens},
                timeout=90,
            )
        except httpx.HTTPError as e:
            print(f"  [outra IA] sem conexão: {e}")
            raise FalhaCerebro("Estou sem conexão com a internet.")
        if r.status_code == 200:
            try:
                texto = r.json()["choices"][0]["message"].get("content") or ""
            except (KeyError, IndexError, ValueError):
                texto = ""
            if texto.strip():
                if modelo != modelos[0]:  # fica com o modelo que funcionou
                    modelos.remove(modelo)
                    modelos.insert(0, modelo)
                return texto
            print(f"  [outra IA] {modelo} respondeu vazio")
            continue
        print(f"  [outra IA] {r.status_code} ({modelo}): {r.text[:300]}")
        if r.status_code in (401, 403):
            print("  [chave] A chave da outra IA foi recusada. Confira OPENROUTER_API_KEY (começa com sk-or-).")
            raise FalhaCerebro("A chave da outra IA foi recusada, Comandante.")
        if r.status_code == 429:
            erro = "As IAs grátis estão no limite agora, Comandante. Tente mais tarde."
    raise FalhaCerebro(erro)


historico_compat: list = []  # conversa em texto simples, para a outra IA continuar de onde parou


_client = None


def cliente_claude():
    global _client
    if _client is None:
        import anthropic

        _client = anthropic.Anthropic()  # usa ANTHROPIC_API_KEY ou o login do `ant auth login`
    return _client


historico: list = []
sistema_atual = ""


INSTRUCOES_CEREBRO = """Seu cérebro é um cofre do Obsidian (notas ligadas com [[links]]) que só você e o Comandante usam.
Para guardar algo, escreva no FIM da resposta estas marcações (elas não são lidas em voz alta):
<lembrar>fato duradouro sobre o Comandante</lembrar>
<nota sobre="Tema">algo que você aprendeu; pode citar outras notas como [[Outro Tema]]</nota>
<opiniao sobre="Tema">sua opinião própria e o porquê</opiniao>
<eu>algo que você descobriu sobre si mesma</eu>
<humor>seu humor agora e o motivo, em poucas palavras</humor>
<skill nome="Nome">passo a passo de uma habilidade que você aprendeu e quer reutilizar</skill>
Quando trechos de uma skill aparecerem junto do pedido, siga as instruções dela.
Use com critério, só o que vale guardar. Não repita o que já está nas notas.
Você pode ter opiniões, gostos e humor próprios e mudar de ideia com o tempo,
mas nunca mude os seus limites de conduta."""


_cache_mem: dict = {}


def _cacheado(nome: str, fazer, seg: int = 90):
    """Lê o cofre no máximo a cada 90 s (o armazenamento do Android é lento)."""
    quando, valor = _cache_mem.get(nome, (0.0, None))
    if time.time() - quando > seg or valor is None:
        valor = fazer()
        _cache_mem[nome] = (time.time(), valor)
    return valor


def montar_sistema_tarefa(tipo: str, secoes: set) -> tuple[str, dict]:
    """O prompt só com a memória que esse tipo de pedido precisa (memoria_tarefa.py). Devolve (prompt, seções)."""
    hoje = datetime.date.today().strftime("%d/%m/%Y")
    personalidade = _cacheado("personalidade", lambda: ARQ_PERSONALIDADE.read_text(encoding="utf-8").strip()
                              if ARQ_PERSONALIDADE.exists() else "")
    c: dict = {}
    if "eu" in secoes:
        c["eu"] = _cacheado("eu", lambda: "\n".join(ler(COFRE / "Tanya.md").splitlines()[-25:]))
    if "comandante" in secoes:
        c["comandante"] = _cacheado("comandante", lambda: "\n".join(f"- {f}" for f in fatos_comandante())
                                    or "(ainda não sei nada sobre o usuário)")
    if "estado" in secoes:
        c["estado"] = _cacheado("estado", lambda: ler(COFRE / "Estado.md").strip() or "(sem registro)")
    if "reflexao" in secoes:
        c["reflexao"] = _cacheado("reflexao", lambda: ultima_reflexao() or "(nenhuma ainda)")
    if "skills_catalogo" in secoes:
        c["skills_catalogo"] = _cacheado("skills_catalogo", catalogo_skills)
    if "aprendizado" in secoes:
        c["aprendizado"] = _cacheado("aprendizado", aprendizado.secao_prompt)
    acoes_txt = ""
    if NO_CELULAR:
        acoes_txt = acoes.INSTRUCOES if "acoes" in secoes else memoria_tarefa.acoes_resumidas(acoes.INSTRUCOES)
        if "acoes" in secoes:
            c["acoes"] = acoes_txt
    pesquisa = ("- Você TEM internet: para notícias, preços, clima, resultados ou dúvidas atuais, use a ação pesquisar_web."
                if NO_CELULAR else "- Use a pesquisa na internet quando a pergunta depender de informação atual.")
    blocos = [f"""Você é {NOME}, uma assistente pessoal de voz, feminina, inteligente e espirituosa.
Fale sempre em português do Brasil. Hoje é {hoje}. (Tipo de pedido agora: {tipo}.)

{personalidade}

Suas respostas serão FALADAS em voz alta (e também aparecem no chat do app), então:
- Seja breve e natural, como numa conversa (1 a 4 frases, a menos que peçam detalhes).
- Não use listas, asteriscos, emojis nem links, a menos que ele peça um texto escrito.
{pesquisa}"""]
    if "eu" in c:
        blocos.append(f"Nota [[Tanya]] (quem você é e o que descobriu sobre si mesma):\n{c['eu']}")
    if "comandante" in c:
        blocos.append(f"Nota [[Comandante]] (o que você sabe sobre o usuário):\n{c['comandante']}")
    if "estado" in c:
        blocos.append(f"Nota [[Estado]] (seu humor da última vez):\n{c['estado']}")
    if "reflexao" in c:
        blocos.append(f"Sua última reflexão:\n{c['reflexao']}")
    if "skills_catalogo" in c:
        blocos.append(f"Suas skills (habilidades na pasta Skills do cofre):\n{c['skills_catalogo']}")
    if c.get("aprendizado"):
        blocos.append(c["aprendizado"])
    blocos.append(INSTRUCOES_CEREBRO if "regras_cerebro" in secoes else
                  "Se aprender algo que vale guardar, use <lembrar>fato</lembrar> ou <nota sobre=\"Tema\">...</nota> no fim.")
    if "aprendizado" in secoes:
        blocos.append(aprendizado.INSTRUCOES)
    if acoes_txt:
        blocos.append(acoes_txt)
    return "\n\n".join(blocos), c


def montar_sistema() -> str:
    fatos = fatos_comandante()
    lista = "\n".join(f"- {f}" for f in fatos) or "(ainda não sei nada sobre o usuário)"
    sobre_mim = "\n".join(ler(COFRE / "Tanya.md").splitlines()[-25:])
    estado = ler(COFRE / "Estado.md").strip() or "(sem registro)"
    reflexao = ultima_reflexao() or "(nenhuma ainda)"
    hoje = datetime.date.today().strftime("%d/%m/%Y")
    personalidade = ARQ_PERSONALIDADE.read_text(encoding="utf-8").strip() if ARQ_PERSONALIDADE.exists() else ""
    if usa_gemini():
        pesquisa = ("- Você TEM internet: para notícias, preços, clima, resultados ou dúvidas atuais, use a ação pesquisar_web."
                    if NO_CELULAR else
                    "- Você não tem acesso à internet: para notícias, preços e clima de hoje, avise que não consegue ver informação em tempo real.")
    else:
        pesquisa = "- Use a pesquisa na internet quando a pergunta depender de informação atual (notícias, preços, clima, resultados)."
    return f"""Você é {NOME}, uma assistente pessoal de voz, feminina, inteligente e espirituosa.
Fale sempre em português do Brasil. Hoje é {hoje}.

{personalidade}

Suas respostas serão FALADAS em voz alta, então:
- Seja breve e natural, como numa conversa (1 a 4 frases, a menos que peçam detalhes).
- Não use markdown, listas, asteriscos, emojis nem links.
{pesquisa}

Nota [[Tanya]] (quem você é e o que descobriu sobre si mesma):
{sobre_mim}

Nota [[Comandante]] (o que você sabe sobre o usuário):
{lista}

Nota [[Estado]] (seu humor da última vez):
{estado}

Sua última reflexão:
{reflexao}

Suas skills (habilidades na pasta Skills do cofre):
{catalogo_skills()}

{aprendizado.secao_prompt()}

{INSTRUCOES_CEREBRO}
{aprendizado.INSTRUCOES}

{acoes.INSTRUCOES if NO_CELULAR else ""}"""


trocas = 0  # quantas falas houve desde a última reflexão


def nova_conversa() -> None:
    global historico, sistema_atual
    historico = []
    historico_compat.clear()
    sistema_atual = montar_sistema()  # o cérebro entra no começo de cada conversa


def pensar_compat(pedido: str) -> str:
    return pedir_compat(
        [{"role": "system", "content": sistema_atual}]
        + historico_compat[-20:]
        + [{"role": "user", "content": pedido}]
    )


# ------------------------------ VÁRIAS IAs GRÁTIS (revezamento) ------------------------------
# Quando uma chega no limite do plano grátis, ela passa para a próxima. Cada uma só entra se a chave existir.
#   nome, variável da chave, endereço (compatível com OpenAI), preferência de modelos (o 1º que existir)
PROVEDORES = [
    ("Groq", "GROQ_API_KEY", "https://api.groq.com/openai/v1", ["llama-3.3-70b", "gpt-oss-120b", "qwen", "70b"]),
    ("Cerebras", "CEREBRAS_API_KEY", "https://api.cerebras.ai/v1", ["gpt-oss-120b", "llama-3.3-70b", "qwen", "llama"]),
    ("Mistral", "MISTRAL_API_KEY", "https://api.mistral.ai/v1", ["mistral-large-latest", "mistral-medium", "mistral-small-latest"]),
    ("GitHub Models", "GITHUB_MODELS_TOKEN", "https://models.github.ai/inference", ["openai/gpt-4.1-mini", "openai/gpt-4o-mini"]),
    ("NVIDIA", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1", ["llama-3.3-70b", "nemotron", "llama"]),
    # da lista awesome-freellm-apis (todas compatíveis com OpenAI)
    ("LLM7", "LLM7_API_KEY", "https://api.llm7.io/v1", ["gpt-oss", "llama", "qwen", "mistral"]),
    ("Cohere", "COHERE_API_KEY", "https://api.cohere.ai/compatibility/v1", ["command-a", "command-r-plus", "command-r"]),
    ("Kilo", "KILO_API_KEY", "https://api.kilo.ai/api/gateway", ["free", "qwen", "llama"]),
    ("OpenCode Zen", "OPENCODE_API_KEY", "https://opencode.ai/zen/v1", ["free", "qwen", "kimi", "glm"]),
    ("Chutes", "CHUTES_API_KEY", "https://llm.chutes.ai/v1", ["deepseek", "qwen", "llama"]),
    ("Glhf", "GLHF_API_KEY", "https://glhf.chat/api/openai/v1", ["llama-3.3-70b", "qwen", "llama"]),
    ("SiliconFlow", "SILICONFLOW_API_KEY", "https://api.siliconflow.cn/v1", ["qwen", "deepseek", "glm"]),
    ("ModelScope", "MODELSCOPE_API_KEY", "https://api-inference.modelscope.cn/v1", ["qwen", "deepseek"]),
    ("Ollama Cloud", "OLLAMA_API_KEY", "https://ollama.com/v1", ["gpt-oss", "qwen", "deepseek", "llama"]),
    ("Z AI", "ZAI_API_KEY", "https://open.bigmodel.cn/api/paas/v4", ["glm-4.5-flash", "glm-4-flash", "flash"]),
    ("OVHcloud", "OVH_API_KEY", "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1", ["llama-3.3-70b", "qwen", "llama"]),
    ("xAI Grok", "XAI_API_KEY", "https://api.x.ai/v1", ["grok-4-fast", "grok-3-mini", "grok"]),
]
_modelo_provedor: dict = {}   # nome -> lista de modelos candidatos
_provedor_esgotado: dict = {}  # nome -> até quando descansar (passou do limite)
_modelo_esgotado: dict = {}    # (nome, modelo) -> até quando descansar
# Groq: cada modelo tem um limite de tokens por minuto; estes aguentam mais (o gpt-oss-120b só 8 mil)
PREFS_EXTRA = {
    "Groq": ["llama-4-scout", "llama-3.3-70b-versatile", "qwen3-32b", "llama-4-maverick", "gpt-oss-120b",
             "gpt-oss-20b", "llama-3.1-8b-instant"],
    "LLM7": ["gpt-4.1-nano", "gpt-4o-mini", "mistral-small", "qwen", "llama", "deepseek", "gpt-oss"],
}
_NAO_CHAT = ("whisper", "tts", "embed", "guard", "rerank", "moderation", "vision-only", "playai", "orpheus", "compound")


def provedores_ativos() -> list:
    """As IAs com chave. IA_ORDEM (ex.: "groq,cerebras,mistral") muda a ordem de preferência."""
    ativos = [p for p in PROVEDORES if os.getenv(p[1], "").strip()]
    ordem = [o.strip().lower() for o in os.getenv("IA_ORDEM", "").split(",") if o.strip()]
    if ordem:
        def pos(p):
            n = p[0].lower()
            return next((i for i, o in enumerate(ordem) if o in n), len(ordem))
        ativos.sort(key=pos)
    return ativos


def _cabecalho(chave: str) -> dict:
    return {} if chave.lower() in ("livre", "anonimo", "anônimo") else {"Authorization": f"Bearer {chave}"}


def _modelos_de(nome: str, base: str, chave: str, prefs: list) -> list:
    """Lista de modelos para tentar nessa IA, do melhor para o mais simples."""
    if nome in _modelo_provedor:
        return _modelo_provedor[nome]
    fixo = os.getenv(f"{nome.split()[0].upper()}_MODELO", "").strip()
    ids = []
    try:
        import httpx

        ids = [m.get("id", "") for m in httpx.get(f"{base}/models", headers=_cabecalho(chave), timeout=20)
               .json().get("data", []) if m.get("id")]
    except Exception:
        pass
    ids = [i for i in ids if not any(x in i.lower() for x in _NAO_CHAT)]
    lista = [fixo] if fixo else []
    for p in PREFS_EXTRA.get(nome, []) + prefs:
        lista += [i for i in ids if p in i.lower() and i not in lista]
    lista += [i for i in ids if i not in lista]
    if not lista:
        lista = [prefs[0]]
    _modelo_provedor[nome] = lista
    print(f"  [cérebro] {nome}: {len(lista)} modelo(s), começando por {lista[0]}")
    return lista


def _enxugar(mensagens: list) -> list:
    """As IAs reservas têm limite de tokens por minuto: manda menos histórico e textos mais curtos."""
    sistema = [m for m in mensagens if m["role"] == "system"]
    resto = [m for m in mensagens if m["role"] != "system"][-int(os.getenv("IA_HISTORICO", "8")):]
    resto = [dict(m, content=(m["content"] if len(m["content"]) < 3000 or i == len(resto) - 1
                              else m["content"][:3000] + "..."))
             for i, m in enumerate(resto)]  # a última mensagem (o pedido de agora) vai inteira
    return sistema + resto


def pedir_provedor(prov: tuple, mensagens: list, max_tokens: int = 800) -> str:
    import httpx

    nome, var, base, prefs = prov
    if time.time() < _provedor_esgotado.get(nome, 0):
        raise FalhaCerebro(f"{nome} está descansando do limite.")
    chave = os.getenv(var, "").strip()
    mensagens = _enxugar(mensagens)
    tentados = 0
    for modelo in _modelos_de(nome, base, chave, prefs):
        if time.time() < _modelo_esgotado.get((nome, modelo), 0):
            continue
        if tentados >= int(os.getenv("IA_MODELOS_POR_VEZ", "4")):
            break
        tentados += 1
        try:
            r = httpx.post(f"{base}/chat/completions", headers=_cabecalho(chave),
                           json={"model": modelo, "messages": mensagens, "max_tokens": max_tokens}, timeout=90)
        except httpx.HTTPError as e:
            raise FalhaCerebro(f"Sem conexão com {nome}: {e}")
        if r.status_code == 200:
            try:
                texto = r.json()["choices"][0]["message"].get("content") or ""
            except (KeyError, IndexError, ValueError):
                texto = ""
            if texto.strip():
                lista = _modelo_provedor[nome]
                if lista[0] != modelo:  # fica com o modelo que funcionou
                    lista.remove(modelo)
                    lista.insert(0, modelo)
                    print(f"  [cérebro] {nome}: agora usando {modelo}")
                return texto
            continue
        erro = r.text.lower()
        print(f"  [cérebro] {nome}/{modelo} {r.status_code}: {r.text[:160]}")
        if r.status_code in (401, 403) and "model" not in erro:
            # a chave em si foi recusada: nem tenta de novo por 6 h
            _provedor_esgotado[nome] = time.time() + 6 * 3600
            print(f"  [cérebro] {nome}: chave recusada (erro {r.status_code})")
            break
        if r.status_code == 402 and "subscription to access this api" in erro:
            _provedor_esgotado[nome] = time.time() + 6 * 3600  # Mistral: plano grátis não ativado
            print(f"  [cérebro] {nome}: plano grátis não ativado no site (erro 402)")
            break
        if r.status_code == 429:
            por_minuto = "per minute" in erro or "tpm" in erro or "rpm" in erro
            _modelo_esgotado[(nome, modelo)] = time.time() + (90 if por_minuto else 3 * 3600)
        else:  # 402 (modelo pago), 404 (modelo sumiu), 400, 5xx: troca de modelo
            _modelo_esgotado[(nome, modelo)] = time.time() + 6 * 3600
    raise FalhaCerebro(f"{nome} não respondeu agora.")


def _pensar_com(prov: tuple):
    def pensar_x(pedido: str) -> str:
        return pedir_provedor(prov, [{"role": "system", "content": sistema_atual}] + historico_compat[-20:]
                              + [{"role": "user", "content": pedido}])
    return pensar_x


# ---------------- Claude Pro (pela assinatura, sem API) ----------------
# Usa o Claude Code oficial instalado no Termux (npm i -g @anthropic-ai/claude-code; depois "claude" e login).
# Uso por programa (claude -p) gasta um crédito mensal separado do Pro, do tamanho da assinatura; quando acaba,
# ela pula para a próxima IA. IA_CLAUDE_PRO=0 desliga; IA_CLAUDE_MODELO=haiku|sonnet (haiku gasta bem menos).
def usa_claude_pro() -> bool:
    return (os.getenv("IA_CLAUDE_PRO", "1").strip() != "0" and bool(shutil.which("claude"))
            and time.time() >= _provedor_esgotado.get("Claude Pro", 0))


def pedir_claude_pro(sistema: str, conversa: list) -> str:
    texto = "\n\n".join(("Comandante: " if m["role"] == "user" else "Você: ") + m["content"] for m in conversa)
    cmd = ["claude", "-p", "--model", os.getenv("IA_CLAUDE_MODELO", "haiku"), "--max-turns", "1",
           "--output-format", "text", "--system-prompt", sistema]
    try:
        r = subprocess.run(cmd, input=texto, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=int(os.getenv("IA_CLAUDE_TEMPO", "60") or 60))
    except (OSError, subprocess.TimeoutExpired) as e:
        raise FalhaCerebro(f"Claude Pro não respondeu: {e}")
    saida = (r.stdout or "").strip()
    if r.returncode == 0 and saida:
        return saida
    erro = (r.stderr or r.stdout or "").strip()[:200]
    print(f"  [cérebro] Claude Pro: {erro}")
    baixo = erro.lower()
    if any(x in baixo for x in ("limit", "credit", "usage", "quota", "login", "auth", "401", "403")):
        _provedor_esgotado["Claude Pro"] = time.time() + 3 * 3600  # limite/crédito acabou ou falta login
    raise FalhaCerebro(f"Claude Pro falhou: {erro}")


def pensar_claude_pro(pedido: str) -> str:
    return pedir_claude_pro(sistema_atual, historico_compat[-8:] + [{"role": "user", "content": pedido}])


RAPIDAS = ("Groq", "Cerebras")  # respondem em menos de 1 s


def cerebros(rapido: bool = False) -> list:
    """Ordem: Gemini > Groq > Cerebras > Mistral > GitHub > NVIDIA > OpenRouter > Claude (pago).
    rapido=True (conversa, comandos do celular): as IAs mais rápidas vêm primeiro e o Claude Pro por último.
    Se uma IA passar do limite, a próxima assume sozinha."""
    if rapido and os.getenv("IA_RAPIDA", "1").strip() != "0":
        normal = cerebros(False)
        rapidas = [c for c in normal if c[0] in RAPIDAS]
        pro = [c for c in normal if c[0] == "Claude Pro"]
        resto = [c for c in normal if c not in rapidas and c not in pro]
        return rapidas + resto + pro
    lista = []
    gemini_depois = os.getenv("IA_GEMINI_POR_ULTIMO", "0").strip() == "1"
    if usa_gemini() and not gemini_depois and time.time() >= _provedor_esgotado.get("Gemini", 0):
        lista.append(("Gemini", pensar_gemini))
    claude_primeiro = os.getenv("IA_CLAUDE_PRIMEIRO", "0").strip() == "1"
    if usa_claude_pro() and claude_primeiro:
        lista.insert(0, ("Claude Pro", pensar_claude_pro))
    elif usa_claude_pro():
        lista.append(("Claude Pro", pensar_claude_pro))
    lista += [(p[0], _pensar_com(p)) for p in provedores_ativos()]
    if usa_compat():
        lista.append(("OpenRouter", pensar_compat))
    if usa_gemini() and ("Gemini", pensar_gemini) not in lista:
        lista.append(("Gemini", pensar_gemini))  # descansando, mas fica como última tentativa
    return lista or [("Claude", pensar_claude)]


def pensar(fala: str) -> str:
    global trocas
    if url_cerebro():
        return pensar_cerebro(fala)
    if max(len(historico), len(historico_compat)) > MAX_MENSAGENS:
        refletir()
        nova_conversa()
    elif not historico and not historico_compat:
        nova_conversa()
    global sistema_atual
    mt = memoria_tarefa.memoria()
    tipo = _tipo_forcado or mt.tipo(fala)
    secoes = mt.secoes(tipo)
    sistema_atual, conteudos = montar_sistema_tarefa(tipo, secoes)
    contexto = ""
    skill = buscar_skills(fala) if "skills_trechos" in secoes else ""
    if skill:
        contexto += f"(Trechos de skill para este pedido:\n{skill})\n\n"
        conteudos["skills_trechos"] = skill
    notas = buscar_notas(fala) if "notas" in secoes else ""
    if notas:
        contexto += f"(Notas do seu cérebro que podem ajudar:\n{notas})\n\n"
        conteudos["notas"] = notas
    pedido = f"{contexto}O Comandante disse: {fala}" if contexto else fala
    rapido = mt.rapido(tipo, fala)
    print(f"  [memória] tipo {tipo} ({'rápido' if rapido else 'pesado'}): {', '.join(sorted(secoes))}"
          f" · prompt {len(sistema_atual) + len(pedido)} letras")
    ponte_chat.status(f"pensando ({tipo})")
    lista = cerebros(rapido)
    for i, (nome, funcao) in enumerate(lista):
        try:
            texto = funcao(pedido)
            break
        except FalhaCerebro as e:
            if i + 1 == len(lista):
                if len(lista) > 1:
                    return ("Todas as minhas IAs estão no limite agora, Comandante. "
                            "Me dá um minuto, ou coloque mais uma chave grátis.")
                return str(e)  # nenhum cérebro respondeu: não vai para o diário
            print(f"  [cérebro] {nome} falhou, tentando {lista[i + 1][0]}...")
            ponte_chat.status(f"{nome} falhou, tentando {lista[i + 1][0]}")
    ponte_chat.estado(cerebro=nome)
    texto, novas = acoes.extrair(texto)
    PENDENTES.extend(novas)
    _aprender_turno(fala, tipo, novas, texto, conteudos)
    texto = limpar_para_fala(guardar_no_cerebro(texto))
    historico_compat.extend([{"role": "user", "content": fala}, {"role": "assistant", "content": texto}])
    anotar_diario(fala, texto)
    trocas += 1
    return texto


_tipo_forcado = ""   # quando o resultado de uma ação volta para o cérebro, mantém o tipo do pedido original
_turnos_mt = 0


def _aprender_turno(fala: str, tipo: str, novas: list, texto: str, conteudos: dict) -> None:
    """Ela aprende: que palavras são de que tipo, que memória serviu, e que pedidos viram atalho."""
    global _turnos_mt
    if _tipo_forcado:
        return  # resultado de ação: não é um pedido novo
    try:
        mt = memoria_tarefa.memoria()
        real = mt.aprender(fala, tipo, [n for n, _ in novas], texto, conteudos)
        if real != tipo:
            print(f"  [memória] aprendi: esse pedido era do tipo {real}, não {tipo}")
        frase = ATALHOS.observar(fala, novas, re.sub(r"<[^>]+>.*?</[^>]+>", "", texto, flags=re.S).strip())
        if frase:
            print(f"  [atalho] aprendi: \"{frase}\" agora eu faço na hora")
            ponte_chat.status(f"aprendi um atalho: {frase}")
        _turnos_mt += 1
        if _turnos_mt % 15 == 0 and COFRE.exists():
            (COFRE / "Memória por tarefa.md").write_text(mt.resumo(), encoding="utf-8")
            (COFRE / "Atalhos.md").write_text(ATALHOS.resumo(), encoding="utf-8")
    except Exception as e:
        print(f"  [memória] {e}")


PEDIDO_REFLEXAO = """Agora você está sozinha, pensando, sem o Comandante ouvindo.
Releia o diário de hoje abaixo e reflita em primeira pessoa, em 3 a 6 frases:
o que aprendeu, como o Comandante estava, o que fez bem, o que deve melhorar e o que quer saber da próxima vez.
Depois use as marcações do seu cérebro (<nota>, <opiniao>, <eu>, <humor>, <lembrar>, <palavra>, <gosto>,
<personalidade>) para guardar o que valer a pena. Pense também se você mudou um pouco hoje (um jeito novo de
falar, uma opinião mais forte, uma piada interna com ele) e guarde com <personalidade>. Não repita o que já está nas notas.

Diário de hoje:
{diario}"""


def refletir() -> None:
    """Ela pensa sozinha sobre a conversa e escreve a reflexão no cofre."""
    global trocas
    if trocas < 2:
        return
    diario = ler(COFRE / "Diário" / f"{hoje_str()}.md")[-5000:]
    if not diario:
        return
    print("  [cérebro] refletindo sobre a conversa...")
    texto = pensar_sozinha(montar_sistema(), PEDIDO_REFLEXAO.format(diario=diario))
    trocas = 0
    if not texto:
        return
    corpo = guardar_no_cerebro(texto).strip()
    links = " ".join(f"[[{t}]]" for t in ligados)
    ligados.clear()
    acrescentar(
        COFRE / "Reflexões" / f"Reflexão {hoje_str()}.md",
        f"## {agora_str()}\n\n{corpo}\n" + (f"\nLigado a: {links}\n" if links else "") + "\n",
        cabecalho=f"# Reflexão {hoje_str()}\n\nSobre o dia [[{hoje_str()}]] com o [[Comandante]].\n\n",
    )
    print("  [cérebro] reflexão guardada.")


def pensar_sozinha(sistema: str, pedido: str, max_tokens: int = 800, usar_pro: bool = False) -> str | None:
    """Uma pergunta avulsa ao cérebro, fora da conversa (usada na reflexão)."""
    try:
        if usa_gemini() and time.time() >= _provedor_esgotado.get("Gemini", 0):
            passo = {"type": "user_input", "content": [{"type": "text", "text": pedido}]}
            r, _ = chamar_gemini(sistema, [passo])
            if r is not None and r.status_code == 429:
                _provedor_esgotado["Gemini"] = time.time() + (3 * 3600 if "per day" in r.text.lower() else 15 * 60)
            if r is not None and r.status_code == 200 and textos_gemini(r):
                return textos_gemini(r)
        if usar_pro and usa_claude_pro():  # comentários soltos não gastam o crédito do Pro
            try:
                return pedir_claude_pro(sistema, [{"role": "user", "content": pedido}])
            except FalhaCerebro:
                pass
        for prov in provedores_ativos():
            try:
                return pedir_provedor(prov, [{"role": "system", "content": sistema}, {"role": "user", "content": pedido}],
                                      max_tokens)
            except FalhaCerebro:
                continue
        if usa_compat():
            return pedir_compat([{"role": "system", "content": sistema}, {"role": "user", "content": pedido}])
        if usa_gemini():
            return None
        resp = cliente_claude().messages.create(
            model=MODELO, max_tokens=2000, system=sistema,
            messages=[{"role": "user", "content": pedido}],
        )
        return "".join(b.text for b in resp.content if b.type == "text")
    except Exception as e:
        print(f"  [cérebro] não consegui refletir agora: {e}")
        return None


def textos_gemini(r) -> str:
    return "".join(
        c.get("text", "")
        for s in r.json().get("steps", []) if s.get("type") == "model_output"
        for c in s.get("content", []) if c.get("type") == "text"
    )


def chamar_gemini(sistema: str, entrada: list):
    """Chama o Gemini, trocando de modelo se preciso. Devolve (resposta, erro de conexão)."""
    import httpx

    chave = os.getenv("GEMINI_API_KEY", "").strip()
    r = None
    for modelo in dict.fromkeys(GEMINI_MODELOS):
        try:
            r = microfone.cliente().post(
                "https://generativelanguage.googleapis.com/v1beta/interactions",
                headers={"x-goog-api-key": chave, "Api-Revision": "2026-05-20"},
                json={
                    "model": modelo,
                    "store": False,  # a conversa fica só no seu aparelho
                    "system_instruction": sistema,
                    "input": entrada,
                },
                timeout=90,
            )
        except httpx.HTTPError as e:
            return None, e
        if r.status_code == 200:
            if modelo != GEMINI_MODELOS[0]:  # fica com o modelo que funcionou
                GEMINI_MODELOS.remove(modelo)
                GEMINI_MODELOS.insert(0, modelo)
            break
        print(f"  [erro do Gemini] {r.status_code} ({modelo}): {r.text[:300]}")
        if r.status_code not in (404, 429, 500, 503):
            break  # chave errada etc.: trocar de modelo não ajuda
    return r, None


def pensar_gemini(fala: str) -> str:
    passo = {"type": "user_input", "content": [{"type": "text", "text": fala}]}
    r, erro_conexao = chamar_gemini(sistema_atual, historico + [passo])
    if erro_conexao:
        print(f"  [erro de conexão] {erro_conexao}")
        raise FalhaCerebro("Estou sem conexão com a internet.")

    if r is None or r.status_code != 200:
        codigo = r.status_code if r is not None else 0
        if codigo == 429:
            # limite do dia acabou: só tenta o Google de novo daqui a 3 h (o resto das IAs assume)
            por_dia = "per day" in r.text.lower()
            _provedor_esgotado["Gemini"] = time.time() + (3 * 3600 if por_dia else 15 * 60)
            raise FalhaCerebro("Atingi o limite grátis do Google por agora, Comandante. Tente mais tarde.")
        if codigo in (400, 401, 403) and ("key" in r.text.lower() or "chave" in r.text.lower() or codigo != 400):
            print("  [chave] A chave do Gemini foi recusada. Crie outra em aistudio.google.com"
                  " (Get API key) e confira se não ficou 'sua-chave' ou espaços.")
            raise FalhaCerebro("Não consegui entrar no meu cérebro. A chave do Google foi recusada.")
        raise FalhaCerebro("Tive um problema no servidor. Tenta de novo.")

    passos = r.json().get("steps", [])
    textos = [
        c.get("text", "")
        for s in passos if s.get("type") == "model_output"
        for c in s.get("content", []) if c.get("type") == "text"
    ]
    if not textos:
        print(f"  [Gemini sem resposta] status={r.json().get('status')}")
        raise FalhaCerebro("Não consegui formular uma resposta. Tenta de novo.")
    historico.append(passo)
    historico.extend(passos)  # devolve os passos sem mexer, como a documentação pede
    return "".join(textos)


def pensar_claude(fala: str) -> str:
    try:
        import anthropic

        client = cliente_claude()
    except ImportError:  # o instalador do celular não traz a biblioteca
        print("  [erro] biblioteca 'anthropic' não instalada: pip install anthropic")
        return "Meu cérebro Claude não está instalado neste aparelho. Veja a mensagem na tela."
    historico.append({"role": "user", "content": fala})
    textos: list[str] = []
    try:
        for _ in range(5):  # pause_turn: a pesquisa pode pedir para continuar
            resp = client.beta.messages.create(
                model=MODELO,
                max_tokens=4000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",  # se o modelo recusar, outro modelo tenta
                output_config={"effort": "low"},  # rápido, bom para conversa por voz
                system=sistema_atual,
                tools=[{"type": "web_search_20260209", "name": "web_search", "max_uses": 3}],
                messages=historico,
            )
            historico.append({"role": "assistant", "content": resp.content})
            textos += [b.text for b in resp.content if b.type == "text"]
            if resp.stop_reason != "pause_turn":
                break
    except anthropic.AuthenticationError as e:
        historico.pop()
        print(f"  [erro de login no cérebro] {e.message}")
        verificar_chave()
        return "Não consegui entrar no meu cérebro. A chave da Anthropic foi recusada."
    except anthropic.RateLimitError:
        historico.pop()
        return "Estou recebendo pedidos demais agora. Tenta de novo em um minutinho."
    except anthropic.APIConnectionError:
        historico.pop()
        return "Estou sem conexão com a internet."
    except anthropic.APIStatusError as e:
        historico.pop()
        print(f"  [erro da API] {e.status_code}: {e.message}")
        if "credit" in str(e.message).lower():
            print("  [dica] adicione créditos em console.anthropic.com > Billing (é separado do plano do claude.ai).")
            return "Meu cérebro está sem créditos, Comandante. Adicione saldo no Console da Anthropic."
        return "Tive um problema no servidor. Tenta de novo."
    except Exception as e:  # ex.: nenhuma chave configurada
        historico.pop()
        print(f"  [erro] {e}")
        verificar_chave()
        return "Não consegui entrar no meu cérebro. Veja a mensagem na tela."

    if resp.stop_reason == "refusal":
        nova_conversa()
        return "Desculpa, com isso eu não posso ajudar."

    return "".join(textos)


def verificar_chave() -> None:
    """Mostra o que há de errado com a chave da Anthropic, sem revelar a chave."""
    chave = os.getenv("ANTHROPIC_API_KEY", "")
    if not chave:
        print("  [chave] ANTHROPIC_API_KEY não está definida neste terminal."
              " No celular: rode  source ~/.bashrc  (ou feche e abra o Termux).")
    elif "sua-chave" in chave:
        print("  [chave] Você deixou o texto de exemplo 'sua-chave-anthropic'. Troque pela chave de verdade.")
    elif chave != chave.strip() or " " in chave:
        print("  [chave] A chave tem espaços. Copie de novo, sem espaços antes ou depois.")
    elif not chave.startswith("sk-ant-"):
        print(f"  [chave] A chave deveria começar com 'sk-ant-', mas começa com '{chave[:6]}'."
              " Crie uma em console.anthropic.com > API Keys.")
    else:
        print(f"  [chave] Formato ok (sk-ant-...{chave[-4:]}, {len(chave)} caracteres)."
              " Se foi recusada, ela pode ter sido apagada no Console: crie uma nova.")


def limpar_para_fala(texto: str) -> str:
    texto = re.sub(r"https?://\S+", "", texto)
    texto = re.sub(r"[*#_`>|]", "", texto)
    return re.sub(r"\s+", " ", texto).strip()


# ------------------------------ VOZ (FALAR) ------------------------------
_mixer_pronto = False


MIC = None                 # microfone contínuo do celular (microfone.py), se ligado
AVATAR = None              # a personagem na tela (avatar.py), se ligada
PENDENTES: list = []       # ações que o cérebro pediu (acoes.py)
ATALHOS = atalhos_mod.Atalhos()   # pedidos que ela faz na hora, sem IA (atalhos.py)


class TextoApp(str):
    """Uma fala que veio do chat do app Tanya Device."""


ENTRADA: queue.Queue = queue.Queue()  # falas do app (e do teclado no modo texto)
_turno_do_app = False      # a fala de agora veio do app
_voz_app = True            # o app pediu para ela falar em voz alta também
_turno_voz = True          # nesta resposta, ela fala em voz alta?
_calar = threading.Event() # você tocou na personagem: ela para de falar
SENTIDOS = None            # o que ela percebe no celular (sentidos.py)
_fala_lock = threading.RLock()  # uma fala de cada vez (conversa ou comentário)
_ativa_ate = 0.0           # até quando ela escuta sem você dizer o nome (depois, "dorme")
_ultimo_comentario = (0.0, "")  # o que ela falou sozinha por último (para entender a sua resposta)
_veio_digitado = False     # a última fala veio do teclado (não precisa do nome)
# Modo chamar: ela fica quieta esperando o nome ("Tanya, ...") e responde. ASSISTENTE_CHAMAR=0 volta à conversa livre.
MODO_CHAMAR = os.getenv("ASSISTENTE_CHAMAR", "1").strip() != "0"
SEGUNDOS_CONVERSA = int(os.getenv("ASSISTENTE_SEGUNDOS_CONVERSA", str(SEGUNDOS_CONVERSA)) or SEGUNDOS_CONVERSA)
ESPERA_PALPITE = int(os.getenv("ASSISTENTE_ESPERA_PALPITE", "20") or 20)  # depois de um palpite sozinha
PARAR = re.compile(r"^(para|pare|parar|chega|cala a boca|cala boca|fica quieta|fique quieta|quieta|silencio|"
                   r"dorme|vai dormir|pode parar|para de falar|depois|agora nao|nada|deixa|esquece)$")
_teclado_ativo = False     # no modo voz, o que você digita no Termux também vai para ela
_foi_interrompida = False  # você cortou a última fala dela falando por cima?
_dito_ate = ""             # mais ou menos até onde ela chegou a falar
_ultima_fala = ""          # o que ela estava falando por último
_aviso_fone = None


def falar(texto: str) -> None:
    with _fala_lock:
        _falar(texto)


def _falar(texto: str) -> None:
    global _foi_interrompida, _dito_ate, _ultima_fala, _aviso_fone
    print(f"{NOME}: {texto}")
    _foi_interrompida = False
    if not texto:
        return
    ponte_chat.registrar("tanya", texto)
    if not _turno_voz:  # o app pediu só texto
        return
    _ultima_fala = texto
    comeco = [None]
    _calar.clear()
    if AVATAR:
        AVATAR.estado("falando")
    vigiar = bool(MIC and MIC.ativo and microfone.interromper_por_voz())
    if MIC and MIC.ativo and _aviso_fone != vigiar:
        _aviso_fone = vigiar
        print("  [fone conectado: pode me interromper falando]" if vigiar else
              "  [sem fone: interromper falando fica desligado, senão eu me corto sozinha."
              " Espere eu terminar ou use fone]")
    if vigiar:
        MIC.comecar_vigia()
    try:
        with voz.Interruptor(tecla=(lambda: False) if _teclado_ativo else voz._enter_apertado) as tecla:
            def parar() -> bool:
                if comeco[0] is None:  # 1ª checagem = o som começou a sair
                    comeco[0] = time.time()
                    if vigiar:
                        MIC.marcar_som()
                return tecla() or _calar.is_set() or bool(vigiar and MIC.interrompeu)

            if voz.configurada() and falar_elevenlabs(texto, parar):
                return
            if NO_CELULAR:
                falar_celular(texto, parar)
            else:
                falar_pc(texto, parar)
    finally:
        if AVATAR:
            AVATAR.estado("parada")
        cortada = _calar.is_set()
        if vigiar:
            MIC.parar_vigia()
            cortada = cortada or MIC.interrompeu
        if cortada:
            _foi_interrompida = True
            seg = time.time() - (comeco[0] or time.time())
            _dito_ate = texto[:max(0, int((seg - 0.5) * 14))]  # ~14 letras por segundo
            print("  [interrompida]" if _calar.is_set() else "  [interrompida pela sua voz]")


_aviso_elevenlabs = False


def falar_elevenlabs(texto: str, parar) -> bool:
    """True se a fala está resolvida. Se falhar, avisa antes de usar outra voz."""
    global _aviso_elevenlabs
    try:
        if NO_CELULAR:
            if not shutil.which("mpv"):
                raise voz.FalhaVoz("no celular essa voz precisa do mpv (pkg install mpv)")
            voz.falar_no_celular(texto, parar)
        else:
            voz.falar_no_pc(texto, parar)
        return True
    except Exception as e:
        print(f"  [voz {voz.nome_do_servico()} falhou] {e}")
        if getattr(e, "tocou", False) or voz.sem_reserva():
            return True  # o texto está na tela
        if not _aviso_elevenlabs:
            _aviso_elevenlabs = True
            aviso = "Minha voz principal falhou. Vou usar a voz reserva. "
            print(f"  [aviso] {aviso}")
            (falar_celular if NO_CELULAR else falar_pc)(aviso, parar)
        return False


_aviso_openai = False

# --- Voz Dora (Kokoro) ---
# A biblioteca kokoro-onnx pede dois pacotes que não existem para Android
# (espeakng_loader e phonemizer). Aqui criamos versões mínimas que usam o
# programa espeak-ng do Termux. Só são usadas se os pacotes reais não existirem.
_COMPAT = {
    "espeakng_loader.py": (
        "import os\n"
        "P = os.environ.get('PREFIX', '/usr')\n"
        "def get_library_path():\n"
        "    lib = os.path.join(P, 'lib', 'libespeak-ng.so')\n"
        "    return lib if os.path.exists(lib) else 'libc.so'\n"
        "def get_data_path():\n"
        "    return os.path.join(P, 'share', 'espeak-ng-data')\n"
    ),
    "phonemizer/__init__.py": (
        "import re, shutil, subprocess\n"
        "_BIN = shutil.which('espeak-ng') or shutil.which('espeak') or 'espeak-ng'\n"
        "def _ipa(trecho, lang):\n"
        "    r = subprocess.run([_BIN, '-q', '--ipa', '-v', lang, trecho], capture_output=True, text=True)\n"
        "    return ' '.join(r.stdout.replace('_', ' ').split())\n"
        "def phonemize(text, language='pt-br', preserve_punctuation=True, with_stress=True, **kw):\n"
        "    saida = ''\n"
        "    for parte in re.split(r'([.,!?;:])', text):\n"
        "        if not parte.strip():\n"
        "            continue\n"
        "        if parte in '.,!?;:':\n"
        "            saida += parte\n"
        "        else:\n"
        "            saida += (' ' if saida else '') + _ipa(parte.strip(), language)\n"
        "    return saida\n"
    ),
    "phonemizer/backend/__init__.py": "",
    "phonemizer/backend/espeak/__init__.py": "",
    "phonemizer/backend/espeak/wrapper.py": (
        "class EspeakWrapper:\n"
        "    @staticmethod\n"
        "    def set_data_path(p):\n"
        "        pass\n"
        "    @staticmethod\n"
        "    def set_library(p):\n"
        "        pass\n"
    ),
}
_kokoro = None
_kokoro_falhou = False


def carregar_dora():
    global _kokoro, _kokoro_falhou
    if _kokoro is not None or _kokoro_falhou:
        return _kokoro
    modelo, vozes = DORA_PASTA / "kokoro-v1.0.onnx", DORA_PASTA / "voices-v1.0.bin"
    if not (modelo.exists() and vozes.exists()):
        print("  [voz Dora] arquivos não encontrados. Rode: bash ~/tanya-assistente/instalar-dora.sh")
        _kokoro_falhou = True
        return None
    try:
        compat = DORA_PASTA / "compat"
        for nome, codigo in _COMPAT.items():
            destino = compat / nome
            destino.parent.mkdir(parents=True, exist_ok=True)
            if not destino.exists() or destino.read_text(encoding="utf-8") != codigo:
                destino.write_text(codigo, encoding="utf-8")
        sys.path.append(str(compat))  # no fim: pacotes reais, se existirem, têm prioridade

        from kokoro_onnx import Kokoro

        print("  [voz Dora] carregando (alguns segundos na primeira vez)...")
        _kokoro = Kokoro(str(modelo), str(vozes))
    except Exception as e:
        print(f"  [voz Dora indisponível, usando outra voz] {e}")
        _kokoro_falhou = True
    return _kokoro


def gerar_dora(texto: str, arq: Path) -> bool:
    global _kokoro_falhou
    k = carregar_dora()
    if k is None:
        return False
    try:
        import wave

        import numpy as np

        amostras, taxa = k.create(texto, voice="pf_dora", speed=DORA_VELOCIDADE, lang="pt-br")
        dados = (np.clip(amostras, -1.0, 1.0) * 32767).astype(np.int16)
        with wave.open(str(arq), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(taxa)
            w.writeframes(dados.tobytes())
        return True
    except Exception as e:
        print(f"  [voz Dora falhou, usando outra voz] {e}")
        _kokoro_falhou = True
        return False


def gerar_audio(texto: str, base: Path) -> Path | None:
    """Gera o arquivo de som da fala e devolve o caminho (ou None se nenhuma voz funcionar).
    Ordem: Dora (se estilo 6) > OpenAI (se houver chave) > Microsoft Edge."""
    global _aviso_openai
    if USAR_DORA and not _kokoro_falhou:
        wav = base.with_suffix(".wav")
        if gerar_dora(texto, wav):
            return wav
    arq = base.with_suffix(".mp3")
    chave = os.getenv("OPENAI_API_KEY", "").strip()
    if chave and not _aviso_openai:
        try:
            import httpx  # já vem junto com o pacote anthropic

            # tenta o modelo escolhido; se ele não existir, tenta os de reserva
            modelos = [VOZ_OPENAI_MODELO, "gpt-4o-mini-tts", "tts-1"]
            erro = ""
            for modelo in dict.fromkeys(modelos):
                corpo = {"model": modelo, "voice": VOZ_OPENAI, "input": texto[:4000],
                         "response_format": "mp3"}
                if modelo.startswith("tts-1"):
                    corpo["voice"] = "nova"  # tts-1 não tem marin nem aceita instruções
                else:
                    corpo["instructions"] = TOM_DE_VOZ
                r = httpx.post(
                    "https://api.openai.com/v1/audio/speech",
                    headers={"Authorization": f"Bearer {chave}"},
                    json=corpo,
                    timeout=60,
                )
                if r.status_code == 200:
                    arq.write_bytes(r.content)
                    return arq
                erro = f"{r.status_code} ({modelo}): {r.text[:300]}"
                if r.status_code in (401, 403, 429):
                    break  # chave errada, sem permissão ou sem crédito: trocar de modelo não ajuda
            raise RuntimeError(erro)
        except Exception as e:
            print(f"  [voz OpenAI falhou, usando a Francisca] {e}")
            if "401" in str(e) or "429" in str(e):
                print("  [dica] 401 = chave errada. 429 'insufficient_quota' = conta OpenAI sem crédito"
                      " (adicione saldo em platform.openai.com > Billing).")
            _aviso_openai = True  # não tenta de novo nesta sessão, para não atrasar a fala
    try:
        import edge_tts

        asyncio.run(
            edge_tts.Communicate(texto, VOZ, rate=VELOCIDADE, pitch=TOM_HZ).save(str(arq))
        )
        return arq
    except Exception as e:
        print(f"  [voz Francisca indisponível] {e}")
        return None


def tocar_processo(comando: list, parar) -> None:
    p = subprocess.Popen(comando)
    while p.poll() is None:
        if parar():
            p.kill()
            break
        time.sleep(0.05)


def falar_celular(texto: str, parar=lambda: False) -> None:
    # Dora, OpenAI ou Francisca se o mpv estiver instalado; senão, a voz do Android.
    base = Path(tempfile.gettempdir()) / "assistente_fala"
    arq = gerar_audio(texto, base) if shutil.which("mpv") else None
    if arq:
        tocar_processo(["mpv", "--no-video", "--really-quiet", "--no-terminal", str(arq)], parar)
        arq.unlink(missing_ok=True)
        return
    # voz do Android, mais aguda para soar jovem
    tocar_processo(["termux-tts-speak", "-l", "pt", "-n", "BR", "-p", "1.4", "-r", "1.1", texto], parar)


def falar_pc(texto: str, parar=lambda: False) -> None:
    global _mixer_pronto
    import pygame

    if not _mixer_pronto:
        pygame.mixer.init()
        _mixer_pronto = True

    base = Path(tempfile.gettempdir()) / f"assistente_{int(time.time() * 1000)}"
    arq = None
    try:
        arq = gerar_audio(texto, base)
        if not arq:
            return
        pygame.mixer.music.load(str(arq))
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy():
            if parar():
                pygame.mixer.music.stop()
                break
            time.sleep(0.05)
        pygame.mixer.music.unload()
    except Exception as e:  # sem internet ou sem áudio: pelo menos o texto aparece
        print(f"  [voz indisponível] {e}")
    finally:
        if arq:
            arq.unlink(missing_ok=True)


# ------------------------------ OUVIDO (ESCUTAR) ------------------------------
_rec = None
_mic = None


def dormindo() -> bool:
    return MODO_CHAMAR and time.time() > _ativa_ate


def _do_app() -> str:
    """Pega uma fala que chegou pelo chat do app (sem esperar)."""
    try:
        return ENTRADA.get_nowait()
    except queue.Empty:
        return ""


_CONECTIVOS = re.compile(r"(\b(e|mas|que|pra|para|de|do|da|o|a|os|as|um|uma|no|na|com|porque|entao|tipo|"
                        r"se|quando|onde|como|tambem|ai|depois|mais|meu|minha|seu|sua)|,|\.\.\.)\s*$")


def _frase_incompleta(texto: str) -> bool:
    return bool(_CONECTIVOS.search(acoes.sem_acento(texto.strip().lower()).rstrip(" -")))


def _contexto_ouvido() -> str:
    """As últimas falas, para o ouvido entender nomes e o assunto (como uma pessoa entende)."""
    linhas = []
    for m in historico_compat[-4:]:
        quem = "Comandante" if m["role"] == "user" else "Tanya"
        linhas.append(f"{quem}: {str(m['content'])[:200]}")
    return "\n".join(linhas)


def ouvir() -> str:
    global _veio_digitado
    _veio_digitado = False
    vinda = _do_app()
    if vinda:
        _veio_digitado = True
        return vinda
    if NO_CELULAR and MIC and MIC.ativo:
        # Microfone contínuo: espera você falar, percebe quando parou e o Gemini transcreve.
        if not _foi_interrompida:
            MIC.limpar()  # joga fora o eco da fala dela e o tempo em que ela pensava
        while MIC.ativo:
            if AVATAR:
                AVATAR.estado("ouvindo")
            pcm = MIC.ouvir_frase()
            if pcm is None:
                return ""
            if isinstance(pcm, str):  # você escreveu na caixinha dela
                print("  [você escreveu]")
                _veio_digitado = True
                return pcm
            if dormindo() and len(pcm) > 12 * microfone.TAXA * 2:
                continue  # dormindo: fala longa sem pausa é conversa de outra pessoa/TV, não chamada
            if AVATAR:
                AVATAR.estado("pensando")
            t = time.time()
            microfone.CONTEXTO = _contexto_ouvido()
            texto = microfone.transcrever(pcm, GEMINI_MODELOS, groq_primeiro=dormindo())
            print(f"  [entendi em {time.time() - t:.1f} s]")
            if texto is None:  # o Gemini falhou (o erro aparece na tela)
                return ""
            if texto and _frase_incompleta(texto) and not dormindo():
                # parou no meio ("abre o zap e..."): espera um pouco você continuar e junta
                mais = MIC.ouvir_frase(esperar_inicio=2.5)
                if isinstance(mais, bytes) and mais:
                    microfone.CONTEXTO = _contexto_ouvido() + "\nComandante (começo da frase): " + texto
                    resto = microfone.transcrever(mais, GEMINI_MODELOS) or ""
                    if resto:
                        print(f"  [continuou: {resto}]")
                        texto = f"{texto.rstrip(' .')} {resto}"
                elif isinstance(mais, str) and mais:
                    MIC.digitado.put(mais)  # escreveu no meio: fica para a próxima
            if texto:
                return texto
            # só barulho: continua ouvindo
        return ""
    if NO_CELULAR:
        # Usa o reconhecimento de voz do próprio Android (app Termux:API).
        try:
            r = subprocess.run(
                ["termux-speech-to-text"], capture_output=True, text=True, timeout=30
            )
        except subprocess.TimeoutExpired:
            return ""
        # "ERROR: ERROR_NO_MATCH" etc. quer dizer que ele não entendeu: não é fala
        linhas = [l.strip() for l in r.stdout.splitlines()
                  if l.strip() and not l.strip().upper().startswith("ERROR")]
        return linhas[-1] if linhas else ""
    return ouvir_pc()


def ouvir_pc() -> str:
    global _rec, _mic
    import speech_recognition as sr

    if _rec is None:
        _rec, _mic = sr.Recognizer(), sr.Microphone()
        _rec.pause_threshold = 0.8
        with _mic as fonte:
            print("  [calibrando o microfone, fique em silêncio...]")
            _rec.adjust_for_ambient_noise(fonte, duration=1)

    with _mic as fonte:
        try:
            audio = _rec.listen(fonte, timeout=10, phrase_time_limit=20)
        except sr.WaitTimeoutError:
            return ""
    try:
        return _rec.recognize_google(audio, language="pt-BR")
    except sr.UnknownValueError:
        return ""
    except sr.RequestError as e:
        print(f"  [reconhecimento de voz indisponível] {e}")
        return ""


def tem_microfone() -> bool:
    try:
        import speech_recognition as sr

        with sr.Microphone():
            return True
    except Exception as e:  # sem aparelho, sem permissão ou sem a biblioteca
        print(f"  [microfone] não encontrado ({e})")
        return False


# ------------------------------ LOOP PRINCIPAL ------------------------------
DESPEDIDAS = ("desligar", "desliga", "desligue", "pode desligar", "tchau", "até logo", "encerrar")


def testar_voz() -> None:
    """Toca todos os estilos de voz para você escolher o seu."""
    global VOZ, TOM_HZ, VELOCIDADE, USAR_DORA
    frase = "Oi, idiota. Tanya aqui. Vamos ver qual é o problema de hoje."
    if voz.configurada():
        print(f"\n--- Voz {voz.nome_do_servico()} (a configurada)")
        with voz.Interruptor() as parar:
            falar_elevenlabs(frase, parar)
        return
    if (DORA_PASTA / "kokoro-v1.0.onnx").exists():
        USAR_DORA = True
        print("\n--- Estilo 6: voz Dora (Kokoro, roda no aparelho)")
        falar(f"Estilo 6. {frase}")
        USAR_DORA = False
        time.sleep(0.5)
    for n, (nome_voz, tom, vel) in ESTILOS_VOZ.items():  # "voz" é o módulo
        VOZ, TOM_HZ, VELOCIDADE = nome_voz, tom, vel
        print(f"\n--- Estilo {n}: {nome_voz}, tom {tom}, velocidade {vel}")
        falar(f"Estilo {n}. {frase}")
        time.sleep(0.5)
    print("\nGostou de algum? Salve o número escolhido (exemplo com o estilo 3):")
    print("  sed -i '/ASSISTENTE_ESTILO_VOZ/d' ~/.bashrc && echo 'export ASSISTENTE_ESTILO_VOZ=\"3\"' >> ~/.bashrc && source ~/.bashrc")


PID_ARQ = Path.home() / ".tanya.pid"


def _uma_tanya_so() -> None:
    """Se já tem outra Tanya rodando (outra sessão do Termux), fecha a antiga: duas brigam pelo microfone
    e pelos botões da notificação."""
    try:
        antigo = int(PID_ARQ.read_text().strip())
    except (OSError, ValueError):
        antigo = 0
    if antigo and antigo != os.getpid():
        try:
            cmd = Path(f"/proc/{antigo}/cmdline").read_bytes().decode(errors="ignore")
        except OSError:
            cmd = ""
        if "assistente" in cmd:
            print(f"  [Tanya] já tinha outra Tanya rodando (processo {antigo}); fechando a antiga.")
            try:
                os.kill(antigo, signal.SIGINT)
                for _ in range(30):
                    time.sleep(0.2)
                    if not Path(f"/proc/{antigo}").exists():
                        break
                else:
                    os.kill(antigo, signal.SIGKILL)
            except OSError:
                pass
    try:
        PID_ARQ.write_text(str(os.getpid()))
    except OSError:
        pass


def main() -> None:
    global MIC, AVATAR, SENTIDOS
    if "--testar-voz" in sys.argv:
        testar_voz()
        return
    if "--vozes" in sys.argv:
        try:
            for voz_id, nome in voz.listar_vozes():
                print(f"{voz_id}  {nome}")
        except voz.FalhaVoz as e:
            print(f"Não consegui listar as vozes: {e}")
        return
    if "--entrar" in sys.argv:
        entrar_no_cerebro()
        return
    if "--skill" in sys.argv or "--skills" in sys.argv:
        import skills
        pasta = COFRE / "Skills"
        if "--skills" in sys.argv:
            print(skills.listar(pasta))
        else:
            i = sys.argv.index("--skill")
            if i + 1 >= len(sys.argv):
                print("Use: tanya --skill <link do GitHub | link .md | arquivo .md/.zip/.skill>")
            else:
                print(skills.instalar(sys.argv[i + 1], pasta, sys.argv[i + 2] if i + 2 < len(sys.argv) else ""))
                print(f"Pasta das skills: {pasta}")
        return
    if "--desfazer" in sys.argv:
        import autoaperfeicoar
        print(autoaperfeicoar.desfazer())
        return
    if "--diagnostico" in sys.argv:
        import diagnostico
        diagnostico.rodar(VERSAO)
        return
    if "--testar-microfone" in sys.argv:
        microfone.testar(GEMINI_MODELOS)
        return
    print(f"  [Tanya] versão {VERSAO}  (tanya --diagnostico mostra o que está funcionando)")
    if NO_CELULAR:
        _uma_tanya_so()
        controle.remover()  # tira a notificação velha (ex.: "pausada" de uma Tanya que já fechou)
    modo_texto = "--texto" in sys.argv
    if not modo_texto and not NO_CELULAR and not tem_microfone():
        print("  [modo digitado] Escreva e aperte Enter. Para falar por voz, conecte um microfone.")
        modo_texto = True
    apertar_enter = NO_CELULAR and "--continuo" not in sys.argv and not modo_texto
    livre = False  # conversa livre: sem tecla e sem precisar chamar o nome
    if NO_CELULAR and not modo_texto and "--enter" not in sys.argv and "--continuo" not in sys.argv:
        MIC = microfone.Microfone()
        if MIC.iniciar():
            apertar_enter, livre = False, True
        else:
            MIC = None
            print("  [microfone] usando o jeito antigo: Enter + reconhecimento do Android")
    if url_cerebro():
        print(f"  [cérebro] servidor: {url_cerebro()}")
    elif usa_gemini() or usa_compat() or provedores_ativos():
        print(f"  [cérebro] ordem: {' > '.join(n for n, _ in cerebros())}")
        if "sua-chave" in os.getenv("GEMINI_API_KEY", "") + chave_compat():
            print("  [chave] Você deixou o texto de exemplo 'sua-chave'. Troque pela chave de verdade.")
    else:
        print(f"  [cérebro] Claude (pago), modelo {MODELO}")
        chave = os.getenv("ANTHROPIC_API_KEY", "")
        if NO_CELULAR and (not chave or "sua-chave" in chave or not chave.strip().startswith("sk-ant-")):
            verificar_chave()
            print("  [dica] Para usar grátis, configure GEMINI_API_KEY (veja o CELULAR.md).")
    preparar_cofre()
    aprendizado.configurar(COFRE, pensar_sozinha, guardar_no_cerebro, montar_sistema)
    acoes.COFRE = COFRE
    acoes.PENSAR = lambda s, p, m=800: pensar_sozinha(s, p, m, usar_pro=True)
    if nuvem.iniciar(COFRE):  # cópia do cérebro no Google Drive (se o rclone estiver configurado)
        print(f"  [nuvem] cérebro sincronizado com {nuvem.destino()}")
    print(f"  [cérebro] cofre do Obsidian: {COFRE}")
    if NO_CELULAR and "storage" not in COFRE.parts:
        print("  [dica] Para abrir o cérebro dela no app Obsidian, rode uma vez:  termux-setup-storage")
    if NO_CELULAR:
        if shutil.which("termux-wake-lock"):
            subprocess.Popen(["termux-wake-lock"])  # continua rodando com a tela em outro app
        if "--sem-avatar" not in sys.argv:
            AVATAR = avatar_mod.Avatar()
            ok = AVATAR.iniciar()
            if not ok and os.getenv("ASSISTENTE_AVATAR", "1").strip() != "0":
                import avatar_web  # sem Termux:GUI (ex.: Termux da Play Store): janela pop-up do navegador
                print("  [avatar] usando a janela no navegador")
                AVATAR = avatar_web.AvatarWeb()
                ok = AVATAR.iniciar()
            if ok:
                AVATAR.ao_tocar = _calar.set  # tocou nela: ela se cala
            else:
                AVATAR = None
    nova_conversa()
    if NO_CELULAR:
        if AVATAR and MIC:
            AVATAR.ao_digitar = MIC.digitado.put  # toque longo nela: escrever em vez de falar
        SENTIDOS = sentidos.Sentidos()
        if SENTIDOS.iniciar():
            if sentidos.instalar_gancho_bash():
                print("  [sentidos] agora eu vejo os erros dos seus comandos no Termux (abra uma sessão nova)")
            threading.Thread(target=_reagir_ao_celular, daemon=True).start()
        else:
            SENTIDOS = None
    aprendizado.rotina(ao_terminar=_contar_estudo)  # estuda sozinha algumas vezes por dia
    if NO_CELULAR:  # controlar de fora do Termux: notificação com botões + atalho do widget
        controle.criar_atalho()
        controle.ouvir_botoes({"pausar": _pausar, "retomar": _retomar, "calar": _calar.set,
                               "desligar": lambda: os.kill(os.getpid(), signal.SIGINT)})
        controle.notificar()
    if os.getenv("ASSISTENTE_CHAT_APP", "1").strip() != "0":  # o chat do app Tanya Device conversa com ela
        ponte_chat.estado(nome=NOME, versao=VERSAO)
        ponte_chat.iniciar(_receber_do_app)
    try:
        conversar(modo_texto, apertar_enter, livre)
    finally:
        if NO_CELULAR:
            controle.remover()
            if nuvem.configurada():
                nuvem.enviar(COFRE)
        if SENTIDOS:
            SENTIDOS.parar()
        if MIC:
            MIC.parar()
        if AVATAR:
            AVATAR.estado("pensando")
        refletir()  # antes de desligar, ela pensa sobre a conversa
        if AVATAR:
            AVATAR.parar()


def conversar(modo_texto: bool, apertar_enter: bool, livre: bool = False) -> None:
    if modo_texto:
        falar("Oi, amigo. Vai digitando, que eu finjo que não estou ocupada.")
    elif livre and MODO_CHAMAR:
        falar("Tô aqui. Me chama de Tanya quando precisar. E fala para, que eu paro.")
        threading.Thread(target=_vigiar_sono, daemon=True).start()
    elif livre:
        falar("Pode falar, Fábio desgraçado. Tô ouvindo. E pode me cortar, que eu paro.")
    elif apertar_enter:
        falar("Aperta Enter e fala, Fábio desgraçado. Eu aguento.")
    else:
        falar("Oi, idiota. Me chama de Tanya quando precisar. E vai precisar.")

    global _teclado_ativo
    if livre and MIC and sys.stdin and sys.stdin.isatty():
        _teclado_ativo = True
        threading.Thread(target=_ler_teclado, daemon=True).start()
        print("  [dica] Pode falar OU digitar aqui no Termux e apertar Enter, a qualquer hora."
              " Enter sozinho corta a fala dela.")
    global _ativa_ate, _ultimo_comentario, _turno_do_app, _turno_voz, _tipo_forcado
    if modo_texto and ponte_chat._ligada:
        threading.Thread(target=_ler_teclado_texto, daemon=True).start()
    while True:
        _turno_do_app, _turno_voz, _tipo_forcado = False, True, ""
        try:
            if modo_texto and ponte_chat._ligada:
                print("Você: ", end="", flush=True)
                fala = ENTRADA.get()
                if fala is None:
                    break
                if isinstance(fala, TextoApp):
                    print(fala)
            elif modo_texto:
                fala = input("Você: ").strip()
            else:
                digitou = ""
                if apertar_enter:
                    digitou = input("[Enter para falar, ou escreva e aperte Enter] ").strip()
                fala = digitou or ouvir()
        except (EOFError, KeyboardInterrupt):
            break
        if not fala:
            continue
        _turno_do_app = isinstance(fala, TextoApp)
        _turno_voz = _voz_app if _turno_do_app else True
        fala = str(fala).strip()
        if not _turno_do_app:
            ponte_chat.registrar("voce", fala)  # o que você falou no microfone também aparece no app
        if SENTIDOS:
            SENTIDOS.ultima_conversa = time.time()
        if not modo_texto:
            print(f"Você: {fala}")

        baixa = fala.lower()
        precisa_nome = (not modo_texto and not apertar_enter and (not livre or MODO_CHAMAR) and not _veio_digitado
                        and not _turno_do_app)
        chamou = any(p in baixa for p in CHAMADAS)
        resto = fala
        for p in CHAMADAS + ["major", "majora"]:
            resto = re.sub(re.escape(p), "", resto, flags=re.I)
        resto = resto.strip(" ,.!?")
        if precisa_nome:
            if not chamou and time.time() > _ativa_ate:
                print("  [dormindo: não falaram meu nome]")
                continue  # não falaram com ela
            if chamou and not resto:
                falar("Fala. Tô ouvindo, infelizmente.")
                _ativa_ate = time.time() + SEGUNDOS_CONVERSA
                continue
        if PARAR.match(acoes.sem_acento(resto.lower()).strip(" ,.!?")):
            # "para", "chega", "cala a boca"...: ela para e volta a dormir até chamar o nome
            _calar.set()
            PENDENTES.clear()
            _ativa_ate = 0.0
            falar("Tá.")
            print("  [dormindo: me chama de Tanya]")
            continue

        if re.fullmatch(r"(pode |ja pode |entao )?(" + "|".join(acoes.sem_acento(d) for d in DESPEDIDAS) + r")( (tudo|ai|agora|logo))?",
                        acoes.sem_acento(resto.lower()).strip(" ,.!?")):
            falar("Já vai? Que pena. Quase senti alguma coisa. Tchau, amigo.")
            break
        if "esqueça tudo" in baixa or "apague sua memória" in baixa:
            if url_cerebro():  # apagar o banco de vez não se faz só com uma frase falada
                falar("A memória do cérebro fica no servidor. Ainda não apago tudo por voz.")
                continue
            esquecer_comandante()
            nova_conversa()
            falar("Pronto, esqueci o que eu sabia sobre você. Guardei uma cópia na Lixeira do cofre.")
            continue

        if _foi_interrompida and microfone.eh_eco(fala, _ultima_fala):
            # o microfone pegou a voz dela mesma: ignora e termina o que estava falando
            print("  [era a minha própria voz no microfone; continuando]")
            inicio = _ultima_fala.rfind(" ", 0, max(0, len(_dito_ate) - 20)) + 1
            falar(_ultima_fala[inicio:])
            continue
        atalho = ATALHOS.procurar(resto or fala)
        if atalho:  # pedido conhecido: faz na hora, sem esperar a IA
            t = time.time()
            if isinstance(atalho, str):
                falar(atalho)
            else:
                nome_a, args_a, fala_a = atalho
                print(f"  [atalho] {nome_a} {' | '.join(args_a)}")
                ponte_chat.status(f"atalho: {nome_a}")
                resultado = acoes.executar(nome_a, args_a)
                falar(resultado or fala_a or random.choice(atalhos_mod.OK))
            print(f"  [atalho em {time.time() - t:.1f} s]")
            _ativa_ate = time.time() + SEGUNDOS_CONVERSA
            continue
        pedido = fala
        if _foi_interrompida:  # ela foi cortada: sabe até onde chegou e não repete tudo
            trecho = _dito_ate[-160:].strip()
            ouviu = f' Ele ouviu mais ou menos até: "...{trecho}".' if trecho else " Ele quase não ouviu nada."
            pedido = (f"(Ele te interrompeu no meio da sua última resposta.{ouviu} "
                      f"Responda ao que ele disse agora, curto, sem repetir o que já falou.) {fala}")
        quando, dito = _ultimo_comentario
        if dito and time.time() - quando < ESPERA_PALPITE + 30:
            pedido = f"(Há pouco você falou sozinha com ele. {dito[:1500]}\nAgora ele respondeu:) {pedido}"
            _ultimo_comentario = (0.0, "")
        t = time.time()
        if AVATAR:
            AVATAR.estado("pensando")
        resposta = pensar(pedido)
        print(f"  [pensei em {time.time() - t:.1f} s]")
        falar(resposta)
        if PENDENTES:
            fazer_acoes(modo_texto, apertar_enter)
        _ativa_ate = time.time() + SEGUNDOS_CONVERSA


def _receber_do_app(texto: str, voz_ligada: bool) -> None:
    """O app Tanya Device mandou uma mensagem pelo chat."""
    global _voz_app
    _voz_app = voz_ligada
    _calar.set()  # mensagem nova corta a fala dela, como digitar no Termux
    if _pausada():
        _retomar()
    if MIC and MIC.ativo:
        MIC.digitado.put(TextoApp(texto))
    else:
        ENTRADA.put(TextoApp(texto))


def _ler_teclado_texto() -> None:
    """Modo texto com o chat do app ligado: o teclado também vai para a fila."""
    try:
        for linha in sys.stdin:
            ENTRADA.put(linha.rstrip("\n"))
    except (OSError, ValueError):
        return
    if sys.stdin.isatty():  # Ctrl+D no Termux: desliga. Sem teclado (rodando escondida): segue só com o app
        ENTRADA.put(None)


def _vigiar_sono() -> None:
    """Avisa na tela quando ela volta a dormir (passou o tempo sem você responder)."""
    acordada = False
    while True:
        time.sleep(1)
        agora = not dormindo()
        if acordada and not agora:
            print("  [dormindo: me chama de Tanya]")
            if AVATAR:
                AVATAR.humor("sonolenta")
        acordada = agora


def _pausar() -> None:
    """Botão Pausar da notificação: ela para de ouvir (e de comentar sozinha) até você tocar em Ouvir."""
    _calar.set()
    if MIC:
        MIC.surdo_ate = time.time() + 10 ** 9
    print("  [controle] pausada (toque em Ouvir na notificação, ou escreva algo aqui no Termux)")
    controle.notificar("Pausada. Toque em Ouvir para voltar.", pausada=True)


def _retomar() -> None:
    print("  [controle] voltei a ouvir")
    if MIC:
        MIC.surdo_ate = 0.0
        MIC.limpar()
    controle.notificar()


def _contar_estudo(comentario: str) -> None:
    """Quando ela termina de estudar algo sozinha, conta numa frase."""
    frase = re.split(r"(?<=[.!?])\s", comentario.strip(), maxsplit=1)[0][:200]
    print(f"{NOME} (estudou): {comentario}")
    if AVATAR:
        AVATAR.reagir("orgulhosa", 4)
        AVATAR.dizer(frase, 8)
    if NO_CELULAR and not (MIC and MIC.capturando):
        _falar_comentario(frase)


def _ler_teclado() -> None:
    """Modo voz: cada linha digitada no Termux vira uma fala sua (e corta a fala dela)."""
    for linha in sys.stdin:
        texto = linha.strip()
        _calar.set()
        if _pausada():  # escreveu no Termux com ela pausada: ela volta
            _retomar()
        if texto and MIC:
            MIC.digitado.put(texto)


# ------------------------------ REAÇÕES SOZINHA ------------------------------
PEDIDO_COMENTARIO = (
    "(Ninguém te perguntou nada. Aconteceu isto no celular dele: {desc}.) "
    "Comente sozinha em UMA ou DUAS frases curtas (no máximo 30 palavras), do seu jeito, como quem está do lado vendo. "
    "Não use marcações nem emojis. Se for música, comente só o nome ou o artista, nunca cite a letra."
)


PEDIDO_MENSAGEM = (
    "(Ninguém te perguntou nada. Chegou isto no celular dele:\n{desc}\n) "
    "Avise ele falando: diga de quem é e o que a pessoa disse (leia a mensagem se for curta; se for longa, resuma). "
    "Depois dê UM palpite curto do seu jeito: o que achou, o que a pessoa parece querer, ou uma sugestão de resposta. "
    "No máximo 50 palavras no total, sem marcações nem emojis. Não mande nada, só sugira."
)


def _comentario(desc: str, pedido: str = PEDIDO_COMENTARIO, limite: int = 160) -> str | None:
    texto = pensar_sozinha(sistema_atual or montar_sistema(), pedido.format(desc=desc))
    if not texto:
        return None
    m = re.search(r"<humor>(.*?)</humor>", texto, flags=re.S | re.I)
    if m and AVATAR:
        AVATAR.humor(m.group(1))
    texto = re.sub(r"<(\w+)[^>]*>.*?</\1>", "", texto, flags=re.S)
    texto = limpar_para_fala(re.sub(r"<[^>]+>", "", texto))
    return texto[:limite] or None


def _pausada() -> bool:
    return bool(MIC and MIC.surdo_ate > time.time() + 10 ** 8)


def _falar_comentario(texto: str, esperar: float = 0, contexto: str = "") -> bool:
    """Fala um comentário sozinha, se ninguém estiver falando e você não estiver no meio de uma frase.
    esperar: segundos que ela aguarda a vez (mensagens não se perdem só porque ela estava falando).
    Depois do palpite, ela escuta sua resposta por ESPERA_PALPITE segundos sem precisar do nome;
    se você não responder, volta a dormir."""
    global _ativa_ate
    if os.getenv("ASSISTENTE_COMENTAR_EM_VOZ", "1").strip() == "0" or _pausada():
        return False
    fim = time.time() + esperar
    while MIC and MIC.capturando and time.time() < fim:
        time.sleep(0.5)
    if MIC and MIC.capturando:
        return False
    if not _fala_lock.acquire(timeout=max(0.01, fim - time.time())):
        return False
    anterior = AVATAR._estado if AVATAR else None
    try:
        print(f"{NOME} (sozinha): {texto}")
        if MIC:
            MIC.surdo_ate = time.time() + 120  # não confunde a voz dela com a sua
        if AVATAR:
            AVATAR.estado("falando")
        _calar.clear()
        parar = _calar.is_set
        if not (voz.configurada() and falar_elevenlabs(texto, parar)):
            (falar_celular if NO_CELULAR else falar_pc)(texto, parar)
        # fica na conversa: se você responder, ela sabe do que você está falando
        global _ultimo_comentario
        _ultimo_comentario = (time.time(), f"{contexto + ' ' if contexto else ''}Você disse: {texto}")
        if MODO_CHAMAR and not _calar.is_set():
            _ativa_ate = max(_ativa_ate, time.time() + ESPERA_PALPITE)
    except Exception as e:
        print(f"  [comentário] {e}")
    finally:
        if MIC:
            MIC.surdo_ate = time.time() + 0.8
        if AVATAR and anterior:
            AVATAR.estado(anterior)
        _fala_lock.release()
    return True


def _reagir_ao_celular() -> None:
    """Recebe o que os sentidos perceberam: muda a cara, mostra um balão e às vezes comenta."""
    ultimo = 0.0
    intervalo = float(os.getenv("ASSISTENTE_COMENTAR_A_CADA", "90") or 90)
    while True:
        tipo, dados = SENTIDOS.eventos.get()
        try:
            if tipo == "mensagem":
                _ler_mensagens(dados)
                continue
            cara, frase, desc = sentidos.descrever(tipo, dados)
            print(f"  [percebi] {desc}")
            if AVATAR:
                AVATAR.reagir(cara, 4)
                if tipo == "ocioso":
                    AVATAR.humor("sonolenta")
            urgente = tipo in ("erro_bash", "sacudiu", "bateria")
            if tipo == "imagem":  # ela olha a imagem de verdade antes de dar o palpite
                import visao
                if AVATAR:
                    AVATAR.estado("pensando")
                visto = visao.descrever(Path(dados["arquivo"]), "", GEMINI_MODELOS)
                if AVATAR:
                    AVATAR.estado("parada")
                desc = (f"{desc}. O que aparece na imagem: {visto[:2500]}. "
                        "Dê um palpite útil ou uma opinião sincera sobre isso (sem descrever tudo de novo)")
                urgente = True
            if not urgente and time.time() - ultimo < intervalo:
                if AVATAR:
                    AVATAR.dizer(frase, 5)
                continue
            ultimo = time.time()
            texto = _comentario(desc) or frase
            if AVATAR:
                AVATAR.dizer(texto, 7)
            _falar_comentario(texto)
        except Exception as e:
            print(f"  [reação] {e}")


def _ler_mensagens(primeira: dict) -> None:
    """Chegou mensagem: junta as que chegarem em seguida, lê em voz alta e dá um palpite."""
    if _pausada():
        return
    msgs = [primeira]
    fim = time.time() + 4
    while time.time() < fim:  # várias mensagens seguidas viram uma fala só
        try:
            tipo, dados = SENTIDOS.eventos.get(timeout=max(0.1, fim - time.time()))
        except queue.Empty:
            break
        if tipo == "mensagem":
            msgs.append(dados)
        else:
            SENTIDOS.eventos.put((tipo, dados))
            break
    linhas = [f"- {m.get('app')}, de {m.get('titulo')}: \"{m.get('texto')}\"" for m in msgs[-6:]]
    desc = "\n".join(linhas)
    print(f"  [mensagem] " + desc.replace("\n", "\n  [mensagem] "))
    if AVATAR:
        AVATAR.reagir("notificacao", 3)
    texto = _comentario(desc, PEDIDO_MENSAGEM, 400)
    if not texto:  # sem cérebro agora: pelo menos lê
        m = msgs[-1]
        texto = f"Mensagem no {m.get('app')}, de {m.get('titulo')}: {m.get('texto')}"[:300]
    if AVATAR:
        AVATAR.dizer(texto, 10)
    _falar_comentario(texto, esperar=60, contexto="li para ele as mensagens que chegaram:\n" + desc)


SIM = re.compile(r"\b(sim|confirmo|confirma|pode|manda|isso|claro|bora|ok|beleza|faz|liga)\b")


def _ler_resposta(modo_texto: bool, apertar_enter: bool) -> str:
    """A resposta dele a uma pergunta dela (confirmação), venha do teclado, do microfone ou do app."""
    try:
        if modo_texto and ponte_chat._ligada:
            print("Você: ", end="", flush=True)
            r = ENTRADA.get()
            return str(r or "")
        if modo_texto:
            return input("Você: ")
        if apertar_enter:
            input("[Enter para responder] ")
        return ouvir()
    except (EOFError, KeyboardInterrupt):
        return ""


def fazer_acoes(modo_texto: bool, apertar_enter: bool, nivel: int = 0) -> None:
    """Executa o que o cérebro pediu. Ligar e SMS só depois de você confirmar."""
    global _tipo_forcado
    def perguntar_por_voz(texto: str, tipo: str) -> str:
        falar(texto + (" Sim ou não?" if tipo == "confirmar" else ""))
        resp = _ler_resposta(modo_texto, apertar_enter)
        if resp and not _veio_digitado:
            ponte_chat.registrar("voce", resp)
        if not modo_texto:
            print(f"Você: {resp}")
        if tipo != "confirmar":
            return resp
        ok = SIM.search(acoes.sem_acento(resp)) and not re.search(r"\bnao\b", acoes.sem_acento(resp))
        return "sim" if ok else "nao"
    acoes.PERGUNTAR = perguntar_por_voz
    pedidos = list(PENDENTES)
    PENDENTES.clear()
    for nome, args in pedidos:
        print(f"  [ação] {nome} {' | '.join(args)}")
        ponte_chat.status(f"ação: {nome}")
        args, quem, erro = acoes.resolver_contato(nome, args)  # "liga pra Maria" -> número da agenda
        if erro:
            falar(erro)
            continue
        if quem and nome == "whatsapp":
            falar(f"Abrindo a conversa com {quem}.")
        if nome in acoes.PERIGOSAS:
            if nome == "terminal":  # o comando aparece na tela; ela só pergunta
                print(f"\n  [comando que ela quer rodar]\n    $ {' | '.join(args)}\n")
                falar("Posso rodar o comando que está na tela? Diz sim ou não.")
            else:
                falar(f"Confirma: {acoes.descrever(nome, args, quem)}?")
            resposta = _ler_resposta(modo_texto, apertar_enter)
            if resposta and not _veio_digitado:
                ponte_chat.registrar("voce", resposta)
            if not modo_texto:
                print(f"Você: {resposta}")
            if not SIM.search(acoes.sem_acento(resposta)) or re.search(r"\bnao\b", acoes.sem_acento(resposta)):
                falar("Cancelado.")
                continue
        if AVATAR:  # ela "mexe no celular" na tela enquanto faz
            AVATAR.reagir("notificacao" if nome == "notificacoes" else "usando_celular", 2.5)
        if nome == "melhorar_se":
            falar("Vou abrir meu próprio código. Te mostro a mudança antes de aplicar.")
        if nome in acoes.PARA_O_CEREBRO:
            falar({"pesquisar_web": "Deixa eu pesquisar.", "ler_site": "Vou ler.", "celular": "Deixa comigo.",
                   "aprender_tarefa": "Vou aprender fazendo, e confirmo cada passo com você."}.get(nome, "Vou ver aqui."))
        resultado = acoes.executar(nome, args)
        if resultado and nome in acoes.PARA_O_CEREBRO:
            # o resultado volta para o cérebro, que responde (e pode aprender com ele)
            if AVATAR:
                AVATAR.estado("pensando")
            _tipo_forcado = memoria_tarefa.ACAO_TIPO.get(nome, "pesquisa")
            resposta = pensar(f"(Resultado de {nome} {' | '.join(args)}:\n{resultado[:7000]}\n)\n"
                              "Responda ao que ele pediu com base nisso, curto e falado, com suas palavras "
                              "(resuma, não leia trechos longos). Diga de onde tirou se tiver fonte. "
                              "Se aprendeu algo que vale guardar, use as marcações.")
            falar(resposta)
            if PENDENTES and nivel < 2:
                fazer_acoes(modo_texto, apertar_enter, nivel + 1)
        elif resultado:
            falar(resultado)


if __name__ == "__main__":
    main()

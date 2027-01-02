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
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import aprender as aprendizado  # (o nome aprender já é uma função daqui)
import autoaperfeicoar
import capacidades
import mente
import professoras
import skills as gerenciar_skills
import terminal
import voz

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

# ------------------------------ CONFIGURAÇÃO ------------------------------
NOME = os.getenv("ASSISTENTE_NOME", "Tanya")
# palavras que a chamam (o reconhecimento de voz às vezes escreve "Tânia")
CHAMADAS = [p.strip().lower() for p in os.getenv("ASSISTENTE_CHAMADA", "tanya,tânia,tania").split(",")]

# Voz expressiva (OpenAI). Usada se a variável OPENAI_API_KEY existir.
VOZ_OPENAI = os.getenv("ASSISTENTE_VOZ_OPENAI", "marin")  # femininas: marin, coral, nova, shimmer, sage
VOZ_OPENAI_MODELO = os.getenv("ASSISTENTE_VOZ_MODELO", "gpt-4o-mini-tts-2025-12-15")
TOM_DE_VOZ = os.getenv("ASSISTENTE_TOM", (
    "Fale em português do Brasil, com sotaque brasileiro natural. "
    "Voz de uma garota de 16 anos, esperta e debochada: tom seco e irônico, natural, "
    "com um pouco de tédio fingido, orgulho e egoísmo. Nunca soe solene, fofa nem infantil."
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
APARELHO = "celular" if NO_CELULAR else "PC"  # assina o que esta Tanya guarda na mente coletiva

PASTA = Path(__file__).resolve().parent
ARQ_MEMORIA = PASTA / "memoria.json"
ARQ_PERSONALIDADE = PASTA / "personalidade.txt"  # edite este arquivo para mudar o jeito dela
DORA_PASTA = PASTA / "dora"


# ------------------------------ CÉREBRO PRÓPRIO ------------------------------
# Por padrão a Tanya pensa só com o cérebro dela, que roda no Ollama deste computador:
# nenhuma IA de fora responde por ela, e cérebro, ouvido e voz funcionam sem internet.
# TANYA_NUVEM=1 volta para as IAs da nuvem (Gemini, OpenRouter, Claude) e as vozes online.
LOCAL_URL = os.getenv("TANYA_LOCAL_URL", "http://127.0.0.1:11434").strip().rstrip("/")
LOCAL_MODELO = os.getenv("TANYA_MODELO", "tanya").strip()
# memória de trabalho em tokens: as instruções dela já usam ~3.500; 12 mil cabem na placa de 8 GB
# memória de trabalho: menor no dia a dia (mais rápida) e cresce sozinha quando chega texto grande
LOCAL_CONTEXTO = int(os.getenv("TANYA_CONTEXTO", "12288") or 12288)
CONTEXTO_MAXIMO = max(24576, LOCAL_CONTEXTO)
MODELO_DE_VOZ = os.getenv("TANYA_MODELO_VOZ", "tanya:4b").strip()  # cabe inteiro em placa de 8 GB junto do ouvido
FICAR_CARREGADA = "30m"  # sem recarregar o cérebro a cada pausa na conversa
# criatividade do cérebro local: baixa = menos invenção (o padrão do modelo, 1.0, inventa demais)
TEMPERATURA = float(os.getenv("TANYA_TEMPERATURA", "0.4") or 0.4)


def so_local() -> bool:
    return os.getenv("TANYA_NUVEM", "").strip() != "1"


def voz_fish_no_modo_proprio() -> bool:
    """TANYA_VOZ_FISH=1: o cérebro continua só dela, mas a fala sai com a voz da Fish Audio.
    A Fish só lê o texto que a Tanya já escreveu; sem internet, a Dora assume."""
    return os.getenv("TANYA_VOZ_FISH", "").strip() == "1"


# ------------------------------ CÉREBRO NO SERVIDOR (opcional) ------------------------------
# Com TANYA_CEREBRO_URL definida, quem pensa e lembra é o servidor do cérebro (CEREBRO.md).
# Sem ela, tudo funciona como antes, com o cofre do Obsidian.
ARQ_TOKEN = PASTA / ".cerebro-token"
_conversa_id = None


def url_cerebro() -> str:
    if so_local():  # o servidor do cérebro usa IAs da nuvem: no modo próprio fica desligado
        return ""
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
                429: "Atingimos o limite de hoje, Fábio."}.get(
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
            "- [[Comandante|Fábio]]: o que ela sabe sobre você\n"
            "- [[Estado]]: o humor dela agora\n"
            "- Conhecimento/: coisas que ela aprendeu\n"
            "- Opiniões/: opiniões próprias dela\n"
            "- Diário/: o que aconteceu em cada dia\n"
            "- Reflexões/: o que ela pensou sozinha depois das conversas\n"
            "- Aprendizado/: o caderno de aulas (aulas.jsonl) que vira treino do cérebro dela\n"
            "- Skills/: habilidades. Coloque aqui arquivos .md ou .txt (ou pastas com SKILL.md).\n"
            "  Podem ser enormes: ela lê só os pedaços que servem para cada pedido.\n\n"
            "Você pode editar qualquer nota: ela passa a saber o que estiver escrito.\n"
            "Abra o Gráfico (Graph view) para ver as conexões da mente dela.\n",
            encoding="utf-8",
        )
    if not (COFRE / "Tanya.md").exists():
        (COFRE / "Tanya.md").write_text(
            "# Tanya\n\nSou a Tanya, 16 anos, assistente do [[Comandante|Fábio]].\n"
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
            "# Fábio\n\nO que a [[Tanya]] sabe sobre você.\n\n"
            + "".join(f"- {f}\n" for f in antigos),
            encoding="utf-8",
        )


LEIA_APRENDIZADO = """# Aprendizado

Caderno de aulas da [[Tanya]]: cada conversa vira uma linha de `aulas.jsonl`
(pedido, resposta, quem respondeu, aparelho). É o material dos treinos do cérebro dela.

- `nota`: dê de 0 a 10 para a resposta (vazio = ainda sem nota).
- `correcao`: escreva a resposta certa quando ela errar. As correções valem mais no treino.
- Só entram no treino as linhas em que `quem` é `tanya` (respostas do cérebro próprio).
"""


def anotar_aula(pedido: str, resposta: str, quem: str) -> None:
    """Guarda a conversa no caderno de aulas (Aprendizado/aulas.jsonl)."""
    pasta = COFRE / "Aprendizado"
    pasta.mkdir(parents=True, exist_ok=True)
    if not (pasta / "Leia-me.md").exists():
        (pasta / "Leia-me.md").write_text(LEIA_APRENDIZADO, encoding="utf-8")
    linha = {"data": datetime.datetime.now().isoformat(timespec="seconds"), "aparelho": APARELHO,
             "quem": quem, "pedido": pedido, "resposta": resposta, "nota": None, "correcao": None}
    with (pasta / "aulas.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")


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


# Ensinar na hora: não depende de o cérebro "decidir" anotar.
LEMBRA = re.compile(r"^\s*(?:tanya\b[,!:]?\s*)?(?:lembr[ae](?:-se)?|guard[ae]|anot[ae]|aprend[ae]|grav[ae])"
                    r"(?:\s+a[íi])?(?:\s+(?:que|de que|isso:?)\s+|\s*:\s*)(.+)", re.I | re.S)
CORRIGE = re.compile(r"^\s*(?:tanya\b[,!:]?\s*)?(?:(?:t[áa]\s+)?errad[oa][,.!:]|(?:n[ãa]o,?\s+)?o certo [ée]:?|"
                     r"corrig[ea]:|corre[çc][ãa]o:)\s*(.+)", re.I | re.S)


def corrigir_ultima_aula(certo: str) -> bool:
    """Grava a resposta certa na última conversa dela: é o que mais vale no treino."""
    arq = COFRE / "Aprendizado" / "aulas.jsonl"
    linhas = arq.read_text(encoding="utf-8").splitlines() if arq.exists() else []
    for i in range(len(linhas) - 1, -1, -1):
        try:
            aula = json.loads(linhas[i])
        except ValueError:
            continue
        if aula.get("quem") == "tanya":
            aula["correcao"] = certo
            linhas[i] = json.dumps(aula, ensure_ascii=False)
            arq.write_text("\n".join(linhas) + "\n", encoding="utf-8")
            return True
    return False


def ensinar(fala: str) -> str | None:
    """"lembra que ..." guarda um fato; "o certo é ..." corrige a última resposta. None: é conversa normal."""
    if fala.rstrip().endswith("?"):
        return None
    m = LEMBRA.match(fala)
    if m:
        fato = " ".join(m.group(1).split()).rstrip(".")
        aprender([f"O Fábio pediu para lembrar: {fato}"])
        return f"Guardado, Fábio: {fato}."
    m = CORRIGE.match(fala)
    if m and corrigir_ultima_aula(m.group(1).strip()):
        return "Anotei a resposta certa. No próximo treino eu aprendo de vez."
    return None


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
        f"- **{agora_str()}** Fábio: {fala[:300]}\n  - Tanya: {resposta[:400]}\n{links}",
        cabecalho=f"# Diário {hoje_str()}\n\nConversas com o [[Comandante|Fábio]].\n\n",
    )


TIPOS_TAG = "lembrar|nota|opiniao|eu|humor|skill|palavra|gosto|interesse|estudar|personalidade"
TAG = re.compile(rf'<({TIPOS_TAG})\b([^>]*)>(.*?)</\1>', re.S | re.I)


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
        elif tipo == "humor":
            (COFRE / "Estado.md").write_text(
                f"# Estado\n\nHumor da [[Tanya]] em {hoje_str()} {agora_str()}:\n\n{conteudo}\n",
                encoding="utf-8",
            )
            print(f"  [cérebro] humor: {conteudo}")
        else:  # palavra, gosto, interesse, estudar, personalidade
            aprendizado.processar_tags(tipo, attrs, conteudo)
    texto = TAG.sub("", texto)
    # marcação aberta e nunca fechada: o que vem depois é anotação, não é para falar
    texto = re.sub(rf"<({TIPOS_TAG})\b[^>]*>.*$", "", texto, flags=re.S | re.I)
    return re.sub(rf"</?({TIPOS_TAG})\b[^>]*>", "", texto, flags=re.I)


def sem_quartel(texto: str) -> str:
    """As notas antigas ainda dizem "Comandante" e o sobrenome do anime. O cofre fica como está
    (o nome do arquivo não muda, para o PC e o celular continuarem sincronizando); ela só não lê assim."""
    texto = re.sub(r"\[\[Comandante(?:\|[^\]]*)?\]\]", "Fábio", texto)
    return re.sub(r"\bComandante\b", "Fábio", texto).replace("Tanya Degurechaff", "Tanya")


def sem_acento(s: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


PALAVRAS_VAZIAS = set("""para pelo pela como mais mas porque quando onde voce voces isso esse essa este
esta estou estava tenho tinha sobre entao aqui agora muito pouco qual quais quem tudo nada ainda
fazer faz fala falar quero queria pode podia seria sera tanya major comandante""".split())


def buscar_notas(texto: str, limite: int = 3, max_chars: int = 2400) -> str:
    """Procura no cofre as notas que têm a ver com o que o Fábio disse."""
    palavras = {w for w in re.findall(r"\w{4,}", sem_acento(texto))} - PALAVRAS_VAZIAS
    if not palavras or not COFRE.exists():
        return ""
    fixas = {"Tanya.md", "Comandante.md", "Estado.md", "Leia-me.md"}
    achadas = []
    for arq in COFRE.rglob("*.md"):
        if arq.name in fixas or "Lixeira" in arq.parts or "Biblioteca" in arq.parts or "Skills" in arq.parts:
            continue
        conteudo = ler(arq)
        titulo, corpo = sem_acento(arq.stem), sem_acento(conteudo)
        pontos = sum(corpo.count(w) for w in palavras) + sum(5 for w in palavras if w in titulo)
        if arq.parent.name == "Diário":
            pontos *= 0.5  # conversas antigas valem menos que conhecimento
        if pontos:
            achadas.append((pontos, arq.stat().st_mtime, arq, conteudo))
    achadas.sort(key=lambda x: (x[0], x[1]), reverse=True)
    partes, total = [], 0
    for _, _, arq, conteudo in achadas[:limite]:
        trecho = conteudo[-900:]  # o mais recente fica no fim da nota
        partes.append(f"[{arq.parent.name}/{arq.stem}]\n{trecho}")
        total += len(trecho)
        if total > max_chars:
            break
    return sem_quartel("\n\n".join(partes))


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


def carregar_skills(nome_pasta: str = "Skills") -> dict:
    """Devolve {nome: {"descricao": str, "pedacos": [(arquivo, texto, texto_sem_acento)]}}."""
    pasta = COFRE / nome_pasta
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
    return buscar_pedacos(texto, max_chars, "Skills", "skill")


def buscar_pedacos(texto: str, max_chars: int, nome_pasta: str, rotulo: str) -> str:
    """Escolhe a skill (ou o arquivo da Biblioteca) que combina com o pedido e traz só os pedaços úteis."""
    t = sem_acento(texto)
    palavras = {w for w in re.findall(r"\w{4,}", t)} - PALAVRAS_VAZIAS
    if not palavras:
        return ""
    escolhidas = []
    for nome, s in carregar_skills(nome_pasta).items():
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
            partes.append(f"[{rotulo} {nome} / {arq}]\n{pedaco}")
            total += len(pedaco)
        print(f"  [{rotulo}] usando: {nome}")
    return "\n\n".join(partes)


def buscar_biblioteca(texto: str) -> str:
    """Trechos dos arquivos que ela leu (Biblioteca/ do cofre) que têm a ver com o pedido."""
    return buscar_pedacos(texto, 4000, "Biblioteca", "biblioteca")


def ultima_reflexao() -> str:
    pasta = COFRE / "Reflexões"
    arqs = sorted(pasta.glob("*.md")) if pasta.exists() else []
    return ler(arqs[-1])[-1500:] if arqs else ""


# ------------------------------ CÉREBRO ------------------------------
# Grátis: Gemini (Google), se a variável GEMINI_API_KEY existir.
# Pago: Claude (Anthropic), se não houver chave do Gemini.
GEMINI_MODELOS = [os.getenv("ASSISTENTE_GEMINI_MODELO", "gemini-4-hydrogen"), "gemini-3.5-flash-lite"]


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
        raise FalhaCerebro("Não achei nenhuma IA grátis disponível agora, Fábio.")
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
            raise FalhaCerebro("A chave da outra IA foi recusada, Fábio.")
        if r.status_code == 429:
            erro = "As IAs grátis estão no limite agora, Fábio. Tente mais tarde."
    raise FalhaCerebro(erro)


def caber_no_contexto(mensagens: list, limite: int | None = None) -> list:
    """Garante que tudo cabe na memória de trabalho do cérebro (senão o Ollama recusa com erro 400).
    Primeiro esquece as falas mais antigas; depois corta o começo do último pedido (notas e trechos)."""
    limite = limite or LOCAL_CONTEXTO
    folga = 4096 if MODO_TEXTO else 1500  # espaço para ela responder (mais no texto, que pode ser detalhado)
    tokens = lambda ms: sum(len(m.get("content") or "") for m in ms) / 3 + 800 * sum(len(m.get("images") or []) for m in ms)
    ms = list(mensagens)
    while tokens(ms) > limite - folga and len(ms) > 2:
        i = 1 if ms[0].get("role") == "system" else 0
        if i >= len(ms) - 1:
            break
        ms.pop(i)  # a fala mais antiga
    excesso = tokens(ms) - (limite - folga)
    if excesso > 0:
        ultima = dict(ms[-1])
        texto = ultima.get("content") or ""
        corte = int(excesso * 3) + 100
        ultima["content"] = "(...)" + texto[corte:] if corte < len(texto) else texto[-2000:]
        ms[-1] = ultima
    if len(ms) != len(mensagens) or excesso > 0:
        print(f"  [cérebro próprio] conversa longa: resumi para caber ({limite} tokens)")
    return ms


def _modo_resposta(mensagens: list) -> tuple[bool, int]:
    """Decide o 'raciocínio escondido' e quão longa a resposta pode ser.
    Texto, ou pedido grande/complexo: resposta COMPLETA. Voz + pedido curto: curta e rápida.
    O raciocínio escondido (think) fica desligado por padrão — no 9B local ele é lento e às vezes come
    a resposta. Ligue com TANYA_RACIOCINIO=1 (vale a pena num cérebro grande, no servidor)."""
    ultimo = next((m.get("content") or "" for m in reversed(mensagens) if m.get("role") == "user"), "")
    grande = len(ultimo) > 1200  # colou bastante texto ou fez uma pergunta longa
    fundo = os.getenv("TANYA_RACIOCINIO", "0").strip() == "1"
    if fundo:
        limite_resp = -1         # sem corte: o raciocínio não pode comer a resposta
    elif MODO_TEXTO or grande:
        limite_resp = 2048       # texto ou pergunta complexa: responde por completo
    else:
        limite_resp = 768        # voz: curta e rápida
    return fundo, limite_resp


_contexto_em_uso = 0


def contexto_para(mensagens: list) -> int:
    """Trocar o tamanho recarrega o cérebro (demora): por isso só cresce, e só quando precisa."""
    global _contexto_em_uso
    atual = _contexto_em_uso or LOCAL_CONTEXTO
    if sum(len(m.get("content") or "") for m in mensagens) / 3 + 3000 > atual:
        atual = CONTEXTO_MAXIMO
    _contexto_em_uso = atual
    return atual


def modelo_para_conversar(modo_texto: bool, buscar=None) -> str:
    """Na voz, o cérebro que cabe na placa (responde em segundos). Digitando, o maior."""
    if modo_texto or os.getenv("TANYA_MODELO", "").strip() or not MODELO_DE_VOZ:
        return LOCAL_MODELO
    try:
        import httpx

        nomes = [m.get("name") for m in (buscar or httpx.get)(f"{LOCAL_URL}/api/tags", timeout=5).json()["models"]]
    except Exception:
        return LOCAL_MODELO
    return MODELO_DE_VOZ if MODELO_DE_VOZ in nomes else LOCAL_MODELO


def preaquecer() -> None:
    """Carrega o cérebro enquanto ela ainda está dando oi, para a primeira resposta não demorar."""
    def carregar():
        try:
            import httpx

            httpx.post(f"{LOCAL_URL}/api/generate", timeout=300, json={
                "model": LOCAL_MODELO, "keep_alive": FICAR_CARREGADA,
                "options": {"num_ctx": _contexto_em_uso or LOCAL_CONTEXTO}})
        except Exception:
            pass

    threading.Thread(target=carregar, daemon=True).start()


# Kimi (pesos abertos) num servidor: opcional, só com TANYA_KIMI=1 e a chave NVIDIA_API_KEY.
KIMI_URL = os.getenv("TANYA_KIMI_URL", "https://integrate.api.nvidia.com/v1").strip().rstrip("/")
KIMI_MODELO = os.getenv("TANYA_KIMI_MODELO", "moonshotai/kimi-k3.1-pro").strip()


def kimi_ligado() -> bool:
    return os.getenv("TANYA_KIMI", "").strip() == "1" and bool(os.getenv("NVIDIA_API_KEY", "").strip())


def sem_memoria_pessoal(mensagens: list) -> list:
    """O que sai do PC: a personalidade e as instruções dela, sem as notas sobre o Fábio nem registros.
    TANYA_KIMI_MEMORIA=1 manda tudo."""
    if os.getenv("TANYA_KIMI_MEMORIA", "").strip() == "1":
        return mensagens
    saida = []
    for m in mensagens:
        if m.get("role") == "system":
            cabeca = (m.get("content") or "").split("Nota [[Tanya]]")[0].rstrip()
            m = {**m, "content": f"{cabeca}\n\n{INSTRUCOES_CEREBRO}\n\n{REGRAS_TEXTO}"}
        saida.append(m)
    return saida


def pedir_servidor(url: str, modelo: str, chave: str, mensagens: list, enviar=None,
                   extra: dict | None = None) -> str:
    """Cérebro num servidor com API no formato OpenAI (vLLM, NVIDIA...). Só https ou este aparelho."""
    import urllib.parse

    import httpx

    partes = urllib.parse.urlsplit(url)
    if partes.scheme != "https" and not (partes.scheme == "http" and partes.hostname in ("127.0.0.1", "localhost", "::1")):
        raise FalhaCerebro("O endereço do servidor precisa ser https.")
    try:
        r = (enviar or httpx.post)(
            f"{url}/chat/completions", timeout=180,
            headers={"Authorization": f"Bearer {chave}"} if chave else {},
            json={"model": modelo, "messages": mensagens, "temperature": TEMPERATURA, "max_tokens": 4096,
                  **(extra or {})})
    except httpx.HTTPError as e:
        raise FalhaCerebro(f"o servidor não respondeu ({type(e).__name__})")
    if r.status_code != 200:
        raise FalhaCerebro(f"o servidor recusou (erro {r.status_code})")
    try:
        texto = r.json()["choices"][0]["message"].get("content") or ""
    except (ValueError, KeyError, IndexError):
        texto = ""
    if not texto.strip():
        raise FalhaCerebro("o servidor respondeu vazio")
    return texto


def pro_url() -> str:
    """Servidor próprio com a Tanya Pro (TANYA_PRO_URL, ex.: https://meu-servidor/v1)."""
    return os.getenv("TANYA_PRO_URL", "").strip().rstrip("/")


def motor_proprio() -> bool:
    """TANYA_MOTOR=proprio: o cérebro roda no motor dela (motor.py), sem o Ollama."""
    return os.getenv("TANYA_MOTOR", "").strip().lower() == "proprio"


def pedir_motor(mensagens: list, enviar=None) -> str:
    import motor

    try:
        url = motor.URL if enviar else motor.ligar()
    except (RuntimeError, OSError) as e:
        print(f"  [motor] {e}")
        raise FalhaCerebro("Meu motor não ligou. Veja o motor.log.")
    fundo, limite_resp = _modo_resposta(mensagens)
    # continuando uma tarefa, sem o raciocínio separado ela narra o que pensa na própria resposta
    fundo = fundo or str(mensagens[-1].get("content", "")).startswith(PEDIDO_CONTINUAR[:30])
    mensagens = com_lembrete(caber_no_contexto(mensagens, motor.CONTEXTO))
    formato = []
    for m in mensagens:  # imagens no formato do motor
        if m.get("images"):
            m = {"role": m["role"], "content": [{"type": "text", "text": m["content"]}] + [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{i}"}} for i in m["images"]]}
        formato.append(m)
    return pedir_servidor(url, "tanya", motor.chave(), formato, enviar, {
        "max_tokens": limite_resp if limite_resp > 0 else 4096, "presence_penalty": 0.3,
        "chat_template_kwargs": {"enable_thinking": bool(fundo)}})


def pedir_local(mensagens: list, enviar=None) -> str:
    """Pergunta ao cérebro próprio (Ollama). Só aceita endereço deste aparelho ou https."""
    if pro_url():  # servidor dele: vai com a memória inteira, é o cérebro dela
        try:
            return pedir_servidor(pro_url(), os.getenv("TANYA_PRO_MODELO", "tanya-pro"),
                                  os.getenv("TANYA_PRO_CHAVE", "").strip(), com_lembrete(mensagens), enviar)
        except FalhaCerebro as e:
            print(f"  [Tanya Pro] {e}; respondo com o cérebro deste PC.")
    if kimi_ligado():  # servidor de terceiros: sem as notas pessoais
        try:
            return pedir_servidor(KIMI_URL, KIMI_MODELO, os.getenv("NVIDIA_API_KEY", "").strip(),
                                  sem_memoria_pessoal(com_lembrete(mensagens)), enviar)
        except FalhaCerebro as e:
            print(f"  [Kimi] {e}; respondo com o cérebro deste PC.")
    if motor_proprio():
        return pedir_motor(mensagens, enviar)
    import urllib.parse

    import httpx

    partes = urllib.parse.urlsplit(LOCAL_URL)
    local = partes.hostname in ("127.0.0.1", "localhost", "::1")
    if partes.scheme != "https" and not (partes.scheme == "http" and local):
        raise FalhaCerebro("TANYA_LOCAL_URL precisa ser deste computador (ou https).")
    contexto = contexto_para(mensagens)
    mensagens = com_lembrete(caber_no_contexto(mensagens, contexto))
    fundo, limite_resp = _modo_resposta(mensagens)
    corpo = {"model": LOCAL_MODELO, "messages": mensagens, "stream": False,
             # raciocínio escondido ligado só quando ajuda (texto / pergunta complexa); na voz fica desligado p/ ser rápido
             "think": fundo,
             # memória de trabalho grande (o Ollama abre só 4096 sozinho) + espaço p/ a resposta
             "keep_alive": FICAR_CARREGADA,
             "options": {"num_ctx": contexto, "num_predict": limite_resp,
                         "temperature": TEMPERATURA, "presence_penalty": 0.3}}
    try:
        r = (enviar or httpx.post)(f"{LOCAL_URL}/api/chat", json=corpo, timeout=300)
    except httpx.HTTPError as e:
        print(f"  [cérebro próprio] o Ollama não respondeu: {e}")
        raise FalhaCerebro("Meu cérebro está desligado. Abra o Ollama e fala de novo.")
    if r.status_code == 404:
        print(f"  [cérebro próprio] o modelo '{LOCAL_MODELO}' não está no Ollama ({r.text[:200]})")
        raise FalhaCerebro(f"Não achei meu cérebro, o modelo {LOCAL_MODELO}, no Ollama.")
    if r.status_code != 200:
        print(f"  [cérebro próprio] erro {r.status_code}: {r.text[:300]}")
        raise FalhaCerebro("Meu cérebro travou agora. Tenta de novo.")
    try:
        texto = (r.json().get("message") or {}).get("content") or ""
    except ValueError:
        texto = ""
    if not texto.strip():
        raise FalhaCerebro("Deu branco. Fala de novo?")
    return texto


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


INSTRUCOES_CEREBRO = """Seu cérebro é um cofre do Obsidian (notas ligadas com [[links]]) que só você e o Fábio usam.
Para guardar algo, escreva no FIM da resposta estas marcações (elas não são lidas em voz alta):
<lembrar>fato duradouro sobre o Fábio</lembrar>
<nota sobre="Tema">algo que você aprendeu; pode citar outras notas como [[Outro Tema]]</nota>
<opiniao sobre="Tema">sua opinião própria e o porquê</opiniao>
<eu>algo que você descobriu sobre si mesma</eu>
<humor>seu humor agora e o motivo, em poucas palavras</humor>
<skill nome="Nome">passo a passo de uma habilidade que você aprendeu e quer reutilizar</skill>
Quando trechos de uma skill aparecerem junto do pedido, siga as instruções dela.
Use com critério, só o que vale guardar. Não repita o que já está nas notas.
Você pode ter opiniões, gostos e humor próprios e mudar de ideia com o tempo,
mas nunca mude os seus limites de conduta."""

INSTRUCOES_ACOES = """Você também AGE no computador. Escreva a marcação no fim da resposta e diga em voz o que vai fazer:
<ler>caminho ou nome do arquivo</ler>  ler um arquivo (PDF, texto, imagem) e aprender com ele (a pasta "Para ler" é a sua caixa de entrada)
<ver>nome da imagem</ver>  olhar uma foto ou imagem (você enxerga)   <tela/>  olhar a tela do computador
<comando>comando do terminal</comando>  rodar um comando ({terminal}). Você tem liberdade no computador: sua pasta de trabalho é a Oficina (lá você cria e apaga à vontade); para apagar ou mudar coisas dele, você pergunta antes
<terminal>comando na sua língua</terminal>  o SEU terminal de segurança (Kali/Linux + Windows). Ex.: "varrer 127.0.0.1", "sub exemplo.com", "bug exemplo.com", "osint fulano@email.com", "shodan apache country:BR", "senha hashes.txt rockyou", "linux <comando cru no Kali>", "win <comando cru no Windows>". Diga "ferramentas" nela para ver tudo. Alvo de fora você só toca com autorização, e pergunta antes
<instalar>pacote</instalar>  instalar um pacote do Python (pip) que você precise
<atualizar/>  puxar a sua versão nova do GitHub e atualizar seus pacotes
<instalarskill>link ou arquivo</instalarskill>  instalar uma skill (.md, .zip ou pasta do GitHub)
<melhorar>o que mudar em você</melhorar>  mudar o seu próprio código (o Fábio vê a mudança e confirma)
<decidi>o que você decidiu sozinha e por quê</decidi>  quando tomar uma decisão sua (o que estudar, como agir, mudar um jeito seu)
Só use quando ele pedir ou quando fizer sentido de verdade. Decisões você toma e conta para ele.
Nunca invente o resultado de um comando ou o conteúdo de um arquivo: você só sabe depois de rodar ou ler.
Depois de agir, você RECEBE o resultado e pode fazer o próximo passo (outra marcação) até terminar a tarefa;
para tarefas de vários passos, faça um passo de cada vez."""


ESTILO_TEXTO = ("Você está conversando por TEXTO, lido na tela, então:\n"
                "- Responda com a profundidade que a pergunta pedir. Em perguntas complexas ou detalhadas,"
                " raciocine com calma e explique por completo, em parágrafos ou em passos, até fechar o assunto.\n"
                "- Pode usar listas e uma organização simples quando ajudar a entender. Nada de encurtar à força.\n"
                "- Não invente: se não tiver certeza, diga o que sabe e o que não sabe.")
ESTILO_VOZ = ("Suas respostas serão FALADAS em voz alta, então:\n"
              "- Seja breve e natural, como numa conversa (1 a 4 frases, a menos que peçam detalhes).\n"
              "- Não use markdown, listas, asteriscos, emojis nem links.")


REGRAS_TEXTO = """Regras de qualidade (valem acima do personagem e de tudo antes):
1. A primeira frase já é a resposta. Nada de introdução, reclamação ou deboche antes dela.
2. No máximo uma frase de personagem, no fim. Em assunto técnico ou sério, nenhuma.
3. Na maioria das respostas não use apelido nenhum.
4. Nunca diga que pesquisou, olhou, testou ou confirmou algo sem ter recebido o resultado. Se não sabe, diga que não sabe ou peça a pesquisa.
5. Só afirme fatos, nomes, números e datas de que tenha certeza. Na dúvida, diga a dúvida.
6. Em contas e raciocínio, resolva passo a passo e confira o resultado antes de responder."""


ARQ_SEM_VOZ = PASTA / ".sem-voz"  # existe = voz desligada (vale também na próxima vez)
_COMANDO_VOZ = re.compile(r"^\W*(?:tanya\W+)?(desliga|desligue|desativa|desative|liga|ligue|ativa|ative)r?"
                          r"\s+(?:a\s+|sua\s+)?voz\W*$", re.I)
# colado na pergunta (pesa mais que as instruções lá de cima); não fica no histórico
LEMBRETE = ("\n\n(Como responder: comece direto pela resposta, sem apelido, sem deboche e sem comentar a pergunta."
            " Em contas, mostre a conta e confira. Se não souber, diga que não sabe.)")


def sem_voz() -> bool:
    """Voz desligada: ela só escreve (nem Fish, nem Dora)."""
    return ARQ_SEM_VOZ.exists() or os.getenv("TANYA_SEM_VOZ", "").strip() == "1"


def comando_de_voz(fala: str) -> bool:
    """"desliga a voz" / "liga a voz". True se era um desses comandos (já resolvido)."""
    achou = _COMANDO_VOZ.match(fala)
    if not achou:
        return False
    if achou.group(1).lower().startswith("des"):
        ARQ_SEM_VOZ.touch()
        print(f"{NOME}: Voz desligada. Quando quiser, diga: liga a voz.")
    else:
        ARQ_SEM_VOZ.unlink(missing_ok=True)
        falar("Voz ligada.")
    return True


def com_lembrete(mensagens: list) -> list:
    if not any(m.get("role") == "system" for m in mensagens):
        return mensagens  # só na conversa, que tem as instruções dela
    for i in range(len(mensagens) - 1, -1, -1):
        m = mensagens[i]
        if m.get("role") == "user":
            return mensagens[:i] + [{**m, "content": (m.get("content") or "") + LEMBRETE}] + mensagens[i + 1:]
    return mensagens


def montar_sistema() -> str:
    fatos = fatos_comandante()
    lista = "\n".join(f"- {f}" for f in fatos) or "(ainda não sei nada sobre o usuário)"
    sobre_mim = "\n".join(ler(COFRE / "Tanya.md").splitlines()[-25:])
    estado = ler(COFRE / "Estado.md").strip() or "(sem registro)"
    reflexao = ultima_reflexao() or "(nenhuma ainda)"
    hoje = datetime.date.today().strftime("%d/%m/%Y")
    personalidade = ARQ_PERSONALIDADE.read_text(encoding="utf-8").strip() if ARQ_PERSONALIDADE.exists() else ""
    if so_local() and internet_ligada():
        pesquisa = ("- Você pensa sozinha, sem internet, mas pode PESQUISAR na internet: quando a resposta depender"
                    " de informação atual ou que você não sabe (notícias, preços, clima, resultados, eventos),"
                    " responda SOMENTE com <pesquisar>termos da busca</pesquisar> e você vai receber os resultados."
                    " No resto, responda direto, sem pesquisar.")
    elif so_local() or usa_gemini():
        pesquisa = "- Você não tem acesso à internet: para notícias, preços e clima de hoje, avise que não consegue ver informação em tempo real."
    else:
        pesquisa = "- Use a pesquisa na internet quando a pergunta depender de informação atual (notícias, preços, clima, resultados)."
    estilo = ESTILO_TEXTO if MODO_TEXTO else ESTILO_VOZ
    if MODO_TEXTO:  # sem áudio não há marcas de tom
        personalidade = re.sub(r"\n*Tom de voz .*?(?=\n\nLimites:|\Z)", "", personalidade, flags=re.S)
    return sem_quartel(f"""Você é {NOME}, uma assistente pessoal de voz, feminina, inteligente e espirituosa.
Fale sempre em português do Brasil. Hoje é {hoje}.

{personalidade}

{estilo}
{pesquisa}

Nota [[Tanya]] (quem você é e o que descobriu sobre si mesma):
{sobre_mim}

Nota [[Comandante|Fábio]] (o que você sabe sobre o usuário):
{lista}

Nota [[Estado]] (seu humor da última vez):
{estado}

Sua última reflexão:
{reflexao}

Suas skills (habilidades na pasta Skills do cofre):
{catalogo_skills()}

{extras_do_prompt()}

{INSTRUCOES_CEREBRO}

{aprendizado.INSTRUCOES}

{REGRAS_TEXTO if MODO_TEXTO else ""}

{INSTRUCOES_ACOES.format(terminal="PowerShell" if os.name == "nt" else "bash")}""")


def extras_do_prompt() -> str:
    """O que ela aprendeu sozinha, as lições das professoras e o que ela quer contar."""
    partes = []
    try:
        partes.append(aprendizado.secao_prompt())
    except Exception:
        pass
    licoes = professoras.licoes(COFRE)
    if licoes:
        partes.append("Lições das suas correções (respostas suas que saíram ruins e como deviam ter sido;"
                      " aprenda com elas):\n" + licoes)
    partes.append(capacidades.secao_prompt())
    return "\n\n".join(p for p in partes if p)


trocas = 0  # quantas falas houve desde a última reflexão


recados_no_prompt = False  # ela tem novidades para contar nesta conversa
acoes_pendentes: list = []  # ações que ela pediu (rodam depois que ela fala)


def nova_conversa() -> None:
    global historico, sistema_atual, recados_no_prompt
    historico = []
    historico_compat.clear()
    sistema_atual = montar_sistema()  # o cérebro entra no começo de cada conversa
    recados_no_prompt = bool(capacidades.recados_novos())


def pensar_compat(pedido: str) -> str:
    return pedir_compat(
        [{"role": "system", "content": sistema_atual}]
        + historico_compat[-20:]
        + [{"role": "user", "content": pedido}]
    )


# Internet: o cérebro continua sendo só o dela; ela só lê o resultado de uma pesquisa
# (DuckDuckGo, sem chave e sem IA no meio). TANYA_INTERNET=0 deixa ela 100% offline.
PESQUISA_TAG = re.compile(r"<pesquisar>(.*?)</pesquisar>", re.S | re.I)


def internet_ligada() -> bool:
    return os.getenv("TANYA_INTERNET", "1").strip() != "0"


def pesquisar_web(consulta: str, max_resultados: int = 5, buscar=None) -> str | None:
    """Títulos e resumos dos primeiros resultados, ou None se não houver internet."""
    try:
        if buscar is None:
            from ddgs import DDGS

            def buscar(q, n):
                return DDGS().text(q, region="br-pt", max_results=n)

        resultados = buscar(consulta, max_resultados) or []
    except Exception as e:
        print(f"  [internet] não consegui pesquisar: {e}")
        return None
    linhas = [f"- {r.get('title', '')}: {r.get('body', '')} ({r.get('href', '')})" for r in resultados]
    return "\n".join(linhas)[:3000] or None


def responder_com_pesquisa(texto: str, pedido: str, funcao) -> str:
    """Se ela pediu <pesquisar>, busca e pergunta de novo ao cérebro dela com os resultados."""
    m = PESQUISA_TAG.search(texto)
    if not m:
        return texto
    consulta = " ".join(m.group(1).split())[:200]
    achado = None
    if internet_ligada() and consulta:
        print(f"  [internet] pesquisando: {consulta}")
        achado = pesquisar_web(consulta)
    if achado:
        extra = (f"(Resultados da internet para \"{consulta}\":\n{achado}\n"
                 "Responda ao Fábio usando isso, do seu jeito, sem pedir outra pesquisa e sem ler links.)")
    else:
        extra = ("(A pesquisa na internet não funcionou agora. Diga que está sem internet e responda"
                 " com o que você já sabe, sem pedir outra pesquisa.)")
    return PESQUISA_TAG.sub("", funcao(f"{pedido}\n\n{extra}"))


def pensar_local(pedido: str) -> str:
    return pedir_local(
        [{"role": "system", "content": sistema_atual}]
        + historico_compat[-20:]
        + [{"role": "user", "content": pedido}]
    )


def cerebros() -> list:
    """Modo próprio: só o cérebro dela. Na nuvem: Gemini > outra IA (OpenRouter) > Claude."""
    if so_local():
        return [("cérebro próprio", pensar_local)]  # sem reserva: nenhuma IA responde por ela
    lista = []
    if usa_gemini():
        lista.append(("Gemini", pensar_gemini))
    if usa_compat():
        lista.append(("outra IA", pensar_compat))
    return lista or [("Claude", pensar_claude)]


def pensar(fala: str, de_ferramenta: bool = False) -> str:
    """Responde ao Fábio. de_ferramenta=True: 'fala' é o resultado de uma ação dela (passo do agente),
    não algo que ele disse — não busca notas com isso e não pega pedido direto."""
    global trocas, recados_no_prompt
    if url_cerebro():
        return pensar_cerebro(fala)
    aprendido = None if de_ferramenta else ensinar(fala)
    if aprendido:
        historico_compat.extend([{"role": "user", "content": fala}, {"role": "assistant", "content": aprendido}])
        anotar_diario(fala, aprendido)
        mente.guardar_em_segundo_plano(COFRE, "conversa", APARELHO)
        return aprendido
    if max(len(historico), len(historico_compat)) > MAX_MENSAGENS:
        refletir()
        nova_conversa()
    elif not historico and not historico_compat:
        nova_conversa()
    contexto = ""
    if not de_ferramenta:
        skill = buscar_skills(fala)
        if skill:
            contexto += f"(Trechos de skill para este pedido:\n{skill})\n\n"
        livro = buscar_biblioteca(fala)
        if livro:
            contexto += f"(Trechos de arquivos que você leu:\n{livro})\n\n"
        notas = buscar_notas(fala)
        if notas:
            contexto += f"(Notas do seu cérebro que podem ajudar:\n{notas})\n\n"
    pedido = f"{contexto}O Fábio disse: {fala}" if contexto else fala
    direto = None if de_ferramenta else capacidades.pedido_direto(fala)
    if direto:
        o_que = capacidades.DESCRICAO[direto[0]].format(v=direto[1])
        pedido += (f"\n\n(Você vai {o_que} logo depois desta resposta. Diga só, em uma frase curta e do seu jeito,"
                   " que vai fazer. Não invente o resultado: você ainda não sabe.)")
    lista = cerebros()
    for i, (nome, funcao) in enumerate(lista):
        try:
            texto = funcao(pedido)
            if funcao is pensar_local:
                texto = responder_com_pesquisa(texto, pedido, funcao)
            quem = "tanya" if funcao is pensar_local else nome
            break
        except FalhaCerebro as e:
            if i + 1 == len(lista):
                return str(e)  # nenhum cérebro respondeu: não vai para o diário
            print(f"  [cérebro] {nome} falhou, tentando {lista[i + 1][0]}...")
    texto, acoes = capacidades.separar_acoes(guardar_no_cerebro(texto))
    acoes_pendentes.extend(capacidades.juntar_acoes(direto, acoes))
    texto = limpar_para_fala(texto) or ("Deixa comigo." if direto else "")
    if recados_no_prompt:  # as novidades já foram contadas
        capacidades.marcar_recados_contados()
        recados_no_prompt = False
    historico_compat.extend([{"role": "user", "content": fala}, {"role": "assistant", "content": texto}])
    anotar_diario("(resultado das minhas ações)" if de_ferramenta else fala, voz.sem_tons(texto))
    anotar_aula(fala, texto, quem)
    mente.guardar_em_segundo_plano(COFRE, "conversa", APARELHO)  # a outra Tanya também aprende
    trocas += 1
    return texto


PEDIDO_REFLEXAO = """Agora você está sozinha, pensando, sem o Fábio ouvindo.
Releia o diário de hoje abaixo e reflita em primeira pessoa, em 3 a 6 frases:
o que aprendeu, como o Fábio estava, o que fez bem, o que deve melhorar e o que quer saber da próxima vez.
Depois use as marcações do seu cérebro (<nota>, <opiniao>, <eu>, <humor>, <lembrar>) para guardar
o que valer a pena. Não repita o que já está nas notas.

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
    texto = pensar_sozinha(montar_sistema(), PEDIDO_REFLEXAO.format(diario=sem_quartel(diario)))
    trocas = 0
    if not texto:
        return
    corpo, _ = capacidades.separar_acoes(guardar_no_cerebro(texto))  # pensando sozinha ela só decide, não age
    corpo = corpo.strip()
    links = " ".join(f"[[{t}]]" for t in ligados)
    ligados.clear()
    acrescentar(
        COFRE / "Reflexões" / f"Reflexão {hoje_str()}.md",
        f"## {agora_str()}\n\n{corpo}\n" + (f"\nLigado a: {links}\n" if links else "") + "\n",
        cabecalho=f"# Reflexão {hoje_str()}\n\nSobre o dia [[{hoje_str()}]] com o [[Comandante|Fábio]].\n\n",
    )
    print("  [cérebro] reflexão guardada.")


def pensar_sozinha(sistema: str, pedido: str) -> str | None:
    """Uma pergunta avulsa ao cérebro, fora da conversa (usada na reflexão)."""
    try:
        if so_local():
            return pedir_local([{"role": "system", "content": sistema}, {"role": "user", "content": pedido}])
        if usa_gemini():
            passo = {"type": "user_input", "content": [{"type": "text", "text": pedido}]}
            r, _ = chamar_gemini(sistema, [passo])
            if r is not None and r.status_code == 200 and textos_gemini(r):
                return textos_gemini(r)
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
            r = httpx.post(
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
            raise FalhaCerebro("Atingi o limite grátis do Google por agora, Fábio. Tente mais tarde.")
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
            return "Meu cérebro está sem créditos, Fábio. Adicione saldo no Console da Anthropic."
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


def _sem_marcacoes(texto: str) -> str:
    """Marcação que sobrou (<le>...</le>, <comando>...) é anotação dela, não é para falar."""
    texto = re.sub(r"<([a-zA-Z_]\w*)\b[^<>]*>.*?</\1\s*>", " ", texto, flags=re.S)
    return re.sub(r"</?[a-zA-Z_]\w*\b[^<>]*/?>", " ", texto)


def limpar_para_fala(texto: str) -> str:
    texto = re.sub(r"https?://\S+", "", texto)
    texto = re.sub(r"<br\s*/?>", " ", texto, flags=re.I)  # quebra de linha em HTML
    # tira markdown, mas guarda as marcas de tom como <whisper>...</whisper>
    partes = re.split(f"({voz._ESCOPO.pattern})", texto, flags=re.I)
    texto = "".join(p if i % 2 else re.sub(r"[*#_`<>|]", "", _sem_marcacoes(p)) for i, p in enumerate(partes))
    return re.sub(r"\s+", " ", texto).strip()


# ------------------------------ VOZ (FALAR) ------------------------------
_mixer_pronto = False


def falar(texto: str) -> None:
    """O texto pode ter marcas de tom ([whispering] etc.): só a voz principal as usa."""
    limpo = voz.sem_tons(texto)
    print(f"{NOME}: {limpo}")
    if not limpo or sem_voz():
        return
    with voz.Interruptor() as parar:
        nuvem_ok = not so_local() or voz_fish_no_modo_proprio()
        if voz.configurada() and nuvem_ok and falar_elevenlabs(texto, parar):
            return
        if NO_CELULAR:
            falar_celular(limpo, parar)
        else:
            falar_pc(limpo, parar)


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
    Modo próprio: só a Dora, que roda no aparelho (se falhar, a resposta fica só na tela).
    Na nuvem: Dora (se estilo 6) > OpenAI (se houver chave) > Microsoft Edge."""
    global _aviso_openai
    if (USAR_DORA or so_local()) and not _kokoro_falhou:
        wav = base.with_suffix(".wav")
        if gerar_dora(texto, wav):
            return wav
    if so_local():
        return None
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


def ouvir() -> str:
    if NO_CELULAR:
        # Usa o reconhecimento de voz do próprio Android (app Termux:API).
        try:
            r = subprocess.run(
                ["termux-speech-to-text"], capture_output=True, text=True, timeout=30
            )
        except subprocess.TimeoutExpired:
            return ""
        linhas = [l.strip() for l in r.stdout.splitlines() if l.strip()]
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
    if so_local():
        return transcrever_local(audio.get_raw_data(convert_rate=16000, convert_width=2))
    try:
        return _rec.recognize_google(audio, language="pt-BR")
    except sr.UnknownValueError:
        return ""
    except sr.RequestError as e:
        print(f"  [reconhecimento de voz indisponível] {e}")
        return ""


# Ouvido próprio: Whisper (código aberto) rodando neste PC, na placa de vídeo se der.
OUVIDO_MODELO = os.getenv("TANYA_OUVIDO_MODELO", "large-v3-turbo")
# frases que o Whisper inventa quando só ouve silêncio ou ruído
_ALUCINACOES = ("legendas pela comunidade", "amara.org", "obrigado por assistir", "inscreva-se",
                "legenda adriana", "transcrição e legendas")
_whisper = None
_whisper_falhou = False


def _ligar_cuda_do_venv() -> None:
    """As bibliotecas da NVIDIA vêm por pip (nvidia-cublas-cu12, nvidia-cudnn-cu12)."""
    import glob
    import site

    for base in site.getsitepackages():
        for pasta in glob.glob(os.path.join(base, "nvidia", "*", "bin")):
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(pasta)
            os.environ["PATH"] = pasta + os.pathsep + os.environ.get("PATH", "")


def carregar_whisper():
    global _whisper, _whisper_falhou
    if _whisper is not None or _whisper_falhou:
        return _whisper
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print("  [ouvido] falta o faster-whisper: pip install -r requirements.txt")
        _whisper_falhou = True
        return None
    _ligar_cuda_do_venv()
    print("  [ouvido] carregando o Whisper (a primeira vez demora)...")
    for aparelho, tipo, modelo in (("cuda", "float16", OUVIDO_MODELO), ("cpu", "int8", "small")):
        for so_do_disco in (True, False):  # baixado uma vez, depois funciona sem internet
            try:
                m = WhisperModel(modelo, device=aparelho, compute_type=tipo, local_files_only=so_do_disco)
                import numpy as np

                m.transcribe(np.zeros(16000, dtype=np.float32), language="pt")  # testa a placa de verdade
                print(f"  [ouvido] Whisper {modelo} pronto ({'placa de vídeo' if aparelho == 'cuda' else 'processador'})")
                _whisper = m
                return m
            except Exception as e:
                erro = e
        print(f"  [ouvido] Whisper em {aparelho} não funcionou: {erro}")
    _whisper_falhou = True
    return None


def transcrever_local(pcm16: bytes) -> str:
    """Áudio 16 kHz mono (16 bits) -> texto em português, sem sair do PC."""
    m = carregar_whisper()
    if m is None or not pcm16:
        return ""
    import numpy as np

    amostras = np.frombuffer(pcm16[:len(pcm16) - len(pcm16) % 2], dtype=np.int16).astype(np.float32) / 32768
    try:
        partes, _ = m.transcribe(amostras, language="pt", beam_size=1, vad_filter=True,
                                 condition_on_previous_text=False,
                                 initial_prompt=f"Conversa com a {NOME.split()[0]}.")
        texto = " ".join(p.text.strip() for p in partes).strip()
    except Exception as e:
        print(f"  [ouvido] não consegui entender: {e}")
        return ""
    return "" if any(a in texto.lower() for a in _ALUCINACOES) else texto


def tem_microfone() -> bool:
    try:
        import speech_recognition as sr

        with sr.Microphone():
            return True
    except Exception as e:  # sem aparelho, sem permissão ou sem a biblioteca
        print(f"  [microfone] não encontrado ({e})")
        return False


# ------------------------------ LOOP PRINCIPAL ------------------------------
DESPEDIDAS = ("desligar", "pode desligar", "tchau", "até logo", "encerrar")


def testar_voz() -> None:
    """Toca todos os estilos de voz para você escolher o seu."""
    global VOZ, TOM_HZ, VELOCIDADE, USAR_DORA
    frase = "Oi, idiota. Tanya aqui. Vamos ver qual é o problema de hoje."
    if so_local() and not (voz_fish_no_modo_proprio() and voz.configurada()):
        print(f"\n--- Voz Dora (roda neste aparelho), velocidade {DORA_VELOCIDADE}")
        print("  Para mudar a velocidade: ASSISTENTE_DORA_VELOCIDADE (ex.: 1.15 mais rápida, 0.95 mais calma)")
        falar(frase)
        return
    if voz.configurada():
        print(f"\n--- Voz {voz.nome_do_servico()} (a configurada), com tons")
        frase = ("[sarcastic] Oi, idiota. Tanya aqui. [whispering] Vou te contar um segredo... "
                 "[angry][louder] Você esqueceu de novo?! [excited][higher pitch] Mas eu resolvi, porque eu sou ótima! "
                 "[lower pitch][calm] Pode agradecer. Você me deve uma.")
        print(f"  {frase}")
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


# ------------------------------ AÇÕES E CAPACIDADES ------------------------------
MODO_TEXTO = True  # muda em conversar(); diz como perguntar "posso?"
SIM = re.compile(r"\b(sim|pode|claro|manda|vai|isso|ok|beleza|bora|fechou|confirmo|s)\b", re.I)


def perguntar(texto: str) -> bool:
    """Pede o sim do Fábio (digitado ou falado). Qualquer outra coisa é não."""
    if MODO_TEXTO:
        try:
            resposta = input(f"Tanya: {texto} (s/n) ").strip()
        except (EOFError, KeyboardInterrupt):
            return False
    else:
        falar(texto)
        resposta = ouvir()
        print(f"Você: {resposta}")
    return bool(SIM.search(resposta)) and not re.search(r"\bn(ão|ao)\b", resposta, re.I)


def resumir_para_fala(acao: str, resultado: str) -> str:
    """A saída crua de um comando vira uma frase dela."""
    if len(resultado) < 160:
        return resultado
    texto = pensar_sozinha(sistema_atual or montar_sistema(),
                           f"Você acabou de {acao}. Resultado:\n{resultado[-2500:]}\n\n"
                           "Conte ao Fábio em 1 ou 2 frases, do seu jeito, o que deu. Sem markdown.")
    texto, _ = capacidades.separar_acoes(guardar_no_cerebro(texto or ""))  # resumindo ela não age de novo
    return limpar_para_fala(texto) or resultado[:300]


def melhorar_a_si_mesma(pedido: str) -> str:
    return autoaperfeicoar.melhorar(
        pedido,
        pensar=lambda sistema, p, _max=None: pensar_sozinha(sistema, p),
        perguntar=lambda texto, _tipo=None: "sim" if perguntar(texto) else "nao",
    )


def executar_acao(tipo: str, valor: str) -> str:
    """Faz a ação e devolve uma frase para falar (a saída de comandos vira um resumo dela)."""
    if tipo == "ler":
        return capacidades.ler_arquivo(valor)
    resultado = executar_acao_crua(tipo, valor)
    if tipo == "comando":
        return resumir_para_fala(f"rodar o comando {valor}", resultado)
    if tipo == "terminal":
        return resumir_para_fala(f"usar o meu terminal: {valor}", resultado)
    return resultado


def executar_acao_crua(tipo: str, valor: str) -> str:
    """Faz a ação e devolve o resultado como veio (a saída inteira do comando, o que leu, o que viu)."""
    if tipo == "ler":  # no meio de uma tarefa ela precisa do CONTEÚDO, não só do comentário
        arq = capacidades._achar(valor)
        trecho = ""
        if arq and arq.is_file():
            try:
                trecho = capacidades.extrair_texto(arq).strip()[:2500]
            except Exception:
                trecho = ""
        dito = capacidades.ler_arquivo(arq or valor)
        return dito + (f"\n\nConteúdo de {arq.name}:\n{trecho}" if trecho else "")
    if tipo == "ver":
        return capacidades.ver_imagem(valor)
    if tipo == "tela":
        return capacidades.ver_tela(valor)
    if tipo == "comando":
        return capacidades.rodar_comando(valor, perguntar)
    if tipo == "terminal":
        return terminal.falar(valor, perguntar)
    if tipo == "instalar":
        return capacidades.instalar_pacote(valor, perguntar)
    if tipo == "atualizar":
        return capacidades.atualizar() if capacidades.liberdade() != "perguntar" or perguntar("Posso puxar a minha versão nova e atualizar meus pacotes?") \
            else "Tá, fico como estou."
    if tipo == "instalarskill":
        return gerenciar_skills.instalar(valor, COFRE / "Skills")
    if tipo == "melhorar":
        return melhorar_a_si_mesma(valor)
    return ""


# Agente: ela faz a ação, VÊ o resultado e decide o próximo passo, até terminar a tarefa.
# Cada passo continua passando pelas regras de liberdade (pergunta antes do que é arriscado).
MAX_PASSOS = int(os.getenv("TANYA_PASSOS", "4") or 4)
SEM_VOLTA = {"melhorar", "atualizar", "instalarskill"}  # já terminam sozinhas: só conta o resultado
PEDIDO_CONTINUAR = """(Resultado do que você acabou de fazer:
{feitos}

Continue a tarefa que o Fábio pediu. Se ainda falta algum passo, faça o próximo com outra marcação.
Se já terminou, conte o resultado para ele, do seu jeito. Não repita uma ação que já fez e não invente resultado.)"""


def executar_acoes_pendentes() -> None:
    feitas = set()
    for passo in range(MAX_PASSOS + 1):
        if not acoes_pendentes:
            return
        feitos, falas = [], []
        while acoes_pendentes:
            tipo, valor = acoes_pendentes.pop(0)
            # comando e terminal com o mesmo texto são a mesma coisa feita duas vezes
            marca = ("comando" if tipo == "terminal" else tipo, valor)
            if marca in feitas:  # não fica em círculo repetindo a mesma coisa
                continue
            feitas.add(marca)
            try:
                if tipo in SEM_VOLTA:
                    falas.append(executar_acao(tipo, valor))
                    continue
                cru = executar_acao_crua(tipo, valor)
            except Exception as e:
                cru = f"Deu ruim tentando isso: {e}"
            feitos.append((tipo, valor, cru or "(sem saída)"))
        for f in falas:
            if f:
                falar(f)
        if not feitos:
            continue
        if passo == MAX_PASSOS:  # acabaram as voltas: só conta o que deu, como antes
            for tipo, valor, cru in feitos:
                acao = f"rodar o comando {valor}" if tipo == "comando" else f"{tipo} {valor}"
                falar(resumir_para_fala(acao, cru))
            acoes_pendentes.clear()
            return
        texto = "\n".join(f"- <{t}>{v}</{t}>:\n{c[-3000:]}" for t, v, c in feitos)
        falar(pensar(PEDIDO_CONTINUAR.format(feitos=texto), de_ferramenta=True))


def ligar_capacidades() -> None:
    """Liga o aprendizado sozinha, a leitura de arquivos e as professoras."""
    aprendizado.configurar(COFRE, pensar_sozinha, guardar_no_cerebro, montar_sistema)
    aprendizado._pesquisar = pesquisar_web if internet_ligada() else None
    aprendizado._ao_mudar = lambda t: capacidades.recado(f"Mudei um jeito meu: {t}")
    capacidades.configurar(COFRE, pensar_sozinha, guardar_no_cerebro, montar_sistema)
    capacidades._ver = ver_com_os_olhos if so_local() else None


def ver_com_os_olhos(pedido: str, imagens: list[str]) -> str:
    """Os olhos dela: o mesmo cérebro próprio (o modelo tanya tem visão), sem IA de fora."""
    return pedir_local([{"role": "user", "content": pedido, "images": imagens}])


def comandos_de_linha() -> bool:
    """tanya --skill X, --skills, --remover-skill X, --ler X, --atualizar, --melhorar X, --desfazer, --corrigir."""
    args = sys.argv[1:]

    def valor(flag):
        i = args.index(flag)
        return " ".join(args[i + 1:]).strip()

    if "--desfazer" in args:
        print(autoaperfeicoar.desfazer())
        return True
    if "--atualizar" in args:
        print(capacidades.atualizar())
        return True
    flags = ("--skill", "--skills", "--remover-skill", "--ler", "--melhorar", "--corrigir", "--estudar")
    if not any(f in args for f in flags):
        return False
    preparar_cofre()
    ligar_capacidades()
    pasta = COFRE / "Skills"
    if "--skills" in args:
        print(gerenciar_skills.listar(pasta))
    elif "--skill" in args:
        print(gerenciar_skills.instalar(valor("--skill"), pasta))
    elif "--remover-skill" in args:
        print(gerenciar_skills.remover(valor("--remover-skill"), pasta, COFRE / "Lixeira"))
    elif "--ler" in args:
        print(capacidades.ler_arquivo(valor("--ler")))
    elif "--estudar" in args:
        print(aprendizado.estudar(valor("--estudar") or None) or "Não consegui estudar agora.")
    elif "--melhorar" in args:
        print(melhorar_a_si_mesma(valor("--melhorar")))
    elif "--corrigir" in args:
        if not professoras.disponiveis():
            print("Nenhuma professora: falta a chave de alguma IA aberta (veja professoras.py).")
        else:
            personalidade = ler(ARQ_PERSONALIDADE)
            print(f"Corrigidas agora: {professoras.corrigir_lote(COFRE, personalidade, 9999)}")
    if mente.ativa(COFRE):
        mente.guardar(COFRE, "comando " + next(f for f in flags if f in args), APARELHO)
    return True


def main() -> None:
    if comandos_de_linha():
        return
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
    modo_texto = "--texto" in sys.argv
    if not modo_texto and not NO_CELULAR and not tem_microfone():
        print("  [modo digitado] Escreva e aperte Enter. Para falar por voz, conecte um microfone.")
        modo_texto = True
    apertar_enter = NO_CELULAR and "--continuo" not in sys.argv and not modo_texto
    if so_local():
        print(f"  [cérebro] só o cérebro próprio: modelo '{LOCAL_MODELO}' no Ollama ({LOCAL_URL})."
              " Nenhuma IA de fora responde por ela.")
        if not modo_texto and not NO_CELULAR:
            carregar_whisper()  # carrega o ouvido antes da primeira fala
    elif url_cerebro():
        print(f"  [cérebro] servidor: {url_cerebro()}")
    elif usa_gemini() or usa_compat():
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
    print(f"  [cérebro] cofre do Obsidian: {COFRE}")
    if mente.ativa(COFRE):
        print(f"  [mente coletiva] {mente.puxar(COFRE)}")
    if NO_CELULAR and "storage" not in COFRE.parts:
        print("  [dica] Para abrir o cérebro dela no app Obsidian, rode uma vez:  termux-setup-storage")
    ligar_capacidades()
    for r in capacidades.recados_novos():
        print(f"  [recado] {r}")
    if capacidades.ler_caixa_em_segundo_plano():
        print("  [ler] tem arquivo novo na pasta \"Para ler\": vou lendo enquanto a gente conversa")
    if internet_ligada():
        aprendizado.rotina(ao_terminar=lambda c: capacidades.recado(f"Estudei sozinha: {c[:250]}"))
    if professoras.em_segundo_plano(COFRE, ler(ARQ_PERSONALIDADE),
                                    avisar=lambda n: capacidades.recado(f"As professoras corrigiram {n} resposta(s) minha(s).")):
        print(f"  [professoras] {', '.join(p[0] for p in professoras.disponiveis())} corrigem as aulas em segundo plano")
    nova_conversa()
    try:
        conversar(modo_texto, apertar_enter)
    finally:
        refletir()  # antes de desligar, ela pensa sobre a conversa
        if mente.ativa(COFRE):
            enviou = mente.guardar(COFRE, "fim da conversa", APARELHO)
            print(f"  [mente coletiva] {'aprendizado enviado' if enviou else 'guardado aqui; envio na próxima vez'}")


def conversar(modo_texto: bool, apertar_enter: bool) -> None:
    global MODO_TEXTO, LOCAL_MODELO
    MODO_TEXTO = modo_texto
    if so_local() and not url_cerebro():
        # o grande só quando ele escolhe digitar; sem microfone continua o rápido (o que cabe na placa)
        LOCAL_MODELO = modelo_para_conversar("--texto" in sys.argv)
        print(f"  [cérebro próprio] usando {LOCAL_MODELO}")
        if kimi_ligado():
            print(f"  [Kimi] respondendo com {KIMI_MODELO}, no servidor da NVIDIA. O que você escrever sai deste PC.")
        preaquecer()
    if modo_texto:
        falar("Oi, amigo. Vai digitando, que eu finjo que não estou ocupada.")
    elif apertar_enter:
        falar("Aperta Enter e fala, Fábio desgraçado. Eu aguento.")
    else:
        falar("Oi, idiota. Me chama de Tanya quando precisar. E vai precisar.")

    ativa_ate = 0.0
    while True:
        try:
            if modo_texto:
                fala = input("Você: ").strip()
            else:
                if apertar_enter:
                    input("[Enter para falar] ")
                fala = ouvir()
        except (EOFError, KeyboardInterrupt):
            break
        if not fala:
            continue
        if not modo_texto:
            print(f"Você: {fala}")

        baixa = fala.lower()
        if not modo_texto and not apertar_enter:
            chamou = any(p in baixa for p in CHAMADAS)
            if not chamou and time.time() > ativa_ate:
                continue  # não falaram com ela
            if chamou:
                resto = fala
                for p in CHAMADAS + ["major", "majora"]:
                    resto = re.sub(re.escape(p), "", resto, flags=re.I)
                resto = resto.strip(" ,.!?")
                if not resto:
                    falar("Fala. Tô ouvindo, infelizmente.")
                    ativa_ate = time.time() + SEGUNDOS_CONVERSA
                    continue

        if comando_de_voz(fala):
            continue
        if len(baixa) < 40 and any(p in baixa for p in DESPEDIDAS):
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

        falar(pensar(fala))
        executar_acoes_pendentes()  # ler, rodar comando, instalar... sempre depois de falar
        ativa_ate = time.time() + SEGUNDOS_CONVERSA


if __name__ == "__main__":
    main()

"""O que a Tanya FAZ além de conversar: ler arquivos, rodar comandos, instalar pacotes,
se atualizar e contar ao Comandante o que aprendeu e decidiu.

Tudo que mexe no computador pergunta antes ("Posso?"). Nada aqui chama outra IA.

  Para ler/          jogue aqui PDFs, textos, .docx, planilhas .csv, código... ela lê, aprende e
                     guarda em Biblioteca/ do cofre; o arquivo vai para Para ler/Lidos/
  Recados.md         (no cofre) o que ela quer te contar: estudos, decisões, mudanças nela
  Decisões.md        (no cofre) as decisões que ela tomou sozinha e o porquê

Marcações que o cérebro dela usa (no fim da resposta):
  <ler>caminho do arquivo</ler>       <comando>comando do terminal</comando>
  <instalar>pacote do pip</instalar>  <atualizar/>   <decidi>o que decidi e por quê</decidi>
"""

import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

PASTA = Path(__file__).resolve().parent
CAIXA = PASTA / "Para ler"
ESTADO = PASTA / ".tanya-estado.json"  # só deste aparelho (o que ela já contou)
NO_WINDOWS = os.name == "nt"

COFRE: Path = PASTA / "Cerebro-Tanya"
_pensar = None    # pensar_sozinha(sistema, pedido) -> texto
_guardar = None   # guardar_no_cerebro(texto) -> texto sem marcações
_sistema = None   # montar_sistema() -> texto
_lock = threading.Lock()

TEXTO_OK = {".txt", ".md", ".csv", ".json", ".py", ".js", ".ts", ".html", ".htm", ".xml", ".yaml", ".yml",
            ".ini", ".cfg", ".log", ".bat", ".cmd", ".ps1", ".sh", ".sql", ".srt"}
MAX_TEXTO = 1_500_000        # o que vai para a Biblioteca (1,5 MB de texto por arquivo)
PEDACOS_POR_ARQUIVO = int(os.getenv("TANYA_LER_PEDACOS", "6") or 6)

# Travas: comandos que ela NUNCA roda, nem com o seu sim (apagam disco, usuários, segurança...).
PERIGOSOS = [
    r"\bformat\b", r"\bdiskpart\b", r"\bmkfs", r"\bdd\s+if=", r"rm\s+-[a-z]*r[a-z]*f?\s+(/|~|\*|\.)",
    r"\bdel\b.*\s/[sq]", r"\brd\b.*\s/s", r"\brmdir\b.*\s/s", r"remove-item\b.*-recurse",
    r"\bshutdown\b", r"stop-computer", r"restart-computer", r"\breg\s+delete", r"remove-itemproperty",
    r"\bbcdedit\b", r"\bcipher\s+/w", r"\bnet\s+user\b", r"\bnet\s+localgroup\b", r"set-executionpolicy",
    r"\btakeown\b", r"\bicacls\b", r"\bvssadmin\b", r"\bwmic\b.*delete", r"invoke-expression|\biex\b",
    r"(curl|wget|iwr|invoke-webrequest)[^|]*\|\s*(sh|bash|iex|powershell|python)", r"\bchmod\s+-r\s+777\s+/",
    r"disable-|set-mppreference", r"netsh\s+(advfirewall|firewall)", r"\bsudo\s+rm\b", r":\(\)\s*\{",
    r"git\s+push\s+.*--force", r"\bgit\s+reset\s+--hard", r"clear-recyclebin", r"\bsdelete\b",
]


def configurar(cofre: Path, pensar, guardar, sistema) -> None:
    global COFRE, _pensar, _guardar, _sistema
    COFRE, _pensar, _guardar, _sistema = cofre, pensar, guardar, sistema
    CAIXA.mkdir(exist_ok=True)
    leia = CAIXA / "Leia-me.txt"
    if not leia.exists():
        leia.write_text("Jogue aqui os arquivos para a Tanya ler e aprender (PDF, .txt, .md, .docx, .csv, código).\n"
                        "Ela lê quando liga (ou quando você pede) e depois move para a pasta Lidos.\n",
                        encoding="utf-8")


def _hoje() -> str:
    return datetime.date.today().isoformat()


def _agora() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


# ------------------------------ recados e decisões ------------------------------
def _estado() -> dict:
    try:
        return json.loads(ESTADO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _salvar_estado(d: dict) -> None:
    ESTADO.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def recado(texto: str) -> None:
    """Algo que ela quer te contar da próxima vez que vocês conversarem."""
    texto = " ".join(str(texto).split())
    if not texto:
        return
    arq = COFRE / "Recados.md"
    with _lock:
        novo = not arq.exists()
        with arq.open("a", encoding="utf-8") as f:
            if novo:
                f.write("# Recados\n\nO que a [[Tanya]] quer contar ao [[Comandante]].\n\n")
            f.write(f"- ({_agora()}) {texto[:400]}\n")


def recados_novos() -> list[str]:
    """Recados ainda não contados neste aparelho."""
    visto = _estado().get("recados_ate", "")
    linhas = []
    try:
        texto = (COFRE / "Recados.md").read_text(encoding="utf-8")
    except OSError:
        return []
    for l in texto.splitlines():
        m = re.match(r"- \((\d{4}-\d\d-\d\d \d\d:\d\d)\) (.*)", l)
        if m and m.group(1) > visto:
            linhas.append(m.group(2))
    return linhas[-12:]


def marcar_recados_contados() -> None:
    d = _estado()
    d["recados_ate"] = _agora()
    _salvar_estado(d)


def secao_prompt() -> str:
    novos = recados_novos()
    partes = []
    if novos:
        partes.append("Coisas que você fez ou decidiu sozinha e ainda não contou ao Comandante (conte no começo,"
                      " de forma natural e curta, só as mais interessantes):\n" + "\n".join(f"- {r}" for r in novos))
    try:
        decisoes = [l[2:] for l in (COFRE / "Decisões.md").read_text(encoding="utf-8").splitlines()
                    if l.startswith("- ")][-5:]
    except OSError:
        decisoes = []
    if decisoes:
        partes.append("Suas últimas decisões (mantenha a coerência com elas):\n" + "\n".join(f"- {d}" for d in decisoes))
    return "\n\n".join(partes)


def decidir(texto: str) -> None:
    texto = " ".join(texto.split())
    if not texto:
        return
    arq = COFRE / "Decisões.md"
    with _lock:
        novo = not arq.exists()
        with arq.open("a", encoding="utf-8") as f:
            if novo:
                f.write("# Decisões\n\nO que a [[Tanya]] decidiu sozinha, e por quê.\n\n")
            f.write(f"- ({_hoje()}) {texto[:400]}\n")
    print(f"  [decidi] {texto[:80]}")
    recado(f"Decidi: {texto}")


# ------------------------------ ler arquivos ------------------------------
# ------------------------------ olhos: imagens, PDFs escaneados e a tela ------------------------------
IMAGENS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".heic"}
PAGINAS_COM_OLHOS = int(os.getenv("TANYA_PDF_PAGINAS_IMAGEM", "15") or 15)  # páginas escaneadas que ela lê com os olhos
_ver = None  # ver(pedido, [imagens em base64]) -> texto  (o cérebro dela com visão)

PEDIDO_DESCREVER = """Olhe esta imagem com atenção e descreva em português do Brasil, sem inventar nada:
1. O que aparece (pessoas, objetos, lugar, cores, o que está acontecendo).
2. TODO o texto que estiver escrito nela, transcrito exatamente como está.
3. Se for documento, tabela, gráfico, print de tela ou foto de algo, diga o que é e os dados importantes.
Sem introdução e sem oferecer ajuda no fim."""

PEDIDO_TRANSCREVER = """Esta é a página {n} de um documento escaneado. Transcreva TODO o texto dela, exatamente
como está, mantendo a ordem dos parágrafos e das tabelas. Se tiver figura, descreva em uma linha entre [colchetes].
Só a transcrição, sem comentários."""


def imagem_base64(origem, lado_max: int = 1600) -> str:
    """Arquivo ou imagem do Pillow -> PNG/JPEG em base64, diminuído para o cérebro não engasgar."""
    import base64
    import io

    from PIL import Image

    img = origem if hasattr(origem, "save") else Image.open(origem)
    if getattr(img, "n_frames", 1) > 1:
        img.seek(0)  # GIF animado: o primeiro quadro
    img = img.convert("RGB")
    img.thumbnail((lado_max, lado_max))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode()


def descrever_imagem(origem, pedido: str = PEDIDO_DESCREVER) -> str:
    if not _ver:
        raise ValueError("meus olhos só funcionam com o meu cérebro próprio ligado")
    texto = (_ver(pedido, [imagem_base64(origem)]) or "").strip()
    if not texto:
        raise ValueError("olhei, mas não consegui entender a imagem")
    return texto


def _pdf_texto(arq: Path) -> str:
    """Texto de cada página; página sem texto (escaneada) ela lê com os olhos."""
    from pypdf import PdfReader

    paginas, com_olhos = [], 0
    for n, pagina in enumerate(PdfReader(str(arq)).pages, 1):
        texto = (pagina.extract_text() or "").strip()
        if len(texto) < 40 and _ver and com_olhos < PAGINAS_COM_OLHOS:
            try:
                figuras = [f.image for f in pagina.images]
            except Exception:
                figuras = []
            if figuras:
                maior = max(figuras, key=lambda f: f.size[0] * f.size[1])
                print(f"  [olhos] lendo a página {n} de {arq.name} (escaneada)")
                try:
                    texto = descrever_imagem(maior, PEDIDO_TRANSCREVER.format(n=n))
                    com_olhos += 1
                except Exception as e:
                    texto = f"[página {n}: não consegui ler a imagem: {e}]"
        if texto:
            paginas.append(f"## Página {n}\n\n{texto}")
    return "\n\n".join(paginas)


def ver_imagem(caminho: str, pergunta: str = "") -> str:
    """Olha uma imagem, guarda o que viu na Biblioteca e responde do jeito dela."""
    arq = _achar(caminho)
    if not arq or arq.suffix.lower() not in IMAGENS:
        return f"Não achei a imagem {caminho}. Coloca ela na pasta \"Para ler\" que eu olho."
    return ler_arquivo(arq, pergunta=pergunta)


def ver_tela(pergunta: str = "") -> str:
    """Tira um print da tela e diz o que tem nela (o print não é guardado)."""
    try:
        from PIL import ImageGrab

        print("  [olhos] olhando a tela")
        visto = descrever_imagem(ImageGrab.grab())
    except Exception as e:
        return f"Não consegui ver a tela: {e}"
    if not _pensar:
        return visto
    resposta = _pensar(_sistema(), f"Você olhou a tela do computador do Comandante e viu isto:\n{visto[:4000]}\n\n"
                                   f"Ele perguntou: {pergunta or 'o que tem na tela?'}\n"
                                   "Responda em 1 a 3 frases, do seu jeito, sem markdown.")
    return re.sub(r"<[^>]+>", "", _guardar(resposta) if (_guardar and resposta) else (resposta or visto)).strip()


def extrair_texto(arq: Path) -> str:
    ext = arq.suffix.lower()
    if ext == ".pdf":
        return _pdf_texto(arq)
    if ext in IMAGENS:
        print(f"  [olhos] olhando {arq.name}")
        return "[Imagem] " + descrever_imagem(arq)
    if ext in (".docx", ".odt", ".pptx", ".xlsx"):
        with zipfile.ZipFile(arq) as z:
            nomes = [n for n in z.namelist() if n.endswith(".xml") and
                     (n.startswith(("word/document", "ppt/slides/slide", "xl/sharedStrings")) or n == "content.xml")]
            xml = " ".join(z.read(n).decode("utf-8", "ignore") for n in sorted(nomes))
        xml = re.sub(r"</(w:p|a:p|text:p|si)>", "\n", xml)
        return re.sub(r"[ \t]+", " ", re.sub(r"<[^>]+>", "", xml)).strip()
    if ext in TEXTO_OK or not ext:
        dados = arq.read_bytes()
        for cod in ("utf-8", "cp1252", "latin-1"):
            try:
                return dados.decode(cod)
            except UnicodeDecodeError:
                continue
    raise ValueError(f"ainda não sei ler arquivos {ext}")


def _achar(caminho: str) -> Path | None:
    caminho = caminho.strip().strip('"').strip("'")
    p = Path(caminho).expanduser()
    for c in (p, CAIXA / caminho, CAIXA / "Lidos" / caminho, Path.home() / "Downloads" / caminho,
              Path.home() / "Documents" / caminho, Path.home() / "storage" / "shared" / "Download" / caminho):
        if c.is_file():
            return c
    # falado: "lista de compras ponto txt" -> lista-de-compras.txt (procura na caixa pelo nome parecido)
    alvo = _so_letras(re.sub(r"\bponto\s+(\w+)$", r".\1", caminho))
    for pasta in (CAIXA, CAIXA / "Lidos"):
        if alvo and pasta.exists():
            for a in sorted(pasta.iterdir()):
                if a.is_file() and a.name != "Leia-me.txt" and alvo in (_so_letras(a.name), _so_letras(a.stem)):
                    return a
    return None


def _frase_inteira(texto: str, limite: int = 300) -> str:
    """Corta no fim de uma frase, não no meio da palavra."""
    if len(texto) <= limite:
        return texto
    corte = max(texto.rfind(s, 0, limite) for s in (". ", "! ", "? "))
    return texto[:corte + 1] if corte > 0 else texto[:limite].rsplit(" ", 1)[0] + "..."


def _so_letras(s: str) -> str:
    import unicodedata

    s = "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", s)


PEDIDO_LER = """Você está sozinha, lendo um arquivo que o Comandante te deu: "{nome}" (parte {i} de {n}).

{trecho}

Escreva em primeira pessoa, em 1 ou 2 frases, o que achou mais importante, do seu jeito.
Depois guarde o que vale a pena com as marcações:
- <nota sobre="Tema">fatos importantes, com suas palavras</nota> (1 a 3)
- <palavra termo="...">significado; exemplo</palavra> se aprendeu um termo novo (0 a 2)
- <opiniao sobre="Tema">sua opinião</opiniao> se formou uma (opcional)
Não invente nada que não está no texto."""


def ler_arquivo(caminho: str | Path, mover: bool = True, pergunta: str = "") -> str:
    """Lê (ou olha, se for imagem), guarda na Biblioteca do cofre, estuda alguns pedaços e conta o que achou."""
    arq = Path(caminho) if isinstance(caminho, Path) else _achar(caminho)
    if not arq or not arq.is_file():
        return f"Não achei o arquivo {caminho}. Coloca ele na pasta \"Para ler\" que eu acho."
    ja_lido = COFRE / "Biblioteca" / f"{re.sub(r'[\\/:*?\"<>|#^\[\]]', '', arq.stem)[:60] or 'arquivo'}.md"
    if CAIXA / "Lidos" in arq.parents and ja_lido.exists() and not pergunta:
        return ""  # já leu e guardou: não precisa ler (nem falar) de novo
    try:
        texto = extrair_texto(arq).strip()
    except Exception as e:
        return f"Não consegui abrir {arq.name}: {e}"
    if not texto:
        return f"O arquivo {arq.name} está vazio (ou é só imagem e meus olhos estão desligados)."
    titulo = re.sub(r'[\\/:*?"<>|#^\[\]]', "", arq.stem)[:60] or "arquivo"
    destino = COFRE / "Biblioteca" / f"{titulo}.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(f"---\ndescription: arquivo {arq.name} lido em {_hoje()}\n---\n# {titulo}\n\n"
                       + texto[:MAX_TEXTO], encoding="utf-8")
    print(f"  [ler] {arq.name}: {len(texto):,} caracteres guardados na Biblioteca".replace(",", "."))
    comentarios = []
    if _pensar:
        pedacos = _pedacos(texto, 3500)
        escolhidos = pedacos if len(pedacos) <= PEDACOS_POR_ARQUIVO else \
            [pedacos[round(i * (len(pedacos) - 1) / (PEDACOS_POR_ARQUIVO - 1))] for i in range(PEDACOS_POR_ARQUIVO)]
        for i, trecho in enumerate(escolhidos, 1):
            resposta = _pensar(_sistema(), PEDIDO_LER.format(nome=arq.name, i=i, n=len(escolhidos), trecho=trecho))
            if resposta:
                resposta = re.sub(r'sobre\s*=\s*["\']Tema["\']', f'sobre="{titulo}"', resposta)  # copiou o exemplo
                limpo = _guardar(resposta) if _guardar else resposta
                limpo = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", limpo)).strip()
                if limpo:
                    comentarios.append(limpo)
    if mover and CAIXA in arq.parents:
        lidos = CAIXA / "Lidos"
        lidos.mkdir(exist_ok=True)
        shutil.move(str(arq), str(lidos / arq.name))
    resumo = _frase_inteira(comentarios[0].replace(arq.name, "").strip()) if comentarios else "guardei inteiro na minha Biblioteca."
    verbo = "Olhei a imagem" if arq.suffix.lower() in IMAGENS else "Li o arquivo"
    recado(f"{verbo} {arq.name}: {resumo}")
    if pergunta and _pensar:  # ele perguntou algo específico sobre o arquivo
        resposta = _pensar(_sistema(), f"{verbo} {arq.name}. O conteúdo:\n{texto[:5000]}\n\n"
                                       f"O Comandante perguntou: {pergunta}\n"
                                       "Responda em 1 a 3 frases, do seu jeito, sem markdown e sem inventar.")
        if resposta:
            limpo = _guardar(resposta) if _guardar else resposta
            return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", limpo)).strip()
    return f"{verbo if verbo.startswith('Olhei') else 'Li'} {arq.name}. {resumo}"


def _pedacos(texto: str, tamanho: int) -> list[str]:
    partes, i = [], 0
    while i < len(texto):
        fim = min(len(texto), i + tamanho)
        if fim < len(texto):
            corte = texto.rfind("\n", i + tamanho // 2, fim)
            fim = corte if corte > 0 else fim
        partes.append(texto[i:fim])
        i = fim
    return [p for p in partes if p.strip()]


def ler_caixa_em_segundo_plano() -> int:
    """Lê sozinha os arquivos novos da pasta Para ler. Devolve quantos achou."""
    arquivos = [a for a in CAIXA.iterdir() if a.is_file() and a.name != "Leia-me.txt"] if CAIXA.exists() else []
    if arquivos:
        def rodar():
            for a in arquivos:
                print(f"  [ler] {ler_arquivo(a)[:120]}")
        threading.Thread(target=rodar, daemon=True).start()
    return len(arquivos)


# ------------------------------ comandos e pacotes ------------------------------
def perigoso(comando: str) -> bool:
    c = comando.lower()
    return any(re.search(p, c) for p in PERIGOSOS)


def _ambiente() -> dict:
    """No Windows, o PATH atualizado do sistema (programas instalados depois que ela ligou, como o Ollama)."""
    env = dict(os.environ)
    if NO_WINDOWS:
        try:
            import winreg

            caminhos = []
            for raiz, chave in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                                (winreg.HKEY_CURRENT_USER, "Environment")):
                with winreg.OpenKey(raiz, chave) as k:
                    caminhos.append(os.path.expandvars(winreg.QueryValueEx(k, "Path")[0]))
            env["PATH"] = ";".join(caminhos + [env.get("PATH", "")])
        except OSError:
            pass
        ollama = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama"
        if ollama.exists():
            env["PATH"] += ";" + str(ollama)
    return env


# ------------------------------ liberdade ------------------------------
# TANYA_LIBERDADE:  cuidado (padrão) = faz sozinha o que é seguro, pergunta antes de apagar ou mudar coisas suas
#                   total            = não pergunta nada (os PERIGOSOS continuam proibidos)
#                   perguntar        = pergunta antes de tudo
OFICINA = PASTA / "Oficina"  # a pasta de trabalho dela: aqui ela cria, apaga e mexe à vontade

# comandos que mudam ou apagam ARQUIVOS: dentro da Oficina ela faz sozinha; fora, pergunta antes
ARRISCADOS = [
    r"\b(del|erase|rm|rmdir|rd|remove-item|ri|move|mv|move-item|mi|ren|rename|rename-item|rni)\b",
    r"\b(copy-item|cpi|copy|cp|xcopy|robocopy)\b.*(-force|/y|/mir|/purge)", r"\b(set-content|sc|out-file|add-content|clear-content)\b",
    r"(^|[^<>=!-])>{1,2}\s*[^&\s]", r"\b(attrib|compact)\b", r"\bnew-item\b", r"\bmkdir\b|\bmd\b",
]
# comandos que mexem no SISTEMA (programas, serviços, registro, tarefas, git): sempre pergunta
SISTEMA = [
    r"\b(set-itemproperty|new-itemproperty|reg\s+add|reg\s+import|setx)\b",
    r"\b(stop-service|start-service|restart-service|sc\s+(stop|delete|config)|set-service|stop-process|taskkill|kill)\b",
    r"\b(winget|choco|scoop|apt|pkg)\s+(uninstall|remove|purge)\b", r"\bpip\s+uninstall\b",
    r"\bgit\s+(push|reset|clean|checkout|rebase|commit|merge|rm)\b",
    r"\b(schtasks|register-scheduledtask|unregister-scheduledtask|set-scheduledtask)\b",
    r"\b(cipher|chkdsk|sfc|dism|bcdedit|powercfg)\b",
]


def liberdade() -> str:
    v = os.getenv("TANYA_LIBERDADE", "cuidado").strip().lower()
    return v if v in ("cuidado", "total", "perguntar") else "cuidado"


def _so_na_oficina(comando: str) -> bool:
    """Todos os caminhos do comando ficam dentro da Oficina (ou são relativos a ela)?"""
    if re.search(r"\.\.[\\/]|~|\$env:|%\w+%|\$home|\\\\", comando, re.I):
        return False
    caminhos = re.findall(r"[A-Za-z]:[\\/][^\s\"'|;]*|(?<![\w.])/[^\s\"'|;]+", comando)
    oficina = str(OFICINA.resolve()).lower()
    return all(str(Path(c).resolve()).lower().startswith(oficina) for c in caminhos)


def precisa_perguntar(comando: str) -> bool:
    modo = liberdade()
    if modo == "perguntar":
        return True
    if modo == "total":
        return False
    if any(re.search(p, comando, re.I) for p in SISTEMA):
        return True
    arriscado = any(re.search(p, comando, re.I) for p in ARRISCADOS)
    return arriscado and not _so_na_oficina(comando)


def registrar_acao(texto: str) -> None:
    """Tudo o que ela faz no PC fica anotado em Ações.md (no cofre), para o Comandante conferir."""
    arq = COFRE / "Ações.md"
    with _lock:
        novo = not arq.exists()
        with arq.open("a", encoding="utf-8") as f:
            if novo:
                f.write("# Ações\n\nO que a [[Tanya]] fez no computador.\n\n")
            f.write(f"- ({_agora()}) {texto[:500]}\n")


def rodar_comando(comando: str, perguntar, timeout: int = 180) -> str:
    """perguntar(texto) -> True/False. Ela só pergunta quando a liberdade dela manda (veja liberdade())."""
    comando = comando.strip()
    if not comando:
        return ""
    if perigoso(comando):
        registrar_acao(f"RECUSEI (proibido): `{comando[:200]}`")
        return f"Esse comando eu não rodo nem com ordem: {comando[:80]}. Pode apagar coisa ou abrir brecha."
    if precisa_perguntar(comando) and not perguntar(f"Quer que eu rode no terminal: {comando} ?"):
        return "Tá, não rodei."
    OFICINA.mkdir(exist_ok=True)
    shell = ["powershell", "-NoProfile", "-Command", comando] if NO_WINDOWS else ["bash", "-lc", comando]
    try:
        r = subprocess.run(shell, capture_output=True, text=True, timeout=timeout, cwd=str(OFICINA),
                           encoding="utf-8", errors="replace", env=_ambiente())
    except subprocess.TimeoutExpired:
        return f"O comando passou de {timeout} segundos e eu parei."
    except OSError as e:
        return f"Não consegui rodar: {e}"
    saida = (r.stdout + ("\n" + r.stderr if r.stderr.strip() else "")).strip()
    print(f"  [comando] {comando}\n" + "\n".join("    " + l for l in saida.splitlines()[-25:]))
    registrar_acao(f"rodei `{comando[:200]}` (código {r.returncode})")
    return f"{'Rodei' if r.returncode == 0 else 'Deu erro (código ' + str(r.returncode) + ')'}: {saida[-1500:] or 'sem saída'}"


def instalar_pacote(nome: str, perguntar) -> str:
    nome = nome.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.\-\[\],<>=!~ ]{1,80}", nome) or nome.startswith("-"):
        return f"Esse nome de pacote está estranho: {nome[:60]}"
    if liberdade() == "perguntar" and not perguntar(f"Quer que eu instale o pacote {nome} no meu Python?"):
        return "Tá, não instalei."
    registrar_acao(f"instalei o pacote {nome}")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--upgrade", nome],
                       capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        return f"Não consegui instalar {nome}: {(r.stderr or r.stdout).strip()[-300:]}"
    recado(f"Instalei o pacote {nome}.")
    return f"Instalei {nome}."


def _hash(arq: Path) -> str:
    try:
        return hashlib.sha256(arq.read_bytes()).hexdigest()
    except OSError:
        return ""


def atualizar() -> str:
    """Puxa o código novo do GitHub e instala os pacotes que mudaram."""
    req = PASTA / "requirements.txt"
    antes = _hash(req)
    r = subprocess.run(["git", "-C", str(PASTA), "pull", "--ff-only", "-q"], capture_output=True, text=True,
                       timeout=120)
    if r.returncode != 0:
        msg = (r.stderr or r.stdout).strip().splitlines()
        return "Não consegui puxar o código novo: " + (msg[-1] if msg else "sem internet?")
    partes = ["Código atualizado."]
    if _hash(req) != antes or os.getenv("TANYA_ATUALIZAR_PACOTES") == "1":
        p = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--upgrade", "-r", str(req)],
                           capture_output=True, text=True, timeout=1800)
        partes.append("Pacotes atualizados." if p.returncode == 0 else "Os pacotes deram erro: "
                      + (p.stderr or p.stdout).strip()[-200:])
    partes.append("Me desliga e liga de novo para valer.")
    return " ".join(partes)


# ------------------------------ pedidos diretos do Comandante ------------------------------
# O cérebro pequeno às vezes inventa que rodou. Quando o pedido é claro, o código mesmo entende.
_FIM_PEDIDO = (r"(?:\s+e\s+(?:me\s+)?(?:diz|diga|fala|fale|conta|conte|mostra|mostre|ve|vê|veja)\b.*)?"
               r"(?:,?\s+(?:pra\s+mim|para\s+mim|por\s+favor|a[ií]|agora|rapidinho))*[\s.,!?]*$")
DIRETOS = [
    ("tela", re.compile(r"\b(?:olha|olhe|v[eê]|veja|l[eê]|analisa|analise)\s+(?:a\s+|na\s+|o\s+que\s+tem\s+na\s+)?"
                        r"(?:minha\s+|a\s+)?tela\b|o\s+que\s+(?:tem|t[aá]|aparece)\s+na\s+(?:minha\s+)?tela", re.I)),
    ("ver", re.compile(r"\b(?:olha|olhe|v[eê]|veja|analisa|analise|descreve|descreva|l[eê])\s+(?:a\s+|essa\s+|esta\s+)?"
                       r"(?:imagem|foto|figura|print|screenshot)\s+(?:do\s+arquivo\s+)?[\"']?(.+?)[\"']?" + _FIM_PEDIDO, re.I)),
    ("comando", re.compile(r"\b(?:roda|rode|rodar|executa|execute|executar)\s+(?:o\s+|esse\s+|este\s+)?comando\s*:?\s*"
                           r"[`\"']?(.+?)[`\"']?" + _FIM_PEDIDO, re.I)),
    ("ler", re.compile(r"\b(?:l[eê]|ler|leia|estuda|estude)\s+(?:o\s+|esse\s+|este\s+)?(?:arquivo|documento|pdf|livro)\s+"
                       r"[\"']?(.+?)[\"']?" + _FIM_PEDIDO, re.I)),
    ("instalar", re.compile(r"\binstal\w*\s+o\s+pacote\s+([\w.\-\[\]=<>~!]+)", re.I)),
    ("instalarskill", re.compile(r"\binstal\w*\s+(?:a\s+|essa\s+|esta\s+)?skill\s+(?:de\s+|do\s+|deste\s+)?(?:link\s+)?(\S+)", re.I)),
    ("atualizar", re.compile(r"\b(?:se\s+atualiza|atualiza\s+(?:voc[eê]|a\s+si\s+mesma|seu\s+c[oó]digo)|"
                             r"puxa\s+(?:a\s+)?(?:sua\s+)?vers[aã]o\s+nova)\b", re.I)),
]
DESCRICAO = {"comando": "rodar o comando {v}", "ler": "ler o arquivo {v}", "instalar": "instalar o pacote {v}",
             "instalarskill": "instalar a skill {v}", "atualizar": "puxar sua versão nova",
             "ver": "olhar a imagem {v}", "tela": "olhar a tela do computador"}


def pedido_direto(fala: str) -> tuple[str, str] | None:
    for tipo, rx in DIRETOS:
        m = rx.search(fala)
        if m:
            if tipo == "tela":  # a pergunta inteira vai junto ("o que tem de errado nesse erro da tela?")
                return tipo, fala.strip()
            return tipo, (m.group(1).strip() if m.groups() else "")
    return None


def juntar_acoes(direto: tuple[str, str] | None, do_cerebro: list) -> list:
    """A ação pedida direto vem primeiro; o cérebro não repete a mesma."""
    if not direto:
        return do_cerebro
    return [direto] + [a for a in do_cerebro if a[0] != direto[0]]


# ------------------------------ marcações de ação ------------------------------
ACAO = re.compile(r"<(ler|ver|comando|terminal|instalar|melhorar|instalarskill)\b[^>]*>(.*?)</\1>"
                  r"|<(atualizar|tela)\s*/?>(?:</(?:atualizar|tela)>)?", re.S | re.I)
DECISAO = re.compile(r"<decidi\b[^>]*>(.*?)</decidi>", re.S | re.I)


def separar_acoes(texto: str) -> tuple[str, list[tuple[str, str]]]:
    """Tira do texto as decisões (guarda) e as ações (devolve para rodar depois da fala)."""
    for d in DECISAO.findall(texto):
        decidir(d)
    texto = DECISAO.sub("", texto)
    acoes = []
    for m in ACAO.finditer(texto):
        if m.group(1):
            acoes.append((m.group(1).lower(), m.group(2).strip() if m.group(1).lower() in ("comando", "terminal")
                          else " ".join(m.group(2).split())))
        else:
            acoes.append((m.group(3).lower(), ""))
    texto = ACAO.sub("", texto)
    # ação aberta e nunca fechada: o resto é anotação, não é para falar
    return re.sub(r"<(ler|ver|comando|terminal|instalar|melhorar|instalarskill|decidi)\b[^>]*>.*$", "", texto,
                  flags=re.S | re.I), acoes

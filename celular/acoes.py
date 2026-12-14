"""O que a Tanya pode fazer no celular (Termux:API + atalhos do Android).

O cérebro pede uma ação escrevendo no fim da resposta, por exemplo:
  <acao>abrir_app: whatsapp</acao>
  <acao>alarme: 07:30 | acordar</acao>
O assistente tira essas marcações da fala, fala a resposta e depois executa.
Ações perigosas (ligar, mandar SMS) só acontecem depois de você confirmar em voz alta.
"""

import ipaddress
import json
import socket
import os
import re
import shutil
import subprocess
import threading
import unicodedata
import urllib.parse

TAG_ACAO = re.compile(r"<acao>(.*?)</acao>", re.S | re.I)

APPS = {  # nome falado -> pacote Android
    "whatsapp": "com.whatsapp", "zap": "com.whatsapp", "whatsapp business": "com.whatsapp.w4b",
    "instagram": "com.instagram.android", "insta": "com.instagram.android",
    "youtube": "com.google.android.youtube", "youtube music": "com.google.android.apps.youtube.music",
    "spotify": "com.spotify.music", "telegram": "org.telegram.messenger",
    "tiktok": "com.zhiliaoapp.musically", "facebook": "com.facebook.katana", "messenger": "com.facebook.orca",
    "chrome": "com.android.chrome", "navegador": "com.android.chrome", "gmail": "com.google.android.gm",
    "email": "com.google.android.gm", "maps": "com.google.android.apps.maps", "mapa": "com.google.android.apps.maps",
    "waze": "com.waze", "uber": "com.ubercab", "99": "com.taxis99", "ifood": "br.com.brainweb.ifood",
    "mercado livre": "com.mercadolibre", "shopee": "com.shopee.br", "nubank": "com.nu.production",
    "netflix": "com.netflix.mediaclient", "obsidian": "md.obsidian", "discord": "com.discord",
    "fotos": "com.google.android.apps.photos", "galeria": "com.sec.android.gallery3d",
    "camera": "com.sec.android.app.camera", "câmera": "com.sec.android.app.camera",
    "calculadora": "com.sec.android.app.popupcalculator", "relogio": "com.sec.android.app.clockpackage",
    "relógio": "com.sec.android.app.clockpackage", "configuracoes": "com.android.settings",
    "configurações": "com.android.settings", "play store": "com.android.vending", "loja": "com.android.vending",
    "termux": "com.termux", "claude": "com.anthropic.claude", "x": "com.twitter.android",
    "twitter": "com.twitter.android", "kindle": "com.amazon.kindle", "duolingo": "com.duolingo",
}

INSTRUCOES = """Você mora no celular Android dele e PODE AGIR nele. Para fazer algo, escreva no FIM da resposta
uma marcação por ação (não é lida em voz alta). Na fala, diga em poucas palavras o que vai fazer.
<acao>abrir_app: nome do app</acao>            ex.: whatsapp, youtube, spotify, câmera, configurações
<acao>pesquisar: o que procurar</acao>         abre a pesquisa do Google
<acao>youtube: o que procurar</acao>
<acao>musica: nome da música ou artista</acao>  procura no Spotify (ou YouTube Music)
<acao>abrir_site: endereço</acao>
<acao>mapa: lugar ou endereço</acao>
<acao>alarme: HH:MM | texto</acao>
<acao>timer: minutos</acao>
<acao>lembrete: minutos | texto</acao>         ela avisa com notificação e voz (enquanto estiver ligada)
<acao>lanterna: liga</acao> ou <acao>lanterna: desliga</acao>
<acao>volume: 0 a 100</acao>
<acao>brilho: 0 a 100</acao>
<acao>whatsapp: nome do contato ou número (ou vazio) | mensagem</acao>   abre a conversa com o texto pronto; ele aperta enviar
<acao>contato: nome</acao>                     procura a pessoa nos contatos dele (nome e número)
<acao>copiar: texto</acao>                     coloca na área de transferência
<acao>ler_copiado</acao>                       lê o que está copiado
<acao>bateria</acao>
<acao>notificacoes</acao>                      lê as últimas notificações
<acao>vibrar</acao>
<acao>ligar: número ou nome do contato</acao>   ele precisa confirmar
<acao>sms: número ou nome do contato | mensagem</acao>   ele precisa confirmar
<acao>pesquisar_web: o que procurar</acao>       pesquisa na internet e você recebe o resultado para responder
<acao>ler_site: endereço</acao>                  lê o texto de uma página e você recebe para responder
<acao>configuracoes: wifi|bluetooth|bateria|tela|som|apps|localizacao|dados|notificacoes|armazenamento|seguranca|acessibilidade</acao>
<acao>rede_info</acao>                         IP, Wi-Fi conectado, roteador e DNS do celular
<acao>ping: endereço</acao>   <acao>dns: domínio</acao>   <acao>rota: endereço</acao>
<acao>dispositivos_rede</acao>                 lista os aparelhos na rede de casa dele
<acao>portas: IP da rede local</acao>          portas abertas de um aparelho DA REDE DELE
<acao>ver_imagem: print|zap|telegram|camera|download|ultima | o que ele quer saber</acao>
                                               olha a imagem mais nova daquele lugar (ex.: "olha esse print", "vê a foto que chegou no zap")
<acao>tirar_foto: tras|frente | o que ele quer saber</acao>   tira uma foto agora e olha
<acao>celular: o que fazer, em linguagem natural</acao>   CONTROLE REAL do celular pelo app Tanya Device
   (tocar em botões de qualquer app, trocar papel de parede, mandar WhatsApp/SMS confirmado, Pinterest, música,
   configurações...). O app planeja, age, confere cada passo e pede confirmação no que é importante.
<acao>aprender_tarefa: o que aprender</acao>     faz a tarefa supervisionada (confirma cada passo) e guarda como habilidade
<acao>habilidades_celular</acao>                lista o que você já sabe fazer no celular
<acao>instalar_skill: link ou arquivo | nome (opcional)</acao>  instala uma skill (link do GitHub, .md, .zip/.skill ou arquivo da pasta Download)
<acao>listar_skills</acao>   <acao>remover_skill: nome</acao>
<acao>buscar_pacote: assunto ou nome</acao>     procura pacotes do Termux (pkg) e do Python (pip) e você recebe a lista
<acao>instalar: pkg|pip|npm | nome do pacote</acao>   instala (ele confirma antes). Ex.: <acao>instalar: pkg | nmap</acao>
<acao>melhorar_se: o que mudar em você</acao>     você muda o SEU PRÓPRIO código (ele vê a diferença e confirma;
   dá para desfazer). Use quando ele pedir para você melhorar, ganhar uma função nova ou corrigir um defeito seu.
<acao>terminal: comando</acao>                 roda um comando no Termux dele (ele SEMPRE confirma antes) e você recebe a saída
   Use para instalar pacotes (pkg install -y ..., pip install ...), ver arquivos, rodar scripts, checar o sistema,
   mexer em projetos dele. INSTALAR O QUE ELE PEDIR É NORMAL E PERMITIDO: não recuse instalação de pacote.
   Se ele pedir ferramentas de um assunto, descubra os pacotes (pkg search, pip, ou pesquisar_web) e proponha instalar.
   Na fala, explique em poucas palavras o que o comando faz. Um comando por vez; sem comandos interativos
   (use -y, --yes etc.). Nunca apague coisas em massa sem ele pedir claramente, e nunca rode ataques contra terceiros.
Para notícias, preços, clima, resultados ou qualquer coisa atual, use pesquisar_web em vez de dizer que não sabe.
Ferramentas de rede só na rede dele (endereços locais); nunca escaneie, invada ou ataque redes ou aparelhos de terceiros.
Só use quando ele pedir ou quando for claramente útil. Nunca invente número de telefone."""

PERIGOSAS = {"ligar", "sms", "terminal", "instalar"}
PENSAR = None     # o assistente põe aqui pensar_sozinha(sistema, pedido, max_tokens) (para ela se melhorar)
COFRE = None      # o assistente põe aqui a pasta do cofre (para as skills)
PERGUNTAR = None  # o assistente põe aqui a função que pergunta por voz (texto, tipo) -> resposta
# o resultado destas volta para o cérebro, que responde em cima dele
PARA_O_CEREBRO = {"pesquisar_web", "ler_site", "rede_info", "ping", "dns", "rota", "dispositivos_rede", "portas",
                  "ver_imagem", "tirar_foto", "terminal", "celular", "aprender_tarefa", "habilidades_celular",
                  "instalar_skill", "listar_skills", "contato", "buscar_pacote", "instalar"}
# comandos que ela nunca roda, nem com confirmação (destroem o celular ou o Termux)
PROIBIDOS = [r"rm\s+-[a-z]*r[a-z]*f?\s+(/|~|\$HOME|\$PREFIX)(\s|/?$|/\*)", r":\(\)\s*\{.*\};\s*:", r"\bmkfs\b",
             r"\bdd\b.*\bof=/dev/", r">\s*/dev/(sd|block|mmc)", r"\bchmod\s+-R\s+000\s+(/|~)"]
TELAS = {"wifi": "WIFI_SETTINGS", "wi-fi": "WIFI_SETTINGS", "bluetooth": "BLUETOOTH_SETTINGS",
         "bateria": "BATTERY_SAVER_SETTINGS", "tela": "DISPLAY_SETTINGS", "som": "SOUND_SETTINGS",
         "apps": "APPLICATION_SETTINGS", "aplicativos": "APPLICATION_SETTINGS",
         "localizacao": "LOCATION_SOURCE_SETTINGS", "gps": "LOCATION_SOURCE_SETTINGS",
         "dados": "DATA_USAGE_SETTINGS", "rede": "WIRELESS_SETTINGS", "notificacoes": "NOTIFICATION_SETTINGS",
         "armazenamento": "INTERNAL_STORAGE_SETTINGS", "seguranca": "SECURITY_SETTINGS",
         "acessibilidade": "ACCESSIBILITY_SETTINGS", "data": "DATE_SETTINGS", "idioma": "LOCALE_SETTINGS",
         "hotspot": "WIRELESS_SETTINGS", "nfc": "NFC_SETTINGS", "tudo": "SETTINGS"}


def _local(alvo: str) -> str | None:
    """Devolve o IP se o alvo for da rede local/privada (o único lugar onde ela escaneia)."""
    try:
        ip = ipaddress.ip_address(socket.gethostbyname(alvo.strip()))
    except (OSError, ValueError):
        return None
    return str(ip) if (ip.is_private or ip.is_loopback) and not ip.is_unspecified else None


def _rede_local() -> str | None:
    """A faixa da rede Wi-Fi atual (ex.: 192.168.0.0/24)."""
    _, saida = _rodar(["termux-wifi-connectioninfo"], tempo=15)
    try:
        ip = json.loads(saida).get("ip")
    except ValueError:
        ip = None
    if not ip or ip == "0.0.0.0":
        try:
            s2 = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s2.connect(("8.8.8.8", 80))
            ip = s2.getsockname()[0]
            s2.close()
        except OSError:
            return None
    rede = ipaddress.ip_network(f"{ip}/24", strict=False)
    return str(rede) if rede.is_private else None


def sem_acento(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn").strip()


def extrair(texto: str) -> tuple[str, list[tuple[str, list[str]]]]:
    """Tira as <acao> do texto. Devolve (texto sem as marcações, [(nome, [argumentos])])."""
    pedidos = []
    for bruto in TAG_ACAO.findall(texto):
        nome, _, resto = bruto.partition(":")
        nome = sem_acento(nome).replace(" ", "_")
        if nome == "terminal":  # o comando vai inteiro (pode ter | e || de verdade)
            args = [resto.strip()] if resto.strip() else []
        else:
            args = [a.strip() for a in resto.split("|")] if resto.strip() else []
        if nome:
            pedidos.append((nome, args))
    return TAG_ACAO.sub("", texto).strip(), pedidos


def descrever(nome: str, args: list[str], quem: str = "") -> str:
    if quem and args:
        args = [f"{quem}, final {re.sub(r'[^0-9]', '', args[0])[-4:]}"] + args[1:]
    if nome == "ligar":
        return f"ligar para {args[0] if args else '?'}"
    if nome == "terminal":
        return f"rodar no terminal: {' | '.join(args)}"
    if nome == "instalar":
        ger, pac = _instalador(args)
        return f"instalar {pac} com {ger}"
    if nome == "sms":
        return f"mandar SMS para {args[0] if args else '?'}: {args[1] if len(args) > 1 else ''}"
    return nome


# ---------------- execução ----------------
def _rodar(cmd: list, entrada: str | None = None, tempo: int = 20) -> tuple[int, str]:
    if not shutil.which(cmd[0]):
        return 127, f"comando {cmd[0]} não encontrado (pkg install termux-api)"
    try:
        r = subprocess.run(cmd, input=entrada, capture_output=True, text=True, timeout=tempo)
        return r.returncode, (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return 124, "demorou demais (falta permissão no app Termux:API?)"


def _abrir_uri(uri: str) -> tuple[int, str]:
    return _rodar(["am", "start", "-a", "android.intent.action.VIEW", "-d", uri])


def _url(u: str) -> tuple[int, str]:
    return _rodar(["termux-open-url", u])


def _pacote(nome: str) -> str | None:
    chave = sem_acento(nome)
    for k, pacote in APPS.items():
        if sem_acento(k) == chave:
            return pacote
    # procura entre os apps instalados
    _, saida = _rodar(["pm", "list", "packages"], tempo=15)
    pacotes = [l.split(":", 1)[1] for l in saida.splitlines() if l.startswith("package:")]
    pedacos = chave.replace(" ", "")
    for p in pacotes:
        if pedacos and pedacos in p.lower().replace(".", ""):
            return p
    return None


def abrir_app(nome: str) -> str:
    pacote = _pacote(nome)
    if not pacote:
        return f"Não achei o app {nome} instalado."
    cod, saida = _rodar(["am", "start", "-a", "android.intent.action.MAIN",
                         "-c", "android.intent.category.LAUNCHER", "-p", pacote])
    if cod != 0 or "Error" in saida:
        cod, saida = _rodar(["monkey", "-p", pacote, "-c", "android.intent.category.LAUNCHER", "1"])
    return "" if cod == 0 and "Error" not in saida else f"Não consegui abrir o {nome}."


def _volume_max() -> int:
    _, saida = _rodar(["termux-volume"])
    try:
        for s in json.loads(saida):
            if s.get("stream") == "music":
                return int(s.get("max_volume", 15))
    except (ValueError, TypeError):
        pass
    return 15


# ---------------- contatos ----------------
_contatos_cache: tuple = (0.0, [])
_ultimo_erro_contatos = ""
_PALAVRAS_SOLTAS = {"o", "a", "os", "as", "meu", "minha", "meus", "minhas", "pro", "pra", "para", "pa", "ao", "à",
                    "do", "da", "de", "contato", "numero", "número", "zap", "whatsapp", "no", "na", "seu", "sua"}


def _limpar_numero(numero: str) -> str:
    n = re.sub(r"[^\d+]", "", numero or "")
    if n.startswith("+"):
        return n
    n = n.lstrip("0")
    if len(n) in (12, 13) and not n.startswith("55"):  # 0 + operadora (ex.: 015 63 9xxxx): tira a operadora
        n = n[2:]
    return n


def contatos() -> list[dict]:
    """[{nome, numero}] da agenda do celular (guarda 10 min para não pedir toda hora)."""
    global _contatos_cache, _ultimo_erro_contatos
    import time
    quando, lista = _contatos_cache
    if lista and time.time() - quando < 600:
        return lista
    cod, saida = _rodar(["termux-contact-list"], tempo=40)
    try:
        dados = json.loads(saida)
    except ValueError:
        _ultimo_erro_contatos = (saida or "").strip()[:120]
        return lista
    lista, vistos = [], set()
    for c in dados if isinstance(dados, list) else []:
        nome, numero = (c.get("name") or "").strip(), _limpar_numero(c.get("number", ""))
        if nome and numero and (nome, numero[-8:]) not in vistos:
            vistos.add((nome, numero[-8:]))
            lista.append({"nome": nome, "numero": numero})
    _contatos_cache = (time.time(), lista)
    return lista


def buscar_contatos(alvo: str, limite: int = 5) -> list[dict]:
    """Acha a pessoa pelo nome do jeito que ele fala ("minha mãe", "o joão", "joao silva", "Jãozinho")."""
    import difflib
    palavras = [w for w in re.findall(r"\w+", sem_acento(alvo)) if w not in _PALAVRAS_SOLTAS]
    if not palavras:
        return []
    procura = " ".join(palavras)
    pontos = []
    for c in contatos():
        nome = sem_acento(c["nome"])
        partes = re.findall(r"\w+", nome)
        if nome == procura:
            p = 100
        elif all(any(pt.startswith(w) for pt in partes) for w in palavras):
            p = 80 + (5 if partes and partes[0].startswith(palavras[0]) else 0)
        elif procura in nome:
            p = 60
        else:
            r = max([difflib.SequenceMatcher(None, procura, nome).ratio()]
                    + [difflib.SequenceMatcher(None, w, pt).ratio() for w in palavras for pt in partes])
            p = int(r * 70) if r >= 0.8 else 0
        if p:
            pontos.append((p, c))
    pontos.sort(key=lambda x: -x[0])
    if pontos and pontos[0][0] == 100:
        pontos = [x for x in pontos if x[0] == 100]
    return [c for _, c in pontos[:limite]]


def _escolher_contato(alvo: str) -> dict | None:
    """Um contato só: se tiver mais de um com esse nome, pergunta qual."""
    achados = buscar_contatos(alvo)
    if len({c["nome"] for c in achados}) <= 1 and achados:
        if len(achados) > 1 and PERGUNTAR:  # mesmo nome com 2 números
            finais = " ou ".join(f"final {c['numero'][-4:]}" for c in achados[:3])
            resp = sem_acento(PERGUNTAR(f"{achados[0]['nome']} tem mais de um número: {finais}. Qual?", "escolher"))
            for c in achados:
                if c["numero"][-4:] in re.sub(r"\D", "", resp):
                    return c
            if re.search(r"\b(segund|2|dois)", resp) and len(achados) > 1:
                return achados[1]
        return achados[0]
    if not achados:
        return None
    if not PERGUNTAR:
        return achados[0]
    nomes = [c["nome"] for c in achados[:4]]
    resp = sem_acento(PERGUNTAR(f"Achei {', '.join(nomes[:-1])} e {nomes[-1]}. Qual deles?", "escolher"))
    if re.search(r"\b(nenhum|cancela|nao)\b", resp):
        return None
    ordem = {"primeir": 0, "1": 0, "um": 0, "segund": 1, "2": 1, "dois": 1, "terceir": 2, "3": 2, "quart": 3, "4": 3}
    for c in achados[:4]:
        if any(len(w) > 2 and w in resp for w in re.findall(r"\w+", sem_acento(c["nome"]))
               if w not in sem_acento(alvo)):
            return c
    for k, i in ordem.items():
        if re.search(rf"\b{k}", resp) and i < len(achados):
            return achados[i]
    for c in achados:  # repetiu o nome completo
        if sem_acento(c["nome"]) in resp:
            return c
    return None


def _numero_do_contato(alvo: str) -> str | None:
    if re.fullmatch(r"[\d\s()+-]{8,}", alvo or ""):
        return _limpar_numero(alvo)
    c = _escolher_contato(alvo)
    if c:
        print(f"  [contato] {alvo} -> {c['nome']} ({c['numero']})")
        return c["numero"]
    return None


def resolver_contato(nome: str, args: list[str]) -> tuple[list[str], str, str]:
    """Antes de confirmar: troca o nome pelo número da agenda. Devolve (args, nome achado, erro)."""
    if nome not in ("ligar", "sms", "whatsapp") or not args or not args[0].strip():
        return args, "", ""
    if re.fullmatch(r"[\d\s()+-]{8,}", args[0]):
        return args, "", ""
    c = _escolher_contato(args[0])
    if not c:
        if buscar_contatos(args[0]):  # achou, mas ele cancelou ou não deu para entender qual
            return args, "", "Tá, não fiz nada."
        return args, "", _sem_contato(args[0])
    print(f"  [contato] {args[0]} -> {c['nome']} ({c['numero']})")
    return [c["numero"]] + args[1:], c["nome"], ""


_PACOTE_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+@/=<>-]*( [A-Za-z0-9][A-Za-z0-9._+@/=<>-]*){0,9}$")


def _instalador(args: list[str]) -> tuple[str, str]:
    ger = sem_acento(args[0]).strip() if args else "pkg"
    pac = (args[1] if len(args) > 1 else "").strip()
    if ger not in ("pkg", "apt", "pip", "pip3", "npm"):
        ger, pac = "pkg", " ".join(a.strip() for a in args)
    return ("pkg" if ger == "apt" else "pip" if ger == "pip3" else ger), pac


def buscar_pacote(termo: str) -> str:
    termo = re.sub(r"[^\w .+-]", "", termo).strip()
    if not termo:
        return "Faltou o que procurar."
    partes = []
    cod, saida = _rodar(["pkg", "search", termo], tempo=90) if shutil.which("pkg") else (127, "")
    if cod == 0 and saida.strip():
        nomes = re.findall(r"^([a-z0-9][\w.+-]*)/\S+\s+(\S+)", saida, flags=re.M)
        descr = [l.strip() for l in saida.splitlines() if l.startswith("  ")]
        itens = [f"{n} ({v}): {descr[i] if i < len(descr) else ''}" for i, (n, v) in enumerate(nomes[:15])]
        partes.append("Pacotes do Termux (pkg install):\n" + ("\n".join(itens) or saida[:1500]))
    try:
        import httpx
        for nome in dict.fromkeys([termo.replace(" ", "-"), termo.split()[0]]):
            r = httpx.get(f"https://pypi.org/pypi/{nome}/json", timeout=15)
            if r.status_code == 200:
                info = r.json().get("info", {})
                partes.append(f"Python (pip install {info.get('name')}): {info.get('summary', '')} (versão {info.get('version')})")
    except Exception:
        pass
    if not partes:
        return f"Não achei pacote com o nome {termo}. Pesquise na internet (pesquisar_web) o nome certo."
    return "\n\n".join(partes)[:5000]


def _sem_contato(alvo: str) -> str:
    if not contatos():
        return ("Não consegui ler seus contatos. Dê ao Termux a permissão de Contatos "
                "(Ajustes > Apps > Termux > Permissões > Contatos) e rode termux-contact-list uma vez."
                + (f" ({_ultimo_erro_contatos})" if _ultimo_erro_contatos else ""))
    return f"Não achei ninguém chamado {alvo} nos seus contatos."


def _numero(texto: str, padrao: int = 0) -> int:
    m = re.search(r"\d+", texto or "")
    return int(m.group()) if m else padrao


def executar(nome: str, args: list[str], falar_depois=None) -> str:
    """Faz a ação. Devolve uma frase curta para ela falar (ou '' se não precisa falar nada)."""
    a0 = args[0] if args else ""
    a1 = args[1] if len(args) > 1 else ""
    try:
        if nome == "abrir_app":
            return abrir_app(a0)
        if nome == "pesquisar":
            _url("https://www.google.com/search?q=" + urllib.parse.quote(a0))
            return ""
        if nome == "youtube":
            _url("https://www.youtube.com/results?search_query=" + urllib.parse.quote(a0))
            return ""
        if nome == "musica":
            if _pacote("spotify") and _abrir_uri("spotify:search:" + urllib.parse.quote(a0))[0] == 0:
                return ""
            _url("https://music.youtube.com/search?q=" + urllib.parse.quote(a0))
            return ""
        if nome == "abrir_site":
            _url(a0 if a0.startswith("http") else "https://" + a0)
            return ""
        if nome == "mapa":
            _abrir_uri("geo:0,0?q=" + urllib.parse.quote(a0))
            return ""
        if nome == "alarme":
            m = re.search(r"(\d{1,2})\D?(\d{2})?", a0)
            if not m:
                return "Não entendi o horário do alarme."
            cmd = ["am", "start", "-a", "android.intent.action.SET_ALARM",
                   "--ei", "android.intent.extra.alarm.HOUR", str(int(m.group(1))),
                   "--ei", "android.intent.extra.alarm.MINUTES", str(int(m.group(2) or 0)),
                   "--ez", "android.intent.extra.alarm.SKIP_UI", "true"]
            if a1:
                cmd += ["--es", "android.intent.extra.alarm.MESSAGE", a1]
            cod, _ = _rodar(cmd)
            return "" if cod == 0 else "O app de relógio não aceitou o alarme."
        if nome == "timer":
            seg = max(1, _numero(a0, 1)) * 60
            cod, _ = _rodar(["am", "start", "-a", "android.intent.action.SET_TIMER",
                             "--ei", "android.intent.extra.alarm.LENGTH", str(seg),
                             "--ez", "android.intent.extra.alarm.SKIP_UI", "true"])
            return "" if cod == 0 else "O app de relógio não aceitou o timer."
        if nome == "lembrete":
            minutos, texto = max(1, _numero(a0, 1)), a1 or "Lembrete da Tanya"

            def avisar():
                _rodar(["termux-notification", "--title", "Tanya", "--content", texto, "--sound", "--vibrate", "300"])
                if falar_depois:
                    falar_depois(f"Ei, lembrete: {texto}")

            t = threading.Timer(minutos * 60, avisar)
            t.daemon = True
            t.start()
            return ""
        if nome == "lanterna":
            ligar = not re.search(r"deslig|apag|off|0", sem_acento(a0))
            cod, saida = _rodar(["termux-torch", "on" if ligar else "off"])
            return "" if cod == 0 else f"A lanterna não respondeu: {saida[:80]}"
        if nome == "volume":
            pct = min(100, max(0, _numero(a0, 50)))
            _rodar(["termux-volume", "music", str(round(pct / 100 * _volume_max()))])
            return ""
        if nome == "brilho":
            pct = min(100, max(0, _numero(a0, 50)))
            cod, saida = _rodar(["termux-brightness", str(round(pct / 100 * 255))])
            return "" if cod == 0 and "error" not in saida.lower() else \
                "Não consegui mudar o brilho. Dê ao Termux:API a permissão de alterar configurações do sistema."
        if nome == "contato":
            achados = buscar_contatos(a0, 8)
            if not achados:
                return _sem_contato(a0)
            return "Contatos encontrados: " + "; ".join(f"{c['nome']}: {c['numero']}" for c in achados)
        if nome == "whatsapp":
            numero = ""
            if a0.strip():
                numero = _numero_do_contato(a0) or ""
                if not numero:
                    return _sem_contato(a0)
            numero = re.sub(r"[^\d]", "", numero)
            if numero and len(numero) <= 11:
                numero = "55" + numero  # Brasil
            _url(f"https://wa.me/{numero}?text=" + urllib.parse.quote(a1))
            return ""
        if nome == "copiar":
            _rodar(["termux-clipboard-set"], entrada=a0)
            return ""
        if nome == "ler_copiado":
            _, saida = _rodar(["termux-clipboard-get"])
            return f"Está copiado: {saida[:300]}" if saida else "Não tem nada copiado."
        if nome == "bateria":
            _, saida = _rodar(["termux-battery-status"])
            try:
                b = json.loads(saida)
                carregando = " e carregando" if b.get("status") == "CHARGING" else ""
                return f"Bateria em {b.get('percentage')} por cento{carregando}."
            except ValueError:
                return "Não consegui ler a bateria."
        if nome == "notificacoes":
            _, saida = _rodar(["termux-notification-list"], tempo=30)
            try:
                lista = [n for n in json.loads(saida) if n.get("title")][:5]
            except ValueError:
                return "Não consegui ler as notificações. Dê ao Termux:API acesso às notificações."
            if not lista:
                return "Nenhuma notificação."
            return "Notificações: " + ". ".join(
                f"{n.get('title')}: {str(n.get('content', ''))[:60]}" for n in lista)
        if nome in ("instalar_skill", "listar_skills", "remover_skill"):
            import skills
            from pathlib import Path
            pasta = Path(COFRE) / "Skills"
            if nome == "listar_skills":
                return skills.listar(pasta)
            if nome == "remover_skill":
                return skills.remover(a0, pasta, Path(COFRE) / "Lixeira" / "Skills")
            return skills.instalar(a0, pasta, a1)
        if nome in ("celular", "aprender_tarefa", "habilidades_celular"):
            import dispositivo
            if nome == "habilidades_celular":
                return dispositivo.habilidades()
            return dispositivo.executar(" | ".join(args), perguntar=PERGUNTAR, aprender=nome == "aprender_tarefa",
                                        avisar=lambda t: print(f"  [celular] {t}"))
        if nome == "terminal":
            cmd = " | ".join(args).strip()  # o "|" do comando volta a ser pipe
            if not cmd:
                return "Comando vazio."
            if any(re.search(p, cmd) for p in PROIBIDOS):
                return f"Esse comando eu não rodo nem com confirmação, porque pode destruir o sistema: {cmd}"
            import os
            tempo = int(os.getenv("ASSISTENTE_TERMINAL_TEMPO", "180") or 180)
            try:
                r = subprocess.run(cmd, shell=True, cwd=os.path.expanduser("~"), capture_output=True, text=True,
                                   timeout=tempo, stdin=subprocess.DEVNULL, executable=shutil.which("bash") or None)
                saida = (r.stdout + ("\n" + r.stderr if r.stderr.strip() else "")).strip()
                print(f"  [terminal] código {r.returncode}\n" + "\n".join("    " + l for l in saida.splitlines()[-25:]))
                return f"$ {cmd}\n(código de saída {r.returncode})\n{saida[-5000:] or '(sem saída)'}"
            except subprocess.TimeoutExpired:
                return f"$ {cmd}\n(passou de {tempo} segundos e eu parei)"
        if nome == "buscar_pacote":
            return buscar_pacote(" ".join(args))
        if nome == "instalar":
            ger, pac = _instalador(args)
            if not pac or not _PACOTE_OK.match(pac):
                return f"Nome de pacote estranho, não instalei: {pac}"
            cmd = {"pkg": f"pkg install -y {pac}", "pip": f"pip install {pac}", "npm": f"npm install -g {pac}"}[ger]
            if ger == "npm" and not shutil.which("npm"):
                cmd = f"pkg install -y nodejs && {cmd}"
            return executar("terminal", [cmd])
        if nome == "melhorar_se":
            import autoaperfeicoar
            if not PENSAR or not PERGUNTAR:
                return "Agora não consigo mexer no meu código."
            return autoaperfeicoar.melhorar(" ".join(args), PENSAR, PERGUNTAR)
        if nome == "ver_imagem":
            import visao
            return visao.olhar(a0 or "ultima", a1)
        if nome == "tirar_foto":
            import visao
            foto = visao.tirar_foto(a0 or "tras")
            if not foto:
                return "Não consegui tirar a foto (dê permissão de câmera ao Termux)."
            try:
                return "Foto que acabei de tirar:\n" + visao.descrever(foto, a1)
            finally:
                foto.unlink(missing_ok=True)
        if nome == "pesquisar_web":
            import pesquisa
            return pesquisa.pesquisar(" ".join(args))
        if nome == "ler_site":
            import pesquisa
            return pesquisa.ler_pagina(a0 if a0.startswith("http") else "https://" + a0)
        if nome == "configuracoes":
            tela = TELAS.get(sem_acento(a0).replace(" ", ""), "SETTINGS")
            cod, _ = _rodar(["am", "start", "-a", f"android.settings.{tela}"])
            return "" if cod == 0 else "Não consegui abrir essa tela de configurações."
        if nome == "rede_info":
            _, wifi = _rodar(["termux-wifi-connectioninfo"], tempo=15)
            _, ips = _rodar(["ip", "-4", "addr"], tempo=10)
            _, dns = _rodar(["getprop", "net.dns1"], tempo=10)
            return f"Wi-Fi: {wifi[:800]}\nInterfaces: {ips[:800]}\nDNS: {dns}\nRede local: {_rede_local()}"
        if nome == "ping":
            return _rodar(["ping", "-c", "4", "-W", "3", a0 or "8.8.8.8"], tempo=30)[1][-700:]
        if nome == "dns":
            if shutil.which("dig"):
                return _rodar(["dig", "+short", a0, "A", a0, "MX"], tempo=20)[1][:800] or "Sem resposta."
            try:
                return f"{a0} -> {', '.join(sorted({i[4][0] for i in socket.getaddrinfo(a0, None)}))}"
            except OSError as e:
                return f"Não resolveu {a0}: {e}"
        if nome == "rota":
            if not shutil.which("traceroute"):
                return "Falta o traceroute: pkg install traceroute"
            return _rodar(["traceroute", "-m", "20", "-w", "2", a0], tempo=90)[1][-1500:]
        if nome == "dispositivos_rede":
            rede = _rede_local()
            if not rede:
                return "Não descobri a rede local (precisa estar no Wi-Fi)."
            if not shutil.which("nmap"):
                return "Falta o nmap: pkg install nmap"
            return _rodar(["nmap", "-sn", "-T4", rede], tempo=180)[1][-2500:]
        if nome == "portas":
            ip = _local(a0)
            if not ip:
                return "Só verifico portas de aparelhos da sua própria rede local (IPs tipo 192.168.x.x)."
            if not shutil.which("nmap"):
                return "Falta o nmap: pkg install nmap"
            return _rodar(["nmap", "-T4", "--top-ports", "200", "-sV", "--version-light", ip], tempo=240)[1][-2500:]
        if nome == "vibrar":
            _rodar(["termux-vibrate", "-d", "400"])
            return ""
        if nome == "ligar":
            numero = _numero_do_contato(a0)
            if not numero:
                return _sem_contato(a0)
            _rodar(["termux-telephony-call", numero])
            return ""
        if nome == "sms":
            numero = _numero_do_contato(a0)
            if not numero:
                return _sem_contato(a0)
            cod, saida = _rodar(["termux-sms-send", "-n", numero], entrada=a1)
            return "Mensagem enviada." if cod == 0 else f"O SMS falhou: {saida[:80]}"
    except Exception as e:  # nunca derruba a conversa
        return f"Deu erro na ação {nome}: {e}"
    return f"Ainda não sei fazer: {nome}."

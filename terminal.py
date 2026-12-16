"""O Terminal da Tanya: a linguagem de comandos que só ela fala, e a ponte entre os dois mundos.

A ideia que o Comandante pediu — "uma arquitetura e uma linguagem que só a Tanya sabe, que rode os
pacotes do Linux e do Windows sem recompilar" — vira isto:

  * A PONTE: o Windows roda um Linux de verdade por baixo (WSL2 + Kali). A Tanya decide sozinha se um
    comando é do mundo Linux (Kali) ou do mundo Windows e manda para o lado certo. Nenhum pacote precisa
    ser recompilado: no Kali eles rodam nativos (apt/pip/go); no Windows, nativos do Windows.
  * A LÍNGUA DELA: um jeito curto de falar, só dela, em vez de decorar a sintaxe de cada ferramenta.
    Ex.:  varrer exemplo.com        -> nmap -sV -sC exemplo.com   (no Kali)
          sub exemplo.com           -> subfinder -d exemplo.com
          bug exemplo.com           -> subfinder | httpx | nuclei  (a corrente do bughunter)
          osint fulano@email.com    -> holehe fulano@email.com
          shodan apache country:BR  -> shodan search ...
          senha hashes.txt rockyou  -> hashcat
          linux <qualquer comando>  -> roda cru no Kali
          win <qualquer comando>    -> roda cru no Windows

Segurança: estas são ferramentas de teste ofensivo. Só use em alvos seus ou com autorização por escrito.
A Tanya pergunta antes de disparar contra um alvo de fora (a não ser no modo de liberdade "total"), nunca
roda os comandos da lista PERIGOSOS, e anota tudo em Ações.md. As travas vêm do capacidades.py.

Rodar na mão:  python terminal.py "varrer 127.0.0.1"
               python terminal.py --ferramentas
"""

from __future__ import annotations

import ipaddress
import os
import shlex
import subprocess
import sys
from pathlib import Path

PASTA = Path(__file__).resolve().parent
sys.path.insert(0, str(PASTA))
import capacidades  # registrar_acao, perigoso, liberdade, precisa_perguntar, NO_WINDOWS

DISTRO = os.getenv("TANYA_KALI", "kali-linux")  # a distro do WSL onde mora o arsenal
WORDLIST = "/usr/share/wordlists/rockyou.txt"
SECLISTS_DIR = "/usr/share/seclists/Discovery/Web-Content/common.txt"


# ------------------------------ a ponte: os dois mundos ------------------------------
def kali_pronto() -> bool:
    try:
        r = subprocess.run(["wsl", "-d", DISTRO, "-u", "root", "--", "true"],
                           capture_output=True, timeout=30)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def rodar_kali(comando: str, timeout: int = 600) -> subprocess.CompletedProcess:
    """Roda um comando dentro do Kali (Linux), como root. É aqui que vive o arsenal."""
    return subprocess.run(["wsl", "-d", DISTRO, "-u", "root", "--", "bash", "-lc", comando],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout)


def rodar_windows(comando: str, timeout: int = 600) -> subprocess.CompletedProcess:
    """Roda um comando no Windows."""
    return subprocess.run(["powershell", "-NoProfile", "-Command", comando],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, env=capacidades._ambiente())


def tem_no_kali(ferramenta: str) -> bool:
    try:
        return rodar_kali(f"command -v {shlex.quote(ferramenta)}", timeout=30).returncode == 0
    except subprocess.TimeoutExpired:
        return False


# ------------------------------ a língua dela ------------------------------
# cada verbo: (descrição, mundo, função(args) -> (comando, ferramenta, alvo_de_rede))
#   mundo: "kali" ou "win"      alvo_de_rede: None, ou o alvo externo que será tocado (p/ confirmar)
def _alvo(args: list[str]) -> str:
    if not args:
        raise ValueError("faltou o alvo")
    return args[0]


def _externo(alvo: str) -> bool:
    """O alvo é um host de fora (não é a própria máquina nem a rede local)?"""
    host = alvo.split("//")[-1].split("/")[0].split(":")[0].strip("[]")
    if host.lower() in ("localhost", "127.0.0.1", "::1", ""):
        return False
    try:
        ip = ipaddress.ip_address(host)
        return not (ip.is_private or ip.is_loopback or ip.is_link_local)
    except ValueError:
        return not host.lower().endswith((".local", ".test", ".localhost", ".lan"))


def _v_varrer(a):      return (f"nmap -sV -sC -T4 {shlex.quote(_alvo(a))}", "nmap", _alvo(a))
def _v_varrer_tudo(a): return (f"nmap -A -p- -T4 --script vuln {shlex.quote(_alvo(a))}", "nmap", _alvo(a))
def _v_portas(a):      return (f"nmap -T4 --top-ports 1000 {shlex.quote(_alvo(a))}", "nmap", _alvo(a))
def _v_web(a):         return (f"whatweb {shlex.quote(_alvo(a))} ; echo ; httpx -u {shlex.quote(_alvo(a))} "
                               f"-title -tech-detect -status-code -silent", "httpx", _alvo(a))
def _v_sub(a):         return (f"subfinder -d {shlex.quote(_alvo(a))} -silent", "subfinder", _alvo(a))
def _v_dir(a):         return (f"ffuf -u {shlex.quote(_alvo(a).rstrip('/'))}/FUZZ -w {SECLISTS_DIR} -ac -s",
                               "ffuf", _alvo(a))
def _v_nuclei(a):      return (f"nuclei -u {shlex.quote(_alvo(a))} -silent", "nuclei", _alvo(a))
def _v_sqli(a):        return (f"sqlmap -u {shlex.quote(_alvo(a))} --batch --crawl=1", "sqlmap", _alvo(a))
def _v_bug(a):         return (f"subfinder -d {shlex.quote(_alvo(a))} -silent | httpx -silent | "
                               f"nuclei -silent", "nuclei", _alvo(a))


def _v_osint(a):
    alvo = _alvo(a)
    if "@" in alvo:
        return (f"holehe --only-used {shlex.quote(alvo)}", "holehe", alvo)
    if "." in alvo and " " not in alvo:        # parece domínio
        return (f"theHarvester -d {shlex.quote(alvo)} -b duckduckgo,bing,crtsh", "theHarvester", alvo)
    return (f"sherlock {shlex.quote(alvo)}", "sherlock", alvo)     # nome de usuário


def _v_shodan(a):
    if not a:
        raise ValueError("faltou a busca. ex.: shodan apache country:BR")
    return (f"shodan search {shlex.join(a)}", "shodan", None)       # a própria API da Shodan, não varredura


def _v_senha(a):
    if len(a) < 2:
        raise ValueError("uso: senha <arquivo-de-hashes> <wordlist|rockyou> [--tipo N]")
    arq, lista = a[0], a[1]
    if lista.lower() in ("rockyou", "padrao", "padrão"):
        lista = WORDLIST
    tipo = ""
    if "--tipo" in a:
        tipo = f"-m {a[a.index('--tipo') + 1]} "
    return (f"hashcat {tipo}{shlex.quote(arq)} {shlex.quote(lista)}", "hashcat", None)


def _v_rede(a):
    tempo = a[0] if a and a[0].isdigit() else "20"
    return (f"timeout {tempo} tshark -i any -q -z io,stat,1 2>/dev/null || timeout {tempo} tshark -i any",
            "tshark", None)


def _v_linux(a): return (" ".join(a), None, None)      # comando cru no Kali
def _v_win(a):   return (" ".join(a), None, None)      # comando cru no Windows

VERBOS = {
    "varrer":      ("escaneia um alvo (nmap serviços + scripts)", "kali", _v_varrer),
    "varrer.tudo": ("varredura completa: todas as portas + scripts de falha", "kali", _v_varrer_tudo),
    "portas":      ("portas abertas mais comuns", "kali", _v_portas),
    "web":         ("o que roda num site (tecnologias, título, status)", "kali", _v_web),
    "sub":         ("acha subdomínios de um domínio (bughunter)", "kali", _v_sub),
    "dir":         ("procura pastas e arquivos escondidos num site", "kali", _v_dir),
    "nuclei":      ("procura falhas conhecidas num alvo (bughunter)", "kali", _v_nuclei),
    "sqli":        ("testa injeção de SQL num site", "kali", _v_sqli),
    "bug":         ("a corrente do bughunter: subdomínios -> vivos -> falhas", "kali", _v_bug),
    "osint":       ("OSINT: e-mail, domínio ou nome de usuário (decide sozinha)", "kali", _v_osint),
    "shodan":      ("busca na Shodan (precisa de 'linux shodan init <chave>' uma vez)", "kali", _v_shodan),
    "senha":       ("quebra hashes com o hashcat", "kali", _v_senha),
    "rede":        ("escuta o tráfego de rede por alguns segundos (tshark)", "kali", _v_rede),
    "linux":       ("roda um comando cru dentro do Kali", "kali", _v_linux),
    "win":         ("roda um comando cru no Windows", "win", _v_win),
}


def ferramentas() -> str:
    linhas = ["A língua da Tanya (o terminal dela):", ""]
    for verbo, (desc, mundo, _) in VERBOS.items():
        linhas.append(f"  {verbo:<12} [{mundo:<5}] {desc}")
    linhas += ["", "O arsenal mora no Kali (WSL2). Alvos: só seus ou com autorização por escrito."]
    return "\n".join(linhas)


# ------------------------------ o despachante ------------------------------
def _resumo(cp: subprocess.CompletedProcess) -> str:
    saida = (cp.stdout + ("\n" + cp.stderr if cp.stderr.strip() else "")).strip()
    cabeca = "Pronto" if cp.returncode == 0 else f"Deu erro (código {cp.returncode})"
    return f"{cabeca}:\n{saida[-3000:] or 'sem saída'}"


def falar(linha: str, perguntar=lambda t: True, timeout: int = 600) -> str:
    """Recebe uma frase na língua da Tanya e faz acontecer. perguntar(texto)->True/False."""
    linha = (linha or "").strip()
    if not linha:
        return ""
    if linha in ("ajuda", "ferramentas", "tools", "?"):
        return ferramentas()

    partes = linha.split()
    verbo, args = partes[0].lower(), partes[1:]
    if verbo not in VERBOS:
        return (f"Não conheço o comando '{verbo}'. Diga 'ferramentas' para ver a minha língua, "
                f"ou use 'linux ...' / 'win ...' para um comando cru.")
    desc, mundo, monta = VERBOS[verbo]
    try:
        comando, ferramenta, alvo_rede = monta(args)
    except (ValueError, IndexError) as e:
        return f"Faltou algo no comando '{verbo}': {e}"
    if not comando.strip():
        return f"O comando '{verbo}' veio vazio."

    # trava dura: nunca roda o que é destrutivo
    if capacidades.perigoso(comando):
        capacidades.registrar_acao(f"RECUSEI no terminal (proibido): `{comando[:200]}`")
        return f"Isso eu não rodo nem com ordem: {comando[:80]}."

    # o arsenal mora no Kali
    if mundo == "kali":
        if not kali_pronto():
            return ("O meu lado Linux (Kali no WSL2) não respondeu. Veja se o WSL está ligado "
                    "('win wsl -l -v') ou me peça para instalar o Kali.")
        if ferramenta and not tem_no_kali(ferramenta):
            if liberdade_pergunta(perguntar, f"Ainda não tenho o {ferramenta}. Posso instalar no Kali?"):
                inst = instalar_no_kali(ferramenta)
                if not tem_no_kali(ferramenta):
                    return f"Tentei instalar o {ferramenta} mas não consegui: {inst}"
            else:
                return f"Então não rodei: preciso do {ferramenta} e você não deixou instalar."

    # disparar contra um alvo de FORA pede o seu sim (a não ser no modo 'total')
    if alvo_rede and _externo(alvo_rede) and capacidades.liberdade() != "total":
        if not perguntar(f"Vou mirar um alvo de fora: {alvo_rede}\n  {comando}\nSó faço isso com "
                         f"autorização. Pode?"):
            return "Tá, não disparei."
    # comandos crus passam pela mesma régua de segurança do PC
    elif verbo in ("linux", "win") and capacidades.precisa_perguntar(comando):
        if not perguntar(f"Rodar no {mundo}: {comando} ?"):
            return "Tá, não rodei."

    try:
        cp = rodar_kali(comando, timeout) if mundo == "kali" else rodar_windows(comando, timeout)
    except subprocess.TimeoutExpired:
        capacidades.registrar_acao(f"terminal: `{comando[:150]}` passou de {timeout}s")
        return f"Passou de {timeout} segundos e eu parei."
    except OSError as e:
        return f"Não consegui rodar: {e}"
    capacidades.registrar_acao(f"terminal [{mundo}]: `{comando[:200]}` (código {cp.returncode})")
    print(f"  [terminal/{mundo}] {comando}")
    return _resumo(cp)


def liberdade_pergunta(perguntar, texto: str) -> bool:
    """No modo 'total' instala sem perguntar; senão, pergunta."""
    return True if capacidades.liberdade() == "total" else perguntar(texto)


def instalar_no_kali(pacote: str) -> str:
    """Instala um pacote no Kali sem recompilar nada (apt; cai para pipx se não existir no apt)."""
    if not __import__("re").fullmatch(r"[A-Za-z0-9_.\-+]{1,60}", pacote):
        return f"nome estranho: {pacote[:40]}"
    capacidades.registrar_acao(f"instalando no Kali: {pacote}")
    cp = rodar_kali(f"DEBIAN_FRONTEND=noninteractive apt-get install -y {pacote} || "
                    f"pipx install {pacote}", timeout=900)
    return _resumo(cp)


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in ("--ferramentas", "--ajuda", "-h", "--help"):
        print(ferramentas())
        return
    # na mão, no terminal, pergunta de verdade
    def perguntar(t):
        return input(f"{t} [s/N] ").strip().lower().startswith("s")
    print(falar(" ".join(sys.argv[1:]), perguntar))


if __name__ == "__main__":
    main()

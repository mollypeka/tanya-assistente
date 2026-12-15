"""Instalar, listar e remover skills da Tanya.

Uma skill é um texto com instruções de como fazer algo (formato .md, igual às skills do Claude:
uma pasta com SKILL.md, ou um .md sozinho). Ela fica no cofre, em Obsidian/Tanya/Skills/,
e a Tanya lê só os pedaços que servem para cada pedido (pode ser enorme).

Jeitos de colocar uma skill:
  tanya --skill https://github.com/usuario/repo/tree/main/skills/minha-skill   (pasta do GitHub)
  tanya --skill https://.../SKILL.md                                           (arquivo .md na internet)
  tanya --skill minha-skill.zip        (ou .skill / .md / .txt na pasta Download do celular)
  falando: "instala a skill deste link ..."  /  "quais skills você tem?"  /  "remove a skill X"
  ou escreva um .md direto na pasta Skills pelo Obsidian.
"""

import io
import json
import re
import shutil
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

AGENTE = {"User-Agent": "TanyaAssistente/1.0"}
EXT_OK = {".md", ".txt"}
LIMITE = 20_000_000  # 20 MB de texto por skill


def _baixar(url: str) -> bytes:
    req = urllib.request.Request(url, headers=AGENTE)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read(LIMITE + 1)


def _nome_seguro(nome: str) -> str:
    nome = re.sub(r"[^\w\- .]", "", nome, flags=re.U).strip(" .") or "skill"
    return nome[:60]


def _salvar(pasta_skills: Path, nome: str, arquivos: dict[str, bytes]) -> str:
    """arquivos: caminho relativo -> conteúdo. Só .md/.txt, sem sair da pasta da skill."""
    destino = pasta_skills / _nome_seguro(nome)
    salvos = 0
    for rel, dados in arquivos.items():
        rel_path = Path(rel)
        if rel_path.suffix.lower() not in EXT_OK or rel_path.is_absolute() or ".." in rel_path.parts:
            continue
        alvo = destino / rel_path
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_bytes(dados[:LIMITE])
        salvos += 1
    if not salvos:
        shutil.rmtree(destino, ignore_errors=True)
        return "Não achei nenhum arquivo de texto (.md ou .txt) nessa skill."
    return f"Skill \"{destino.name}\" instalada com {salvos} arquivo(s)."


def _github_pasta(url: str) -> tuple[str, dict[str, bytes]] | None:
    """github.com/dono/repo/tree/ramo/caminho -> baixa os .md/.txt da pasta (API pública)."""
    m = re.match(r"https?://github\.com/([^/]+)/([^/]+)/tree/([^/]+)/?(.*)", url)
    if not m:
        return None
    dono, repo, ramo, caminho = m.groups()
    arquivos: dict[str, bytes] = {}

    def visitar(sub: str, prof: int = 0):
        if prof > 4 or len(arquivos) > 200:
            return
        api = f"https://api.github.com/repos/{dono}/{repo}/contents/{urllib.parse.quote(sub)}?ref={ramo}"
        for item in json.loads(_baixar(api)):
            if item["type"] == "dir":
                visitar(item["path"], prof + 1)
            elif Path(item["name"]).suffix.lower() in EXT_OK and item.get("download_url"):
                rel = item["path"][len(caminho):].lstrip("/") if caminho else item["path"]
                arquivos[rel] = _baixar(item["download_url"])

    visitar(caminho.rstrip("/"))
    return (Path(caminho.rstrip("/")).name or repo), arquivos


def _de_zip(dados: bytes) -> dict[str, bytes]:
    arquivos = {}
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        nomes = [n for n in z.namelist() if not n.endswith("/")]
        # se tudo estiver dentro de uma pasta só, tira essa pasta do caminho
        raizes = {n.split("/")[0] for n in nomes}
        tira = (raizes.pop() + "/") if len(raizes) == 1 and all("/" in n for n in nomes) else ""
        for n in nomes:
            arquivos[n[len(tira):]] = z.read(n)[:LIMITE]
    return arquivos


def instalar(origem: str, pasta_skills: Path, nome: str = "") -> str:
    origem = origem.strip().strip('"').strip("'")
    pasta_skills.mkdir(parents=True, exist_ok=True)
    try:
        if origem.startswith("http"):
            g = _github_pasta(origem)
            if g:
                nome_g, arquivos = g
                return _salvar(pasta_skills, nome or nome_g, arquivos)
            url = re.sub(r"https?://github\.com/([^/]+)/([^/]+)/blob/", r"https://raw.githubusercontent.com/\1/\2/", origem)
            dados = _baixar(url)
            arquivo = Path(urllib.parse.urlparse(url).path).name or "skill.md"
        else:
            caminho = Path(origem).expanduser()
            if not caminho.exists():
                for base in (Path.home() / "storage" / "shared" / "Download", Path("/sdcard/Download")):
                    if (base / origem).exists():
                        caminho = base / origem
                        break
            if not caminho.exists():
                return f"Não achei o arquivo \"{origem}\" (procurei também na pasta Download)."
            if caminho.is_dir():
                arquivos = {str(p.relative_to(caminho)): p.read_bytes() for p in caminho.rglob("*") if p.is_file()}
                return _salvar(pasta_skills, nome or caminho.name, arquivos)
            dados, arquivo = caminho.read_bytes(), caminho.name
        if len(dados) > LIMITE:
            return "Essa skill passa de 20 MB de texto; divida em partes."
        if dados[:2] == b"PK":  # .zip ou .skill
            return _salvar(pasta_skills, nome or Path(arquivo).stem, _de_zip(dados))
        nome_final = nome or (Path(arquivo).stem if Path(arquivo).stem.upper() != "SKILL" else "skill-nova")
        sufixo = Path(arquivo).suffix.lower() if Path(arquivo).suffix.lower() in EXT_OK else ".md"
        return _salvar(pasta_skills, nome_final, {("SKILL" if sufixo == ".md" else Path(arquivo).stem) + sufixo: dados})
    except Exception as e:
        return f"Não consegui instalar a skill: {e}"


def listar(pasta_skills: Path) -> str:
    if not pasta_skills.exists():
        return "Nenhuma skill instalada ainda."
    itens = sorted(p for p in pasta_skills.iterdir() if not p.name.startswith("."))
    if not itens:
        return "Nenhuma skill instalada ainda."
    linhas = []
    for p in itens:
        arquivos = [p] if p.is_file() else [a for a in p.rglob("*") if a.is_file()]
        tamanho = sum(a.stat().st_size for a in arquivos)
        linhas.append(f"- {p.stem if p.is_file() else p.name} ({len(arquivos)} arquivo(s), {tamanho // 1024} KB)")
    return "Skills instaladas:\n" + "\n".join(linhas)


def remover(nome: str, pasta_skills: Path, lixeira: Path) -> str:
    alvo_n = nome.strip().lower()
    for p in pasta_skills.iterdir() if pasta_skills.exists() else []:
        if (p.stem if p.is_file() else p.name).lower() == alvo_n:
            lixeira.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(lixeira / p.name))
            return f"Skill \"{nome}\" removida (guardei uma cópia na Lixeira do cofre)."
    return f"Não achei a skill \"{nome}\"."

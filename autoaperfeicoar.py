"""A Tanya melhora o próprio código quando você pede ("Tanya, melhora você pra ...").

Como funciona (sempre com a sua confirmação):
1. Ela olha a lista dos arquivos dela e escolhe onde mexer.
2. Lê só as partes certas do código e escreve as mudanças (trecho antigo -> trecho novo).
3. Confere: o trecho antigo existe, o Python compila, e as travas de segurança continuam lá.
4. Mostra a diferença na tela e pergunta se pode aplicar.
5. Guarda uma cópia antes (.versoes/). Para voltar atrás:  python assistente.py --desfazer
"""

import ast
import difflib
import json
import py_compile
import re
import shutil
import tempfile
import time
from pathlib import Path

PASTA = Path(__file__).resolve().parent
VERSOES = PASTA / ".versoes"
# palavras das travas de segurança: uma mudança não pode fazer elas sumirem
TRAVAS = ["PERIGOSOS", "SISTEMA", "ARRISCADOS", "precisa_perguntar", "registrar_acao", "perigoso(", "perguntar(", "so_local", "TANYA_NUVEM", "TRAVAS", "ABERTOS", "Nenhuma IA de fora", "nenhuma IA responde"]
MAX_CODIGO = 16000

PEDIDO_ESCOLHER = """Você vai melhorar o seu próprio código (você é a Tanya, um programa Python).
O Comandante pediu: "{pedido}"

Seus arquivos e as funções de cada um:
{mapa}

Responda SÓ com um JSON, sem explicação:
{{"arquivo": "nome.py", "funcoes": ["ate", "quatro", "funcoes"], "novo_arquivo": ""}}
Use "novo_arquivo" (ex.: "clima.py") só se for melhor criar um arquivo novo; nesse caso "arquivo" é onde ligar ele."""

PEDIDO_EDITAR = """Você é a Tanya e vai mudar o seu próprio código Python para atender o Comandante: "{pedido}"

Código atual (trechos de {arquivo}):
{codigo}

Escreva as mudanças neste formato exato (pode repetir o bloco <editar> várias vezes):
<editar arquivo="{arquivo}">
<antes>
trecho EXATO que já existe no código (copie igual, com a mesma indentação)
</antes>
<depois>
como o trecho deve ficar
</depois>
</editar>
<resumo>uma frase dizendo o que mudou</resumo>

Regras:
- Mudanças pequenas e certeiras; não reescreva o arquivo todo; mantenha o estilo e os comentários em português.
- Para acrescentar uma função nova no fim de um arquivo, deixe <antes></antes> vazio.
- Para criar um arquivo novo, use <editar arquivo="novo.py"> com <antes></antes> vazio.
- NUNCA tire confirmações, a lista PERIGOSOS, nem as regras de segurança. Nunca faça outra IA responder por você. Não apague arquivos.
- Não invente bibliotecas que não existem; se precisar de pacote novo, diga no resumo qual instalar.
- Se o pedido não der para fazer com segurança, responda só <resumo>não dá porque ...</resumo>."""


def _modulos() -> list[Path]:
    return sorted(p for p in PASTA.glob("*.py") if not p.name.startswith(("teste", "test_")))


def _contorno(arq: Path) -> str:
    try:
        arvore = ast.parse(arq.read_text(encoding="utf-8"))
    except (SyntaxError, OSError):
        return ""
    nomes = [n.name for n in arvore.body if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))]
    doc = (ast.get_docstring(arvore) or "").strip().splitlines()
    return f"- {arq.name}: {doc[0][:100] if doc else ''}\n    " + ", ".join(nomes)[:700]


def _trechos(arq: Path, funcoes: list[str]) -> str:
    texto = arq.read_text(encoding="utf-8")
    linhas = texto.splitlines()
    try:
        arvore = ast.parse(texto)
    except SyntaxError:
        return texto[:MAX_CODIGO]
    partes, total = [], 0
    for no in arvore.body:
        nome = getattr(no, "name", None)
        if nome and nome in funcoes:
            ini = (no.decorator_list[0].lineno if getattr(no, "decorator_list", None) else no.lineno) - 1
            trecho = "\n".join(linhas[ini:no.end_lineno])
            if total + len(trecho) > MAX_CODIGO:
                trecho = trecho[:max(0, MAX_CODIGO - total)]
            partes.append(trecho)
            total += len(trecho)
    if not partes:  # não achou as funções: manda o começo do arquivo
        return texto[:MAX_CODIGO]
    return "\n\n# ...\n\n".join(partes)


def _json(texto: str) -> dict:
    m = re.search(r"\{.*\}", texto or "", flags=re.S)
    try:
        return json.loads(m.group()) if m else {}
    except ValueError:
        return {}


def extrair_edicoes(texto: str) -> tuple[list[tuple[str, str, str]], str]:
    edicoes = []
    for m in re.finditer(r'<editar\s+arquivo="([^"]+)"\s*>(.*?)</editar>', texto or "", flags=re.S):
        corpo = m.group(2)
        antes = re.search(r"<antes>\n?(.*?)\n?</antes>", corpo, flags=re.S)
        depois = re.search(r"<depois>\n?(.*?)\n?</depois>", corpo, flags=re.S)
        if depois:
            edicoes.append((m.group(1).strip(), antes.group(1) if antes else "", depois.group(1)))
    resumo = re.search(r"<resumo>(.*?)</resumo>", texto or "", flags=re.S)
    return edicoes, (resumo.group(1).strip() if resumo else "")


def aplicar_em_memoria(edicoes: list) -> tuple[dict, str]:
    """{arquivo: (texto antigo, texto novo)} ou erro."""
    novos: dict = {}
    for nome, antes, depois in edicoes:
        if not re.fullmatch(r"[a-z_][a-z0-9_]*\.py", nome):
            return {}, f"nome de arquivo estranho: {nome}"
        arq = PASTA / nome
        antigo = novos[nome][1] if nome in novos else (arq.read_text(encoding="utf-8") if arq.exists() else None)
        if antigo is None:
            if antes.strip():
                return {}, f"o arquivo {nome} não existe"
            novos[nome] = ("", depois.rstrip() + "\n")
            continue
        if not antes.strip():
            novo = antigo.rstrip("\n") + "\n\n\n" + depois.rstrip() + "\n"
        else:
            n = antigo.count(antes)
            if n != 1:
                return {}, f"não achei o trecho certinho em {nome} ({n} vezes)"
            novo = antigo.replace(antes, depois)
        linhas_novas = set(novo.splitlines())
        for linha in antigo.splitlines():  # toda linha com trava de segurança tem que continuar igualzinha
            if any(t in linha for t in TRAVAS) and linha not in linhas_novas:
                return {}, f"a mudança mexia numa trava de segurança ({linha.strip()[:60]}), então recusei"
        original = novos[nome][0] if nome in novos else antigo
        novos[nome] = (original, novo)
    return novos, ""


def _compila(nome: str, texto: str) -> str:
    with tempfile.TemporaryDirectory() as d:
        alvo = Path(d) / nome
        alvo.write_text(texto, encoding="utf-8")
        try:
            py_compile.compile(str(alvo), doraise=True)
        except py_compile.PyCompileError as e:
            return str(e).splitlines()[-1][:200]
    return ""


def melhorar(pedido: str, pensar, perguntar, avisar=print) -> str:
    """pensar(sistema, pedido, max_tokens) -> texto; perguntar(texto, "confirmar") -> "sim"/"nao"."""
    mapa = "\n".join(c for c in (_contorno(p) for p in _modulos()) if c)
    escolha = _json(pensar("Você responde só JSON.", PEDIDO_ESCOLHER.format(pedido=pedido, mapa=mapa), 300))
    nome = str(escolha.get("arquivo") or "assistente.py")
    arq = PASTA / Path(nome).name
    if not arq.exists():
        arq = PASTA / "assistente.py"
    funcoes = [str(f) for f in (escolha.get("funcoes") or [])][:4]
    avisar(f"  [melhorar] mexendo em {arq.name}: {', '.join(funcoes) or 'começo do arquivo'}")
    codigo = _trechos(arq, funcoes)
    resposta = pensar("Você é uma programadora Python cuidadosa.",
                      PEDIDO_EDITAR.format(pedido=pedido, arquivo=arq.name, codigo=codigo), 4000)
    edicoes, resumo = extrair_edicoes(resposta or "")
    if not edicoes:
        return f"Não consegui montar a mudança. {resumo}".strip()
    novos, erro = aplicar_em_memoria(edicoes)
    if erro:
        return f"Não apliquei: {erro}."
    for n, (_, texto) in novos.items():
        falha = _compila(n, texto)
        if falha:
            return f"A mudança em {n} quebrava o código ({falha}), então não apliquei."
    linhas = 0
    for n, (velho, novo) in novos.items():
        diff = list(difflib.unified_diff(velho.splitlines(), novo.splitlines(), f"{n} (antes)", f"{n} (depois)",
                                         lineterm="", n=1))
        linhas += sum(1 for l in diff if l[:1] in "+-" and not l.startswith(("+++", "---")))
        avisar("\n".join("    " + l for l in diff[:80]) + ("\n    ..." if len(diff) > 80 else ""))
    if perguntar(f"Quero mudar {', '.join(novos)} ({linhas} linhas): {resumo or 'veja na tela'}. Posso aplicar?",
                 "confirmar") != "sim":
        return "Tá, não mudei nada."
    pasta = VERSOES / time.strftime("%Y%m%d-%H%M%S")
    n = 1
    while pasta.exists():
        pasta = VERSOES / (time.strftime("%Y%m%d-%H%M%S") + f"-{n}")
        n += 1
    pasta.mkdir(parents=True)
    for n, (velho, novo) in novos.items():
        alvo = PASTA / n
        if alvo.exists():
            shutil.copy2(alvo, pasta / n)
        else:
            (pasta / (n + ".novo")).write_text("", encoding="utf-8")  # marca: arquivo criado agora
        alvo.write_text(novo, encoding="utf-8")
    return (f"Pronto, me melhorei: {resumo or 'mudei ' + ', '.join(novos)}. "
            "Para valer, me desliga e liga de novo. Se não gostar, rode python assistente.py --desfazer.")


def desfazer() -> str:
    if not VERSOES.exists() or not any(VERSOES.iterdir()):
        return "Não tem nenhuma mudança minha para desfazer."
    ultima = sorted((p for p in VERSOES.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime)[-1]
    feitos = []
    for copia in ultima.iterdir():
        if copia.name.endswith(".novo"):
            (PASTA / copia.name[:-5]).unlink(missing_ok=True)
        else:
            shutil.copy2(copia, PASTA / copia.name)
        feitos.append(copia.name.removesuffix(".novo"))
    shutil.rmtree(ultima)
    return f"Voltei {', '.join(feitos)} para como era antes ({ultima.name})."

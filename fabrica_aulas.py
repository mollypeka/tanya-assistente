"""Fábrica de aulas da Tanya: exemplos novos para o treino (LoRA), feitos SÓ por professoras de licença aberta.

Duas aulas:
  fundo   respostas aprofundadas: uma professora aberta cria uma pergunta difícil e responde com detalhe,
          do jeito da Tanya (no estilo do modo texto).
  agente  terminal, tarefas e arquivos DE VERDADE: a professora decide a ação no formato da Tanya
          (<comando>, <ler>, <terminal>), a ação RODA de fato numa pasta de aula (só leitura, comandos
          seguros), ela vê o resultado no mesmo formato do uso real e segue até terminar a tarefa.

Nenhuma resposta é escrita por IA fechada (Claude, Gemini, GPT, Grok...). As aulas ficam no cofre
(Cerebro-Tanya/Aprendizado/tarefas.jsonl, privado) e o treino.py --caderno as junta.

    python fabrica_aulas.py --fundo 20 --agente 10
"""

import argparse
import datetime
import json
import random
import re
import subprocess
import sys
from pathlib import Path

PASTA = Path(__file__).resolve().parent
sys.path.insert(0, str(PASTA))
import capacidades  # noqa: E402
import professoras  # noqa: E402

COFRE = PASTA / "Cerebro-Tanya"
ARQ = COFRE / "Aprendizado" / "tarefas.jsonl"
SALA = PASTA / "Treino" / "sala-de-aula"  # pasta de aula: os arquivos que a professora cria para a tarefa
MAX_PASSOS = 4

AREAS_FUNDO = [
    "programação em Python (código de verdade, com explicação)", "achar e corrigir o bug de um trecho de código",
    "redes de computadores (TCP/IP, DNS, portas, roteamento)", "segurança ofensiva em alvo autorizado (pentest, CTF)",
    "segurança defensiva (endurecer um servidor, ler logs, responder a incidente)", "Linux e Kali na linha de comando",
    "Windows e PowerShell", "matemática ou lógica com raciocínio passo a passo", "explicar um conceito de ciência",
    "planejar um projeto de software do zero", "banco de dados e SQL", "inteligência artificial e aprendizado de máquina",
]


# ---------------- o jeito dela ----------------

def personalidade(maximo: int = 1200) -> str:
    p = PASTA / "personalidade.txt"
    return p.read_text(encoding="utf-8").strip()[:maximo] if p.exists() else ""


def _assistente():
    import assistente
    return assistente


def sistema_fundo() -> str:
    a = _assistente()
    return f"Você é a Tanya, IA pessoal do Comandante. Fale sempre em português do Brasil.\n\n{personalidade()}\n\n{a.ESTILO_TEXTO}"


def sistema_agente() -> str:
    a = _assistente()
    return sistema_fundo() + "\n\n" + a.INSTRUCOES_ACOES.format(terminal="PowerShell")


# ---------------- professora (só licença aberta) ----------------

def consultar(prompt: str, perguntar=None) -> tuple[str, str] | None:
    r = (perguntar or professoras.perguntar)(prompt)
    if not r:
        return None
    texto, quem = r
    if not any(a in quem.lower() for a in professoras.ABERTOS):
        return None  # nunca aprender com modelo fechado
    texto = re.sub(r"<think>.*?</think>", "", texto or "", flags=re.S).strip()
    return (texto, quem) if texto else None


def _json(texto: str):
    m = re.search(r"\{.*\}", texto, re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except ValueError:
        return None


# ---------------- aula: respostas aprofundadas ----------------

def aula_fundo(area: str, perguntar=None) -> dict | None:
    q = consultar(f"Crie UMA pergunta difícil e realista que o Comandante — brasileiro que programa, mexe com "
                  f"segurança e pentest autorizado, e usa Windows com Kali no WSL — faria à IA dele, sobre: {area}. "
                  "Escreva só a pergunta, em português, sem responder.", perguntar)
    if not q:
        return None
    pergunta = q[0].strip().strip('"')
    r = consultar(f"Você vai responder COMO a Tanya. Quem ela é:\n{personalidade()}\n\n"
                  "Responda por TEXTO, com profundidade: raciocine com calma, explique passo a passo, dê exemplos e "
                  "código quando ajudar e confira se está correto. Se não tiver certeza de algo, diga. Mantenha o "
                  "jeito dela (direta, espirituosa), mas a prioridade é a resposta estar CERTA e COMPLETA. "
                  "Português do Brasil. Escreva só a resposta dela.\n\n"
                  f"Pergunta do Comandante: {pergunta}", perguntar)
    if not r or len(r[0]) < 300:
        return None
    return {"tipo": "fundo", "professora": r[1], "data": datetime.datetime.now().isoformat(timespec="seconds"),
            "messages": [{"role": "system", "content": sistema_fundo()}, {"role": "user", "content": pergunta},
                         {"role": "assistant", "content": r[0]}]}


# ---------------- aula: terminal, tarefas e arquivos ----------------

LEITURA = {"get-childitem", "gci", "dir", "ls", "get-content", "gc", "type", "cat", "select-string", "sls",
           "findstr", "measure-object", "measure", "get-date", "get-location", "pwd",
           "get-item", "test-path", "sort-object", "sort", "select-object", "select", "where-object", "where", "?",
           "format-table", "ft", "format-list", "fl", "group-object", "convertfrom-json", "convertfrom-csv",
           "import-csv", "python", "py", "get-filehash", "foreach-object", "%", "out-string", "get-unique"}
# nada de sair da pasta de aula: sem unidades (C:, env:, hkcu:...), sem caminho a partir da raiz, sem variáveis
PROIBIDO = re.compile(r"[>;&`$]|\.\.|\b[a-z]+:|(^|[\s|'\"])[\\/]|~|invoke|iex|remove-|set-|new-|copy-|move-|rename-|"
                      r"out-file|add-content|start-|stop-|clear-|\bdel\b|\brm\b|\berase\b|\brd\b|\bmkdir\b|\bmd\b|"
                      r"https?:|download|webclient|-c\b|-m\b", re.I)


def comando_seguro(cmd: str) -> bool:
    """Só leitura dentro da pasta de aula: cada parte do pipe começa com um comando de leitura."""
    if not cmd.strip() or PROIBIDO.search(cmd) or capacidades.perigoso(cmd):
        return False
    for parte in cmd.split("|"):
        palavras = parte.strip().split()
        if not palavras or palavras[0].lower() not in LEITURA:
            return False
        if palavras[0].lower() in ("python", "py") and palavras[1:] not in (["--version"], ["-V"]):
            return False
    return True


def rodar_na_sala(cmd: str, sala: Path, rodar=subprocess.run) -> str | None:
    """Roda como o rodar_comando de verdade (mesmo formato de resultado), mas na pasta de aula."""
    if not comando_seguro(cmd):
        return None
    try:
        r = rodar(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=30,
                  cwd=str(sala), encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return "O comando passou de 30 segundos e eu parei."
    saida = (r.stdout + ("\n" + r.stderr if r.stderr.strip() else "")).strip()
    return f"{'Rodei' if r.returncode == 0 else 'Deu erro (código ' + str(r.returncode) + ')'}: {saida[-1500:] or 'sem saída'}"


def ler_na_sala(nome: str, sala: Path) -> str | None:
    arq = (sala / Path(nome).name)
    if not re.fullmatch(r"[\w.\- ]{1,80}", Path(nome).name) or not arq.is_file():
        return f"Não achei o arquivo {nome}. Coloca ele na pasta \"Para ler\" que eu acho."
    texto = arq.read_text(encoding="utf-8", errors="replace").strip()
    return f"Li o arquivo {arq.name}.\n\nConteúdo de {arq.name}:\n{texto[:2500]}"


def montar_sala(sala: Path, perguntar=None) -> list[str]:
    """A professora cria os arquivos da pasta de aula (eu não escrevo o conteúdo)."""
    r = consultar('Crie de 4 a 6 arquivos pequenos e realistas da pasta de trabalho de um programador brasileiro '
                  '(por exemplo: um script Python com um bug, um log de servidor com erros, uma planilha CSV, '
                  'anotações, um config JSON). Responda SOMENTE com JSON assim: '
                  '{"arquivos": [{"nome": "exemplo.py", "conteudo": "..."}]}', perguntar)
    dados = _json(r[0]) if r else None
    if not dados:
        return []
    sala.mkdir(parents=True, exist_ok=True)
    nomes = []
    for a in dados.get("arquivos", [])[:6]:
        nome, conteudo = str(a.get("nome", "")), str(a.get("conteudo", ""))
        if re.fullmatch(r"[\w\-]{1,40}\.[a-z]{1,5}", nome) and conteudo:
            (sala / nome).write_text(conteudo[:4000], encoding="utf-8")
            nomes.append(nome)
    return nomes


def _conversa_em_texto(msgs: list) -> str:
    rotulo = {"user": "COMANDANTE (ou RESULTADO das ações dela)", "assistant": "TANYA"}
    return "\n\n".join(f"{rotulo[m['role']]}:\n{m['content']}" for m in msgs if m["role"] != "system")


def aula_agente(sala: Path, arquivos: list[str], perguntar=None, rodar=subprocess.run, terminal_falar=None) -> dict | None:
    t = consultar("Crie UMA tarefa que o Comandante pediria para a IA dele fazer no PC, usando o terminal, que se "
                  "resolve só LENDO coisas na pasta de trabalho dela (listar, abrir e ler arquivos, procurar um texto, "
                  "contar linhas, achar um erro num log, conferir um dado de uma planilha, ver a versão do Python). "
                  f"Os arquivos da pasta são: {', '.join(arquivos)}. Escreva só o pedido, curto, em português.", perguntar)
    if not t:
        return None
    sistema = sistema_agente()
    msgs = [{"role": "system", "content": sistema}, {"role": "user", "content": t[0].strip().strip('"')}]
    continuar = _assistente().PEDIDO_CONTINUAR
    feitas, quem = set(), t[1]
    for _ in range(MAX_PASSOS + 1):
        r = consultar(f"{sistema}\n\n---\nConversa até agora:\n{_conversa_em_texto(msgs)}\n\n---\nEscreva SOMENTE a "
                      "próxima fala da TANYA. Se precisar agir, use UMA marcação por vez e não invente o resultado.",
                      perguntar)
        if not r:
            return None
        fala = re.sub(r"^\s*TANYA:\s*", "", r[0]).strip()
        quem = r[1]
        msgs.append({"role": "assistant", "content": fala})
        _, acoes = capacidades.separar_acoes(fala)
        if not acoes:  # terminou: precisa ter agido ao menos uma vez
            return {"tipo": "agente", "professora": quem, "data": datetime.datetime.now().isoformat(timespec="seconds"),
                    "messages": msgs} if feitas else None
        feitos = []
        for tipo, valor in acoes[:2]:
            if (tipo, valor) in feitas:
                return None
            feitas.add((tipo, valor))
            if tipo == "comando":
                cru = rodar_na_sala(valor, sala, rodar)
            elif tipo == "ler":
                cru = ler_na_sala(valor, sala)
            elif tipo == "terminal" and terminal_falar and re.fullmatch(r"(varrer|portas|web)\s+(127\.0\.0\.1|localhost)", valor):
                cru = terminal_falar(valor)
            else:
                cru = None
            if cru is None:
                return None  # ação fora da aula segura: descarta a aula inteira
            feitos.append((tipo, valor, cru))
        texto = "\n".join(f"- <{tp}>{v}</{tp}>:\n{c[-3000:]}" for tp, v, c in feitos)
        msgs.append({"role": "user", "content": continuar.format(feitos=texto)})
    return None  # não terminou dentro dos passos


# ---------------- guardar ----------------

def guardar(aula: dict, arq: Path = ARQ) -> None:
    arq.parent.mkdir(parents=True, exist_ok=True)
    with arq.open("a", encoding="utf-8") as f:
        f.write(json.dumps(aula, ensure_ascii=False) + "\n")


def fabricar(fundo: int, agente: int, perguntar=None, mostrar=print) -> dict:
    feitas = {"fundo": 0, "agente": 0, "falhas": 0}
    falhas_seguidas = 0
    areas = AREAS_FUNDO[:]
    random.shuffle(areas)
    for i in range(fundo):
        aula = aula_fundo(areas[i % len(areas)], perguntar)
        if aula:
            guardar(aula)
            feitas["fundo"] += 1
            falhas_seguidas = 0
            mostrar(f"  [aula fundo {feitas['fundo']}/{fundo}] {aula['professora']}: {aula['messages'][1]['content'][:70]}")
        else:
            feitas["falhas"] += 1
            falhas_seguidas += 1
            if falhas_seguidas >= 4:
                mostrar("  [aulas] as professoras pararam de responder (limite do dia?). Paro aqui; amanhã continua.")
                return feitas
    terminal_falar = None
    try:
        import terminal
        if terminal.kali_pronto():
            terminal_falar = lambda v: terminal.falar(v, lambda *_: False)  # noqa: E731
    except Exception:
        pass
    sala, arquivos = None, []
    for i in range(agente):
        if i % 5 == 0:  # pasta de aula nova a cada 5 tarefas
            sala = SALA / datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            arquivos = montar_sala(sala, perguntar)
            if not arquivos:
                mostrar("  [aulas] não consegui montar a pasta de aula agora.")
                break
        aula = aula_agente(sala, arquivos, perguntar, terminal_falar=terminal_falar)
        if aula:
            guardar(aula)
            feitas["agente"] += 1
            falhas_seguidas = 0
            passos = sum(1 for m in aula["messages"] if m["role"] == "assistant")
            mostrar(f"  [aula agente {feitas['agente']}/{agente}] {passos} passos: {aula['messages'][1]['content'][:70]}")
        else:
            feitas["falhas"] += 1
            falhas_seguidas += 1
            if falhas_seguidas >= 6:
                mostrar("  [aulas] muitas falhas seguidas. Paro aqui; amanhã continua.")
                break
    return feitas


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fundo", type=int, default=20)
    ap.add_argument("--agente", type=int, default=10)
    a = ap.parse_args()
    print(fabricar(a.fundo, a.agente))

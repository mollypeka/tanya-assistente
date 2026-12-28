"""Treino da Tanya: ela ganha PARÂMETROS NOVOS (um adaptador LoRA) aprendendo com as aulas e as correções.

O cérebro original fica intacto; o LoRA é uma camada nova de parâmetros por cima dele. Depois o resultado vira
um modelo novo no Ollama (ex.: tanya:4b-v2) e o antigo continua lá para comparar ou voltar.

Passos (cada um pode ser rodado sozinho):
  python treino.py --caderno            monta Treino/caderno.jsonl com as aulas boas e as corrigidas
  python treino.py --treinar [4b|9b]    treina o LoRA (precisa do ambiente de treino, veja abaixo)
  python treino.py --ollama  [4b|9b]    junta, converte para GGUF e cria tanya:<tamanho>-vN no Ollama
  python treino.py --provar  [4b|9b]    prova (prova.py): a última versão treinada contra a de antes
  python treino.py --tudo    [4b|9b]    os quatro em sequência (caderno, treino, Ollama e prova)

O que entra no treino (nada de outras IAs respondendo por ela):
  - só respostas do cérebro próprio dela (quem = tanya);
  - a correção que o Fábio escreveu na aula vale mais que tudo (entra 3 vezes);
  - nota de professora < 8 com correção: entra a resposta corrigida (2 vezes);
  - nota >= 8 (ou nota do Fábio >= 7): entra a resposta dela como estava;
  - só correções de professoras de licença aberta (professoras.ABERTOS).

Ambiente de treino (fica fora do projeto, em %USERPROFILE%\\.tanya-treino):
  venv\\        Python com PyTorch (CUDA), transformers, peft
  base-4b\\     os pesos originais em que o LoRA é treinado (baixados uma vez)
"""

import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

PASTA = Path(__file__).resolve().parent
TREINO = PASTA / "Treino"                                  # caderno e adaptadores (vão para o backup do Drive)
FORA = Path(os.environ.get("USERPROFILE", Path.home())) / ".tanya-treino"  # pesos grandes e o Python de treino
BASES = {"4b": "Qwen/Qwen3.5-4B", "9b": "Qwen/Qwen3.5-9B"}  # de onde vêm os pesos originais (Apache 2.0)
ABERTOS = ("gpt-oss", "qwen", "deepseek", "glm", "kimi", "nemotron")


def _jsonl(arq: Path) -> list[dict]:
    linhas = []
    if arq.exists():
        for l in arq.read_text(encoding="utf-8").splitlines():
            try:
                linhas.append(json.loads(l))
            except ValueError:
                pass
    return linhas


def sistema_curto() -> str:
    p = PASTA / "personalidade.txt"
    pers = p.read_text(encoding="utf-8").strip() if p.exists() else ""
    return ("Você é a Tanya, assistente pessoal de voz do Fábio. Fale português do Brasil, "
            "curto e natural, sem markdown.\n\n" + pers)[:4000]


def jeito_novo(texto: str) -> str:
    """Conversas antigas diziam "Comandante" e o sobrenome do anime: o treino não repete isso."""
    return re.sub(r"\bComandante\b", "Fábio", texto).replace("Tanya Degurechaff", "Tanya")


def montar_caderno(cofre: Path, destino: Path | None = None) -> tuple[Path, dict]:
    aulas = _jsonl(cofre / "Aprendizado" / "aulas.jsonl")
    correcoes: dict = {}
    for c in _jsonl(cofre / "Aprendizado" / "correcoes.jsonl"):
        if any(a in str(c.get("professora", "")).lower() for a in ABERTOS):
            correcoes[c.get("data")] = c  # a mais recente vale
    sistema = sistema_curto()
    exemplos, conta = [], {"do_comandante": 0, "corrigidas": 0, "boas": 0, "fundo": 0, "agente": 0, "fora": 0}
    for a in aulas:
        if a.get("quem") != "tanya" or not a.get("pedido"):
            conta["fora"] += 1
            continue
        c = correcoes.get(a.get("data"), {})
        if a.get("correcao"):
            resposta, vezes, tipo = a["correcao"], 3, "do_comandante"
        elif c.get("correcao") and c.get("nota", 10) < 8:
            resposta, vezes, tipo = c["correcao"], 2, "corrigidas"
        elif (c and c.get("nota", 0) >= 8) or (a.get("nota") is not None and a["nota"] >= 7):
            resposta, vezes, tipo = a["resposta"], 1, "boas"
        else:
            conta["fora"] += 1
            continue
        conta[tipo] += 1
        ex = {"messages": [{"role": "system", "content": sistema}, {"role": "user", "content": a["pedido"]},
                           {"role": "assistant", "content": jeito_novo(resposta.strip())}]}
        exemplos += [ex] * vezes
    # aulas da fábrica (fabrica_aulas.py): respostas aprofundadas e tarefas de vários passos no terminal.
    # Cada passo da tarefa vira um exemplo, para ela aprender TODAS as decisões (o treino aprende a última fala).
    for t in _jsonl(cofre / "Aprendizado" / "tarefas.jsonl"):
        msgs = t.get("messages") or []
        if not any(a in str(t.get("professora", "")).lower() for a in ABERTOS) or len(msgs) < 3:
            conta["fora"] += 1
            continue
        conta["agente" if t.get("tipo") == "agente" else "fundo"] += 1
        exemplos += [{"messages": msgs[:i + 1]} for i, m in enumerate(msgs) if m.get("role") == "assistant"]
    random.Random(42).shuffle(exemplos)
    destino = destino or TREINO / "caderno.jsonl"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in exemplos), encoding="utf-8")
    conta["exemplos"] = len(exemplos)
    return destino, conta


def _achar_cofre() -> Path:
    if os.getenv("TANYA_COFRE"):
        return Path(os.environ["TANYA_COFRE"])
    return PASTA / "Cerebro-Tanya"


def proxima_versao(tamanho: str) -> str:
    """tanya:4b-v2, v3... (olha os adaptadores já treinados)."""
    feitas = [int(m.group(1)) for p in (TREINO / "adaptadores").glob(f"{tamanho}-v*")
              if (m := re.search(r"-v(\d+)$", p.name))]
    return f"{tamanho}-v{max(feitas, default=1) + 1}"


def ponto_de_controle(tamanho: str) -> Path:
    """Onde o treino em andamento se guarda, para continuar se o PC desligar no meio."""
    return TREINO / "em_andamento" / f"{tamanho}.pt"


def assinatura(caderno: Path, tamanho: str, epocas: float) -> str:
    """Só dá para continuar um treino se o caderno, o tamanho e as épocas forem os mesmos."""
    return hashlib.sha256(caderno.read_bytes() + f"|{tamanho}|{float(epocas)}".encode()).hexdigest()


def versoes_para_comparar(tamanho: str) -> tuple[str, str]:
    """(anterior, nova) para a prova: a última treinada contra a de antes dela (a v2 contra a original)."""
    nova = int(proxima_versao(tamanho).rsplit("-v", 1)[1]) - 1
    anterior = f"tanya:{tamanho}" if nova <= 2 else f"tanya:{tamanho}-v{nova - 1}"
    return anterior, f"tanya:{tamanho}-v{nova}"


def provar(tamanho: str) -> None:
    """Aplica a prova na versão anterior e na nova e mostra o placar (prova.py)."""
    import prova
    anterior, nova = versoes_para_comparar(tamanho)
    print(f"\n[prova] {anterior} x {nova}")
    print(prova.quadro([prova.aplicar(anterior), prova.aplicar(nova)]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--caderno", action="store_true")
    ap.add_argument("--treinar", nargs="?", const="4b")
    ap.add_argument("--ollama", nargs="?", const="4b")
    ap.add_argument("--tudo", nargs="?", const="4b")
    ap.add_argument("--provar", nargs="?", const="4b")
    ap.add_argument("--epocas", type=float, default=3)
    a = ap.parse_args()
    tudo_parado = bool(a.tudo) and ponto_de_controle(a.tudo).exists()
    if tudo_parado:
        print("[treino] há um treino parado no meio: mantenho o mesmo caderno para continuar de onde parou.")
    if a.caderno or (a.tudo and not tudo_parado):
        arq, conta = montar_caderno(_achar_cofre())
        print(f"caderno: {arq} -> {conta}")
    if a.treinar or a.tudo:
        import treino_lora
        treino_lora.treinar(a.treinar or a.tudo, a.epocas)
    if a.ollama or a.tudo:
        import treino_lora
        treino_lora.para_ollama(a.ollama or a.tudo)
    if a.provar or a.tudo:  # a nova versão só vale se a prova mostrar que melhorou
        provar(a.provar or a.tudo)


if __name__ == "__main__":
    main()

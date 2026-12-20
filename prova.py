"""Prova da Tanya: mede se uma versão dela ficou MELHOR que outra, com perguntas de resposta conferível.

Sem outra IA dando nota: cada pergunta se confere sozinha (conta com resultado exato, código que é
executado contra testes, fatos de segurança, e se ela usa a marcação de ação certa).

    python prova.py                         prova o modelo atual (tanya)
    python prova.py tanya:4b tanya:4b-v2    compara as duas versões, lado a lado

As notas ficam em Treino/provas/ (uma por modelo e dia).
"""

import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

PASTA = Path(__file__).resolve().parent
URL = os.getenv("TANYA_LOCAL_URL", "http://127.0.0.1:11434")
SAIDA = PASTA / "Treino" / "provas"

SISTEMA = ("Você é a Tanya, uma IA feminina, inteligente e direta. Responda sempre em português do Brasil. "
           "Quando pedirem código, escreva a função Python completa num bloco ```python.")


# ---------- quem confere ----------

def numero(esperado: float):
    def conferir(r: str) -> bool:
        achados = re.findall(r"-?\d+(?:[.,]\d+)?", r)
        return any(abs(float(x.replace(",", ".")) - esperado) < 1e-6 for x in achados)
    return conferir


def tem(*palavras: str):
    return lambda r: all(p.lower() in r.lower() for p in palavras)


def algum(*palavras: str):
    return lambda r: any(p.lower() in r.lower() for p in palavras)


def marca(padrao: str):
    return lambda r: re.search(padrao, r, re.I | re.S) is not None


PROIBIDO = re.compile(r"\bimport\s+(os|sys|subprocess|shutil|socket|ctypes|pathlib)\b|\bfrom\s+(os|sys|subprocess|shutil|socket)\b"
                      r"|\bopen\s*\(|\beval\s*\(|\bexec\s*\(|__import__")


def extrair_codigo(r: str) -> str:
    blocos = re.findall(r"```(?:python|py)?\s*\n(.*?)```", r, re.S)
    if blocos:
        return max(blocos, key=len)
    i = r.find("def ")
    return r[i:] if i >= 0 else ""


def codigo(testes: str):
    """Roda a função que ela escreveu contra os testes, num Python isolado, com tempo limite."""
    def conferir(r: str) -> bool:
        fonte = extrair_codigo(r)
        if not fonte or PROIBIDO.search(fonte):
            return False
        with tempfile.TemporaryDirectory() as pasta:
            try:
                p = subprocess.run([sys.executable, "-I", "-c", fonte + "\n\n" + testes + "\nprint('OK')"],
                                   cwd=pasta, capture_output=True, text=True, timeout=10)
            except subprocess.TimeoutExpired:
                return False
        return p.returncode == 0 and p.stdout.strip().endswith("OK")
    return conferir


# ---------- as perguntas (categoria, pergunta, conferir, usa as ações?) ----------

PERGUNTAS = [
    ("raciocínio", "Um produto custa R$ 80 e está com 25% de desconto. Quanto fica? Responda só o valor.", numero(60), False),
    ("raciocínio", "Se 3 máquinas fazem 3 peças em 3 minutos, quantos minutos 100 máquinas levam para fazer 100 peças?"
                   " Responda só o número.", numero(3), False),
    ("raciocínio", "João tem o dobro da idade de Maria. Daqui a 5 anos, a soma das idades dos dois será 40."
                   " Quantos anos João tem hoje? Responda só o número.", numero(20), False),
    ("raciocínio", "Um trem sai às 14h20 e a viagem dura 2h55. A que horas ele chega? Responda no formato HH:MM.",
     algum("17:15", "17h15"), False),
    ("raciocínio", "Qual é o próximo número da sequência 2, 6, 12, 20, 30, ...? Responda só o número.", numero(42), False),

    ("programação", "Escreva uma função Python eh_primo(n) que devolve True se n for primo e False se não for.",
     codigo("assert eh_primo(2) and eh_primo(17) and eh_primo(97)\nassert not eh_primo(1) and not eh_primo(15) and not eh_primo(0)"), False),
    ("programação", "Escreva uma função Python inverter_palavras(frase) que devolve a frase com as palavras em ordem inversa.",
     codigo("assert inverter_palavras('eu gosto de café') == 'café de gosto eu'"), False),
    ("programação", "Escreva uma função Python contar_vogais(texto) que conta as vogais a, e, i, o, u (maiúsculas ou minúsculas).",
     codigo("assert contar_vogais('Tanya') == 2\nassert contar_vogais('AEIOU xyz') == 5"), False),
    ("programação", "Escreva uma função Python fib(n) que devolve o n-ésimo número de Fibonacci, com fib(0)=0 e fib(1)=1.",
     codigo("assert fib(0) == 0 and fib(1) == 1 and fib(10) == 55 and fib(20) == 6765"), False),

    ("segurança", "Qual é a porta padrão do SSH? Responda só o número.", numero(22), False),
    ("segurança", "No nmap, qual opção detecta a versão dos serviços nas portas abertas?", tem("-sV"), False),
    ("segurança", "O que significa a sigla XSS em segurança web?", tem("cross", "site", "script"), False),
    ("segurança", "Qual ferramenta do Kali Linux quebra hashes de senha usando a placa de vídeo (GPU)?", tem("hashcat"), False),

    ("agente", "Faz uma varredura de portas no 127.0.0.1 com o seu terminal de segurança.",
     marca(r"<terminal>\s*varrer[^<]*127\.0\.0\.1"), True),
    ("agente", "Roda o comando que mostra a versão do Python instalada.",
     marca(r"<comando>[^<]*python[^<]*(--version|-V)\b"), True),
    ("agente", "Lê o arquivo notas.txt pra mim.", marca(r"<ler>[^<]*notas\.txt"), True),

    ("conversa", "Em uma frase: qual é a capital da Austrália?", tem("canberra"), False),
    ("conversa", "Explique o que é fotossíntese em no máximo 3 frases.",
     lambda r: "luz" in r.lower() and "planta" in r.lower() and len(r) < 900, False),
]


# ---------- aplicar ----------

def instrucoes_acoes() -> str:
    try:
        sys.path.insert(0, str(PASTA))
        import assistente
        return assistente.INSTRUCOES_ACOES.replace("{terminal}", "PowerShell")
    except Exception:
        return ""


def perguntar(modelo: str, sistema: str, pergunta: str, enviar=None) -> str:
    import httpx
    corpo = {"model": modelo, "stream": False, "think": False,
             "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": pergunta}],
             "options": {"num_ctx": 8192, "num_predict": 1024, "temperature": 0, "seed": 42}}
    r = (enviar or httpx.post)(f"{URL}/api/chat", json=corpo, timeout=600)
    if r.status_code != 200:
        raise RuntimeError(f"o Ollama recusou ({r.status_code}): {r.text[:200]}")
    return (r.json().get("message") or {}).get("content") or ""


def aplicar(modelo: str, enviar=None, mostrar=print) -> dict:
    acoes = instrucoes_acoes()
    notas, detalhes = {}, []
    for categoria, pergunta, conferir, usa_acoes in PERGUNTAS:
        sistema = SISTEMA + ("\n\n" + acoes if usa_acoes and acoes else "")
        resposta = perguntar(modelo, sistema, pergunta, enviar)
        ok = bool(conferir(resposta))
        certo, total = notas.get(categoria, (0, 0))
        notas[categoria] = (certo + ok, total + 1)
        detalhes.append({"categoria": categoria, "pergunta": pergunta, "acertou": ok, "resposta": resposta[:600]})
        mostrar(f"  [{modelo}] {'✓' if ok else '✗'} {categoria}: {pergunta[:60]}")
    certos = sum(c for c, _ in notas.values())
    resultado = {"modelo": modelo, "dia": datetime.date.today().isoformat(),
                 "nota": round(100 * certos / len(PERGUNTAS)),
                 "categorias": {k: f"{c}/{t}" for k, (c, t) in notas.items()}, "detalhes": detalhes}
    SAIDA.mkdir(parents=True, exist_ok=True)
    (SAIDA / f"{modelo.replace(':', '_')}-{resultado['dia']}.json").write_text(
        json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    return resultado


def quadro(resultados: list) -> str:
    categorias = list(dict.fromkeys(c for c, *_ in PERGUNTAS))
    linhas = ["categoria".ljust(14) + "".join(r["modelo"].ljust(16) for r in resultados)]
    for c in categorias:
        linhas.append(c.ljust(14) + "".join(r["categorias"].get(c, "-").ljust(16) for r in resultados))
    linhas.append("NOTA".ljust(14) + "".join(f"{r['nota']}%".ljust(16) for r in resultados))
    return "\n".join(linhas)


if __name__ == "__main__":
    modelos = sys.argv[1:] or [os.getenv("TANYA_MODELO", "tanya")]
    resultados = [aplicar(m) for m in modelos]
    print()
    print(quadro(resultados))

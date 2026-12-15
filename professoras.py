"""Professoras da Tanya: IAs abertas e grátis que CORRIGEM as aulas dela em segundo plano.

Elas nunca respondem pelo Comandante e nunca falam com ele: só leem o caderno de aulas
(Aprendizado/aulas.jsonl), dão uma nota de 0 a 10 e escrevem como a resposta ficaria melhor,
do jeito da Tanya. As correções vão para Aprendizado/correcoes.jsonl. Elas servem para:
  1. a Tanya ver, já na próxima conversa, as lições das respostas que saíram ruins;
  2. os treinos do cérebro dela (a resposta corrigida vale mais).

É o revezamento das IAs grátis da Tanya do celular: quando uma passa do limite do plano grátis,
vai para a próxima. Cada uma só entra se a chave existir.

Só modelos de licença ABERTA ensinam (gpt-oss, Qwen, DeepSeek, GLM, Kimi, Nemotron), porque é permitido
treinar com o que eles escrevem. Gemini, GPT, Claude, Grok, Cohere e Llama ficam de fora.

Ajustes:  TANYA_PROFESSORAS=0  desliga     TANYA_CORRECOES_DIA=40  quantas correções por dia
"""

import datetime
import json
import os
import re
import threading
import time
from pathlib import Path

import httpx

#   nome, variável da chave, endereço (compatível com OpenAI), modelos preferidos (o 1º que existir)
PROVEDORES = [
    ("Cerebras", "CEREBRAS_API_KEY", "https://api.cerebras.ai/v1", ["gpt-oss-120b", "qwen-3-235b", "qwen"]),
    ("Groq", "GROQ_API_KEY", "https://api.groq.com/openai/v1", ["openai/gpt-oss-120b", "qwen/qwen3-32b", "gpt-oss"]),
    ("OpenRouter", "OPENROUTER_API_KEY", "https://openrouter.ai/api/v1",
     ["deepseek/deepseek-chat-v3.1:free", "qwen/qwen3-235b-a22b:free", "openai/gpt-oss-120b:free", "z-ai/glm-4.5-air:free",
      "moonshotai/kimi-k2:free", "deepseek", "qwen", "gpt-oss", "z-ai/glm-5", "glm", "kimi", "nemotron-3-ultra", "nemotron-3.5-super", "nemotron"]),
    ("NVIDIA", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1", ["openai/gpt-oss-120b", "qwen", "deepseek"]),
    ("Chutes", "CHUTES_API_KEY", "https://llm.chutes.ai/v1", ["deepseek", "qwen", "glm"]),
    ("SiliconFlow", "SILICONFLOW_API_KEY", "https://api.siliconflow.cn/v1", ["qwen", "deepseek", "glm"]),
    ("ModelScope", "MODELSCOPE_API_KEY", "https://api-inference.modelscope.cn/v1", ["qwen", "deepseek"]),
    ("Z AI", "ZAI_API_KEY", "https://open.bigmodel.cn/api/paas/v4", ["glm-4.5-flash", "glm-4-flash"]),
    ("LLM7", "LLM7_API_KEY", "https://api.llm7.io/v1", ["gpt-oss", "qwen", "deepseek"]),
    ("Ollama Cloud", "OLLAMA_API_KEY", "https://ollama.com/v1", ["gpt-oss", "qwen", "deepseek"]),
]
# famílias de licença aberta que permitem treinar com as respostas
ABERTOS = ("gpt-oss", "qwen", "deepseek", "glm", "kimi", "nemotron")

PEDIDO = """Você é professora de uma assistente de voz chamada Tanya. Ela é sarcástica, debochada e carinhosa
do jeito dela, fala português do Brasil e responde curto (as respostas são faladas em voz alta).
Personalidade dela:
{personalidade}

O que ela CONSEGUE fazer (não corrija como se ela não pudesse): pensa num cérebro próprio, offline, sem outras IAs;
pesquisa na internet quando precisa de algo atual; estuda sozinha; lê arquivos que o Comandante passa; roda comandos
e instala pacotes depois de ele confirmar; instala skills; guarda memórias com marcações no fim da resposta.
Marcas de tom como [sarcastic] ou [sighing] e <emphasis>...</emphasis> são permitidas (a voz usa), mas com moderação.

O Comandante (usuário) disse:
{pedido}

A Tanya respondeu:
{resposta}

Avalie a resposta: está certa? Atende o pedido? Está no jeito dela, curta e sem markdown?
Responda SÓ com um JSON:
{{"nota": 0 a 10, "problema": "o que ficou ruim, em uma frase (vazio se nada)",
  "correcao": "a resposta melhor, como a própria Tanya falaria (vazio se a nota for 9 ou 10)"}}"""

_descanso: dict = {}  # provedor -> até quando esperar (passou do limite grátis)


def disponiveis() -> list[tuple]:
    if os.getenv("TANYA_PROFESSORAS", "1").strip() == "0":
        return []
    return [p for p in PROVEDORES if os.getenv(p[1], "").strip() and _descanso.get(p[0], 0) < time.time()]


def _modelos(prov: tuple) -> list[str]:
    """Os modelos abertos que o serviço tem hoje, na ordem de preferência."""
    nome, var, url, prefs = prov
    try:
        r = httpx.get(f"{url}/models", headers={"Authorization": f"Bearer {os.getenv(var).strip()}"}, timeout=20)
        ids = [m.get("id", "") for m in r.json().get("data", [])] if r.is_success else []
    except (httpx.HTTPError, ValueError):
        ids = []
    if "openrouter.ai" in url:  # lá só os modelos grátis (terminam em :free); nunca gastar dinheiro
        ids = [i for i in ids if i.endswith(":free")]
        if not ids:
            return []
    if not ids:
        return [prefs[0]] if any(a in prefs[0].lower() for a in ABERTOS) else []
    achados = []
    for pref in prefs:
        for i in ids:
            if pref in i and any(a in i.lower() for a in ABERTOS) and i not in achados:
                achados.append(i)
    return achados


def _modelo(prov: tuple) -> str | None:
    m = _modelos(prov)
    return m[0] if m else None


def perguntar(prompt: str, tentativas: int = 3, espera: float = 20) -> tuple[str, str] | None:
    """(texto, quem) da primeira professora que responder. Grátis vive congestionado: tenta de novo."""
    for tentativa in range(tentativas):
        for prov in disponiveis():
            nome, var, url, _ = prov
            ocupados = 0
            modelos = _modelos(prov)
            for modelo in modelos:
                try:
                    r = httpx.post(f"{url}/chat/completions", timeout=180,
                                   headers={"Authorization": f"Bearer {os.getenv(var).strip()}"},
                                   json={"model": modelo, "messages": [{"role": "user", "content": prompt}],
                                         "max_tokens": 900, "temperature": 0.3})
                except httpx.HTTPError:
                    continue
                if r.status_code == 429 or r.status_code >= 500:
                    ocupados += 1
                    continue
                if not r.is_success:
                    continue
                try:
                    texto = r.json()["choices"][0]["message"]["content"] or ""
                except (ValueError, KeyError, IndexError, TypeError):
                    continue
                if texto.strip():
                    return texto, f"{nome}/{modelo}"
            if modelos and ocupados == len(modelos) and tentativa == tentativas - 1:
                _descanso[nome] = time.time() + 15 * 60  # todos no limite: descansa um pouco
        if tentativa < tentativas - 1:
            time.sleep(espera)
    return None


def _jsonl(arq: Path) -> list[dict]:
    linhas = []
    try:
        for l in arq.read_text(encoding="utf-8").splitlines():
            try:
                linhas.append(json.loads(l))
            except ValueError:
                pass
    except OSError:
        pass
    return linhas


def corrigidas(cofre: Path) -> list[dict]:
    return _jsonl(cofre / "Aprendizado" / "correcoes.jsonl")


def pendentes(cofre: Path) -> list[dict]:
    feitas = {c.get("data") for c in corrigidas(cofre)}
    return [a for a in _jsonl(cofre / "Aprendizado" / "aulas.jsonl")
            if a.get("quem") == "tanya" and a.get("data") not in feitas and a.get("nota") is None]


def corrigir(aula: dict, personalidade: str, consultar=perguntar) -> dict | None:
    achou = consultar(PEDIDO.format(personalidade=personalidade[:2500], pedido=aula["pedido"][:2000],
                                    resposta=aula["resposta"][:2000]))
    if not achou:
        return None
    texto, quem = achou
    m = re.search(r"\{.*\}", texto, re.S)
    try:
        d = json.loads(m.group()) if m else {}
        nota = max(0, min(10, int(float(d.get("nota")))))
    except (ValueError, TypeError):
        return None
    return {"data": aula["data"], "professora": quem, "nota": nota, "problema": str(d.get("problema") or "")[:300],
            "correcao": str(d.get("correcao") or "")[:1500] if nota < 9 else "",
            "corrigido_em": datetime.datetime.now().isoformat(timespec="seconds")}


def corrigir_lote(cofre: Path, personalidade: str, limite: int, consultar=perguntar) -> int:
    hoje = datetime.date.today().isoformat()
    feitas_hoje = sum(1 for c in corrigidas(cofre) if str(c.get("corrigido_em", "")).startswith(hoje))
    feitas = 0
    for aula in pendentes(cofre)[: max(0, limite - feitas_hoje)]:
        c = corrigir(aula, personalidade, consultar)
        if not c:
            break  # sem internet ou todas no limite: tenta outra hora
        with (cofre / "Aprendizado" / "correcoes.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
        feitas += 1
    return feitas


def licoes(cofre: Path, quantas: int = 5) -> str:
    """As últimas respostas que saíram ruins e como deviam ter sido (vai para o prompt dela)."""
    aulas = {a.get("data"): a for a in _jsonl(cofre / "Aprendizado" / "aulas.jsonl")}
    itens = []
    for c in reversed(corrigidas(cofre)):
        a = aulas.get(c.get("data"))
        if a and c.get("correcao") and c.get("nota", 10) < 7:
            itens.append(f"- Pedido: {a['pedido'][:150]}\n  Você disse: {a['resposta'][:150]}\n"
                         f"  Problema: {c['problema'][:150]}\n  Melhor seria: {c['correcao'][:250]}")
        if len(itens) >= quantas:
            break
    return "\n".join(reversed(itens))


def em_segundo_plano(cofre: Path, personalidade: str, avisar=None, intervalo_min: float = 20) -> bool:
    """Corrige algumas aulas por vez enquanto ela está ligada. Devolve False se não há professora."""
    if not disponiveis():
        return False
    limite = int(os.getenv("TANYA_CORRECOES_DIA", "40") or 40)

    def laco():
        time.sleep(60)
        while True:
            try:
                n = corrigir_lote(cofre, personalidade, limite)
                if n:
                    print(f"  [professoras] corrigiram {n} resposta(s) minha(s)")
                    if avisar:
                        avisar(n)
            except Exception as e:
                print(f"  [professoras] não deu agora: {e}")
            time.sleep(intervalo_min * 60)

    threading.Thread(target=laco, daemon=True).start()
    return True

"""Pesquisa na internet para a Tanya: buscar, ler páginas e trazer as fontes.

Ordem de tentativa (tudo grátis):
  1. Gemini com Pesquisa Google (usa a mesma GEMINI_API_KEY; tem limite diário no plano grátis)
  2. DuckDuckGo (página simples, sem chave)
  3. Wikipédia
"""

import html
import json
import os
import re
import urllib.parse
import urllib.request

AGENTE = "Mozilla/5.0 (Linux; Android 14) TanyaAssistente/1.0"


def _baixar(url: str, dados: bytes | None = None, cabecalhos: dict | None = None, limite: int = 2_000_000) -> str:
    pedido = urllib.request.Request(url, data=dados, headers={"User-Agent": AGENTE, **(cabecalhos or {})})
    with urllib.request.urlopen(pedido, timeout=25) as r:
        bruto = r.read(limite)
        tipo = r.headers.get_content_charset() or "utf-8"
    return bruto.decode(tipo, "replace")


def texto_da_pagina(conteudo_html: str) -> str:
    """HTML -> texto corrido (sem menus, scripts e estilos)."""
    t = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer|header|form)\b.*?</\1>", " ", conteudo_html)
    t = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    linhas = [re.sub(r"\s+", " ", l).strip() for l in t.splitlines()]
    return "\n".join(l for l in linhas if len(l) > 40)


def ler_pagina(url: str, max_chars: int = 6000) -> str:
    try:
        return texto_da_pagina(_baixar(url))[:max_chars]
    except Exception as e:
        return f"(não consegui ler {url}: {e})"


def _gemini(consulta: str, modelos: list[str]) -> tuple[str, list[str]] | None:
    chave = os.getenv("GEMINI_API_KEY", "").strip()
    if not chave:
        return None
    corpo = json.dumps({"contents": [{"role": "user", "parts": [{"text":
            f"Pesquise na internet e responda em português do Brasil, com dados atuais e objetivos: {consulta}"}]}],
            "tools": [{"google_search": {}}]}).encode()
    for modelo in dict.fromkeys(modelos):
        try:
            resp = json.loads(_baixar(
                f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
                corpo, {"x-goog-api-key": chave, "Content-Type": "application/json"}))
        except Exception:
            continue
        cand = (resp.get("candidates") or [{}])[0]
        texto = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []))
        fontes = [c.get("web", {}).get("uri", "") for c in cand.get("groundingMetadata", {}).get("groundingChunks", [])]
        if texto.strip():
            return texto.strip(), [f for f in fontes if f][:5]
    return None


def _duckduckgo(consulta: str) -> list[tuple[str, str, str]]:
    pagina = _baixar("https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(consulta) + "&kl=br-pt")
    resultados = []
    for m in re.finditer(r'(?s)class="result__a" href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>',
                         pagina):
        link = html.unescape(m.group(1))
        alvo = urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("uddg", [link])[0]
        titulo = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        resumo = html.unescape(re.sub(r"<[^>]+>", "", m.group(3))).strip()
        resultados.append((titulo, alvo, resumo))
    return resultados[:6]


def _wikipedia(consulta: str) -> tuple[str, str] | None:
    busca = json.loads(_baixar("https://pt.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=1&srsearch="
                               + urllib.parse.quote(consulta)))
    achados = busca.get("query", {}).get("search", [])
    if not achados:
        return None
    titulo = achados[0]["title"]
    d = json.loads(_baixar("https://pt.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(titulo.replace(" ", "_"))))
    return titulo, d.get("extract", "")


def pesquisar(consulta: str, modelos: list[str] | None = None, ler_primeira: bool = True) -> str:
    """Devolve um material de pesquisa (texto + fontes) para o cérebro responder em cima dele."""
    consulta = consulta.strip()
    if not consulta:
        return "(pesquisa vazia)"
    try:
        g = _gemini(consulta, modelos or ["gemini-3.5-flash-lite"])
    except Exception:
        g = None
    if g:
        texto, fontes = g
        return f"Pesquisa Google sobre '{consulta}':\n{texto[:4000]}" + (
            "\nFontes: " + " ".join(fontes) if fontes else "")
    partes = []
    try:
        resultados = _duckduckgo(consulta)
    except Exception as e:
        resultados = []
        partes.append(f"(DuckDuckGo falhou: {e})")
    if resultados:
        partes.append(f"Resultados da busca por '{consulta}':")
        partes += [f"- {t}: {r} ({u})" for t, u, r in resultados]
        if ler_primeira:
            partes.append(f"\nTrecho da primeira página ({resultados[0][1]}):\n{ler_pagina(resultados[0][1], 3000)}")
    else:
        try:
            w = _wikipedia(consulta)
        except Exception:
            w = None
        if w:
            partes.append(f"Wikipédia, {w[0]}:\n{w[1]}")
    return "\n".join(partes) if partes else f"(não achei nada sobre '{consulta}')"

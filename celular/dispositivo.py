"""Ponte da Tanya (Termux) com o app Tanya Device Control (controle real do Android).

O app escuta só no próprio celular (127.0.0.1:8833) e exige o token que aparece em
Tanya Device > Ajustes. Coloque no Termux:
  echo 'export TANYA_DEVICE_TOKEN="o token"' >> ~/.bashrc && source ~/.bashrc

A tarefa roda no app (planeja, olha a tela, age, confere). Quando ele precisa de um "sim"
ou de uma resposta, a Tanya pergunta por voz e manda a resposta de volta.
"""

import json
import os
import time
import urllib.error
import urllib.request

URL = os.getenv("TANYA_DEVICE_URL", "http://127.0.0.1:8833")


class SemApp(Exception):
    pass


def _pedir(metodo: str, caminho: str, dados: dict | None = None, tempo: int = 15) -> dict:
    token = os.getenv("TANYA_DEVICE_TOKEN", "").strip()
    if not token:
        raise SemApp("falta o TANYA_DEVICE_TOKEN (copie em Tanya Device > Ajustes)")
    corpo = json.dumps(dados).encode() if dados is not None else None
    req = urllib.request.Request(URL + caminho, data=corpo, method=metodo,
                                 headers={"X-Tanya-Token": token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=tempo) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode())
        except Exception:
            return {"erro": f"HTTP {e.code}"}
    except (urllib.error.URLError, OSError) as e:
        raise SemApp(f"o app Tanya Device não respondeu ({e}). Abra o app uma vez para ligar a ponte.")


def disponivel() -> bool:
    try:
        return "acessibilidade" in _pedir("GET", "/status", tempo=3)
    except SemApp:
        return False


def status() -> dict:
    return _pedir("GET", "/status")


def executar(objetivo: str, perguntar=None, aprender: bool = False, avisar=None, limite_s: int = 600) -> str:
    """Manda a tarefa e acompanha até o fim.
    perguntar(texto, tipo) -> resposta (str) ou None;  avisar(texto) mostra o andamento."""
    try:
        r = _pedir("POST", "/task", {"objetivo": objetivo, "aprender": aprender})
    except SemApp as e:
        return f"Não consegui falar com o app: {e}"
    if r.get("erro"):
        return f"O app recusou: {r['erro']}"
    inicio, ultima_etapa, respondidas = time.time(), "", set()
    while time.time() - inicio < limite_s:
        time.sleep(1)
        try:
            e = _pedir("GET", "/task")
        except SemApp as err:
            return f"Perdi o contato com o app: {err}"
        p = e.get("pendente")
        if p and p.get("id") not in respondidas:
            respondidas.add(p["id"])
            texto = p.get("pergunta", "") + (f" {p['detalhes']}" if p.get("detalhes") else "")
            resp = perguntar(texto, p.get("tipo", "confirmar")) if perguntar else None
            _pedir("POST", "/confirm", {"id": p["id"], "resposta": resp or "nao"})
        etapa = e.get("etapa", "")
        if avisar and etapa and etapa != ultima_etapa:
            avisar(etapa)
            ultima_etapa = etapa
        if not e.get("ativa"):
            acoes = e.get("acoes", [])[-8:]
            fim = e.get("resultado") if e.get("sucesso") else (e.get("erro") or "não terminou")
            return (f"Tarefa: {objetivo}\nResultado: {'conseguiu' if e.get('sucesso') else 'não conseguiu'} - {fim}\n"
                    f"Habilidade usada: {e.get('habilidade') or 'nenhuma (descobriu pela tela)'}\n"
                    "Últimas ações:\n" + "\n".join(f"- {a}" for a in acoes))
    _pedir("POST", "/stop")
    return "A tarefa passou de 10 minutos e eu parei."


def parar() -> None:
    try:
        _pedir("POST", "/stop")
    except SemApp:
        pass


def habilidades() -> str:
    try:
        lista = _pedir("GET", "/skills").get("lista", [])
    except SemApp as e:
        return str(e)
    return "\n".join(f"- {h['caminho']}: {h['objetivo']} (ok {h['sucessos']}, falhas {h['falhas']}"
                     f"{', precisa revalidar' if h.get('precisa_revalidar') else ''})" for h in lista)

"""Ponte do chat: o app Tanya Device conversa com a Tanya do Termux por aqui (só dentro do celular).

O app manda o que você escreveu (POST /enviar) e busca tudo o que acontece (GET /eventos): suas falas
(também as faladas no microfone), as respostas dela, e linhas de status ("pensando...", "ação: ...").
Só aceita pedidos de 127.0.0.1 com o token do app (TANYA_DEVICE_TOKEN), na porta 8835.
"""

import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PORTA = int(os.getenv("TANYA_CHAT_PORTA", "8835") or 8835)
_eventos: list = []
_cond = threading.Condition()
_prox_id = 1
_ao_receber = None        # função(texto, voz: bool) que o assistente coloca aqui
_estado = {"nome": "Tanya", "versao": "", "cerebro": ""}
_ligada = False


def token_atual() -> str:
    """O token do app. Lê do ~/.bashrc na hora (se você colar um token novo, não precisa religar a Tanya)."""
    try:
        linhas = (os.path.expanduser("~/.bashrc"))
        achados = re.findall(r'TANYA_DEVICE_TOKEN="?([A-Za-z0-9_-]+)', open(linhas, encoding="utf-8").read())
        if achados:
            return achados[-1]
    except OSError:
        pass
    return os.getenv("TANYA_DEVICE_TOKEN", "").strip()


def registrar(tipo: str, texto: str) -> None:
    """tipo: voce | tanya | status"""
    global _prox_id
    if not _ligada or not texto:
        return
    with _cond:
        _eventos.append({"id": _prox_id, "tipo": tipo, "texto": texto, "hora": int(time.time() * 1000)})
        _prox_id += 1
        del _eventos[:-400]
        _cond.notify_all()


def status(texto: str) -> None:
    registrar("status", texto)


def estado(**kw) -> None:
    _estado.update(kw)


class _Pedido(BaseHTTPRequestHandler):
    def log_message(self, *a):  # silencioso
        pass

    def _ok_token(self) -> bool:
        token = token_atual()
        dado = self.headers.get("X-Tanya-Token", "")
        if not token or dado != token:
            self._json(401, {"erro": "token inválido"})
            return False
        return True

    def _json(self, codigo: int, obj) -> None:
        corpo = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        if not self._ok_token():
            return
        url = urlparse(self.path)
        q = parse_qs(url.query)
        if url.path == "/estado":
            return self._json(200, dict(_estado, online=True))
        if url.path == "/eventos":
            desde = int((q.get("desde") or ["0"])[0] or 0)
            espera = min(30.0, float((q.get("espera") or ["25"])[0] or 25))
            fim = time.time() + espera
            with _cond:
                while True:
                    novos = [e for e in _eventos if e["id"] > desde]
                    if novos or time.time() >= fim:
                        break
                    _cond.wait(timeout=max(0.1, fim - time.time()))
            return self._json(200, {"eventos": novos, "ultimo": _prox_id - 1})
        self._json(404, {"erro": "não existe"})

    def do_POST(self):
        if not self._ok_token():
            return
        tamanho = int(self.headers.get("Content-Length", "0") or 0)
        try:
            dados = json.loads(self.rfile.read(min(tamanho, 200_000)).decode() or "{}")
        except ValueError:
            return self._json(400, {"erro": "json inválido"})
        if urlparse(self.path).path == "/enviar":
            texto = str(dados.get("texto", "")).strip()
            if not texto:
                return self._json(400, {"erro": "texto vazio"})
            registrar("voce", texto)
            if _ao_receber:
                _ao_receber(texto, bool(dados.get("voz", True)))
            return self._json(200, {"ok": True})
        self._json(404, {"erro": "não existe"})


def iniciar(ao_receber) -> bool:
    """Liga o servidor (se o token do app existir). Devolve True se ligou."""
    global _ao_receber, _ligada
    _ao_receber = ao_receber
    if not token_atual():
        print("  [chat do app] sem TANYA_DEVICE_TOKEN: o chat do app Tanya Device não vai conectar"
              " (app > Ajustes > Copiar comando).")
        return False
    try:
        servidor = ThreadingHTTPServer(("127.0.0.1", PORTA), _Pedido)
    except OSError as e:
        print(f"  [chat do app] não consegui abrir a porta {PORTA}: {e}")
        return False
    servidor.daemon_threads = True
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    _ligada = True
    print(f"  [chat do app] ligado: abra o app Tanya Device na aba Chat")
    return True

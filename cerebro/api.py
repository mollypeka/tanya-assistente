"""API HTTP (WSGI) por onde os aparelhos conversam com o cérebro.

Escuta só em 127.0.0.1. Para usar de outro aparelho, coloque na frente um servidor com HTTPS.
"""

import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from socketserver import ThreadingMixIn
from uuid import UUID
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from . import contas, nucleo, orcamento
from .claude import FalhaClaude

log = logging.getLogger("tanya.cerebro")

MAX_CORPO = 64 * 1024
MAX_FALA = 4000
TENTATIVAS, JANELA = 5, 300  # logins errados permitidos a cada 5 minutos

_STATUS = {200: "200 OK", 400: "400 Bad Request", 401: "401 Unauthorized", 404: "404 Not Found",
           413: "413 Payload Too Large", 429: "429 Too Many Requests", 500: "500 Internal Server Error",
           502: "502 Bad Gateway"}


class Erro(Exception):
    def __init__(self, codigo: int, mensagem: str):
        super().__init__(mensagem)
        self.codigo = codigo


class Aplicacao:
    def __init__(self, servicos: nucleo.Servicos, url: str | None = None, fundo=None):
        self.servicos, self.url = servicos, url
        self.fundo = fundo or ThreadPoolExecutor(max_workers=2)
        self._erros: dict[str, list[float]] = {}
        self._trava = threading.Lock()

    def __call__(self, env, start_response):
        try:
            codigo, corpo = 200, self._rota(env)
        except Erro as e:
            codigo, corpo = e.codigo, {"erro": str(e)}
        except orcamento.LimiteAtingido as e:
            codigo, corpo = 429, {"erro": str(e)}
        except FalhaClaude as e:
            codigo, corpo = 502, {"erro": str(e)}
        except Exception:
            log.exception("erro na API")
            codigo, corpo = 500, {"erro": "Erro interno."}
        dados = json.dumps(corpo, ensure_ascii=False, default=str).encode()
        start_response(_STATUS[codigo], [("Content-Type", "application/json; charset=utf-8"),
                                         ("Content-Length", str(len(dados))),
                                         ("Cache-Control", "no-store")])
        return [dados]

    def _corpo(self, env) -> dict:
        if not env.get("CONTENT_TYPE", "").startswith("application/json"):
            raise Erro(400, "Envie JSON.")
        try:
            tamanho = int(env.get("CONTENT_LENGTH") or 0)
        except ValueError:
            raise Erro(400, "Tamanho inválido.")
        if tamanho > MAX_CORPO:
            raise Erro(413, "Pedido grande demais.")
        try:
            corpo = json.loads(env["wsgi.input"].read(max(tamanho, 0)))
        except (ValueError, UnicodeDecodeError):
            raise Erro(400, "JSON inválido.")
        if not isinstance(corpo, dict):
            raise Erro(400, "JSON inválido.")
        return corpo

    @staticmethod
    def _texto(corpo: dict, campo: str, maximo: int, obrigatorio: bool = True) -> str | None:
        v = corpo.get(campo)
        if v is None and not obrigatorio:
            return None
        if not isinstance(v, str) or not v.strip() or len(v) > maximo or "\x00" in v:
            raise Erro(400, f"Campo inválido: {campo}.")
        return v.strip()

    def _usuario(self, env):
        tipo, _, token = env.get("HTTP_AUTHORIZATION", "").partition(" ")
        uid = contas.usuario_do_token(token, self.url) if tipo == "Bearer" and token else None
        if not uid:
            raise Erro(401, "Entre de novo.")
        return uid

    def _entrar(self, env) -> dict:
        corpo = self._corpo(env)
        nome, senha = self._texto(corpo, "nome", 100), self._texto(corpo, "senha", 200)
        chave = f"{env.get('REMOTE_ADDR', '')}|{nome.lower()}"
        with self._trava:
            agora = time.monotonic()
            recentes = [t for t in self._erros.get(chave, []) if agora - t < JANELA]
            if len(recentes) >= TENTATIVAS:
                raise Erro(429, "Muitas tentativas. Espere alguns minutos.")
            self._erros[chave] = recentes + [agora]  # conta já, para tentativas simultâneas
        # a senha vai como foi digitada, com eventuais espaços
        token = contas.entrar(nome, corpo["senha"], url=self.url)
        if not token:
            raise Erro(401, "Nome ou senha incorretos.")
        with self._trava:
            self._erros.pop(chave, None)
        return {"token": token}

    def _conversar(self, env) -> dict:
        uid = self._usuario(env)
        corpo = self._corpo(env)
        fala = self._texto(corpo, "fala", MAX_FALA)
        cid = self._texto(corpo, "conversa_id", 36, obrigatorio=False)
        if cid:
            try:
                cid = str(UUID(cid))
            except ValueError:
                raise Erro(400, "Campo inválido: conversa_id.")
        r = nucleo.responder(uid, fala, self.servicos, self.url, conversa_id=cid,
                             dispositivo=self._texto(corpo, "dispositivo", 100, obrigatorio=False))
        self.fundo.submit(nucleo.depois_de_responder, uid, fala, r, self.servicos, self.url)
        return {k: r[k] for k in ("resposta", "conversa_id", "fontes", "busca_por_significado")}

    def _rota(self, env) -> dict:
        metodo, caminho = env.get("REQUEST_METHOD"), env.get("PATH_INFO")
        if (metodo, caminho) == ("GET", "/saude"):
            return {"ok": True}
        if (metodo, caminho) == ("POST", "/entrar"):
            return self._entrar(env)
        if (metodo, caminho) == ("POST", "/conversar"):
            return self._conversar(env)
        raise Erro(404, "Não existe.")


class _Servidor(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class _SemLog(WSGIRequestHandler):
    def log_message(self, *args):
        pass


def criar_servidor(app: Aplicacao, porta: int):
    return make_server("127.0.0.1", porta, app, server_class=_Servidor, handler_class=_SemLog)


def servicos_do_ambiente() -> nucleo.Servicos:
    from . import embeddings, extrator, reflexao, resumidor
    from .claude import novo_cliente

    cliente = novo_cliente()
    return nucleo.Servicos(
        modelo=nucleo.ModeloClaude(cliente),
        gerador=embeddings.Voyage() if os.getenv("VOYAGE_API_KEY") else None,
        extrator=extrator.ExtratorClaude(cliente),
        resumidor=resumidor.ResumidorClaude(cliente),
        reflexor=reflexao.ReflexorClaude(cliente))


def servir(porta: int = 8765) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    s = servicos_do_ambiente()
    with criar_servidor(Aplicacao(s), porta) as servidor:
        print(f"Cérebro em http://127.0.0.1:{porta} (busca por significado: "
              f"{'ligada' if s.gerador else 'desligada, sem VOYAGE_API_KEY'})")
        servidor.serve_forever()

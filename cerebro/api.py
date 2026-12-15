"""API HTTP (WSGI) por onde os aparelhos conversam com o cérebro.

Escuta só em 127.0.0.1. Para usar de outro aparelho, coloque na frente um servidor com HTTPS.
"""

import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs
from uuid import UUID
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from . import contas, documentos, manutencao, nucleo, orcamento, painel
from .claude import FalhaClaude

log = logging.getLogger("tanya.cerebro")

MAX_CORPO = 64 * 1024
MAX_DOCUMENTO = documentos.MAX_BYTES * 4 // 3 + 4096  # o arquivo vai em base64
MAX_FALA = 4000
WEB = Path(__file__).resolve().parent / "web"
ARQUIVOS = {"/": ("index.html", "text/html"), "/painel.js": ("painel.js", "text/javascript"),
            "/painel.css": ("painel.css", "text/css")}
# nada de fora, nada de script embutido e ninguém pode pôr o painel dentro de um quadro
PROTECAO = [("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"), ("X-Frame-Options", "DENY"),
            ("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
                                        "form-action 'none'")]
TENTATIVAS, JANELA = 5, 300  # logins errados permitidos a cada 5 minutos
PEDIDOS_POR_MINUTO = 120  # por conta

_STATUS = {200: "200 OK", 400: "400 Bad Request", 401: "401 Unauthorized", 404: "404 Not Found",
           413: "413 Payload Too Large", 429: "429 Too Many Requests", 500: "500 Internal Server Error",
           502: "502 Bad Gateway"}


class Erro(Exception):
    def __init__(self, codigo: int, mensagem: str):
        super().__init__(mensagem)
        self.codigo = codigo


class Aplicacao:
    def __init__(self, servicos: nucleo.Servicos, url: str | None = None, fundo=None,
                 organizador=None):
        self.servicos, self.url, self.organizador = servicos, url, organizador
        self.fundo = fundo or ThreadPoolExecutor(max_workers=2)
        self._erros: dict[str, list[float]] = {}
        self._pedidos: dict[str, list[float]] = {}
        self._trava = threading.Lock()

    def __call__(self, env, start_response):
        estatico = ARQUIVOS.get(env.get("PATH_INFO")) if env.get("REQUEST_METHOD") == "GET" else None
        if estatico:
            dados = (WEB / estatico[0]).read_bytes()
            start_response(_STATUS[200], [("Content-Type", f"{estatico[1]}; charset=utf-8"),
                                          ("Content-Length", str(len(dados))), *PROTECAO])
            return [dados]
        try:
            codigo, corpo = 200, self._rota(env)
        except Erro as e:
            codigo, corpo = e.codigo, {"erro": str(e)}
        except (painel.Invalido, documentos.DocumentoRecusado) as e:
            codigo, corpo = 400, {"erro": str(e)}
        except ValueError as e:  # recusa do ensino guiado (ex.: segredo no texto)
            log.info("pedido recusado")
            codigo, corpo = 400, {"erro": str(e)}
        except orcamento.LimiteAtingido as e:
            codigo, corpo = 429, {"erro": str(e)}
        except FalhaClaude as e:
            codigo, corpo = 502, {"erro": str(e)}
        except Exception:
            log.exception("erro na API")
            codigo, corpo = 500, {"erro": "Erro interno."}
        dados = json.dumps(corpo, ensure_ascii=False, default=str).encode()
        start_response(_STATUS[codigo], [("Content-Type", "application/json; charset=utf-8"),
                                         ("Content-Length", str(len(dados))), *PROTECAO])
        return [dados]

    def _corpo(self, env, maximo: int = MAX_CORPO) -> dict:
        if not env.get("CONTENT_TYPE", "").startswith("application/json"):
            raise Erro(400, "Envie JSON.")
        try:
            tamanho = int(env.get("CONTENT_LENGTH") or 0)
        except ValueError:
            raise Erro(400, "Tamanho inválido.")
        if tamanho > maximo:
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
        with self._trava:
            agora = time.monotonic()
            recentes = [t for t in self._pedidos.get(str(uid), []) if agora - t < 60]
            if len(recentes) >= PEDIDOS_POR_MINUTO:
                raise Erro(429, "Muitos pedidos. Espere um minuto.")
            self._pedidos[str(uid)] = recentes + [agora]
        return uid

    def _auditar(self, env, uid, acao: str) -> None:
        contas.auditar(uid, acao, env.get("REMOTE_ADDR"), self.url)

    def _tentativa(self, chave: str) -> None:
        with self._trava:
            agora = time.monotonic()
            if len(self._erros) > 1000:  # nomes inventados não podem crescer sem fim
                self._erros = {k: v for k, v in self._erros.items() if agora - v[-1] < JANELA}
            recentes = [t for t in self._erros.get(chave, []) if agora - t < JANELA]
            if len(recentes) >= TENTATIVAS:
                raise Erro(429, "Muitas tentativas. Espere alguns minutos.")
            self._erros[chave] = recentes + [agora]  # conta já, para tentativas simultâneas

    def _acertou(self, chave: str) -> None:
        with self._trava:
            self._erros.pop(chave, None)

    def _entrar(self, env) -> dict:
        corpo = self._corpo(env)
        nome, senha = self._texto(corpo, "nome", 100), self._texto(corpo, "senha", 200)
        chave = f"{env.get('REMOTE_ADDR', '')}|{nome.lower()}"
        self._tentativa(chave)
        # a senha vai como foi digitada, com eventuais espaços
        token = contas.entrar(nome, corpo["senha"], url=self.url)
        if not token:
            self._auditar(env, None, "entrada_recusada")
            raise Erro(401, "Nome ou senha incorretos.")
        self._acertou(chave)
        self._auditar(env, contas.usuario_do_token(token, self.url), "entrou")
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
        if caminho == "/sair" or caminho.startswith("/api/"):
            return self._painel(env, metodo, caminho)
        raise Erro(404, "Não existe.")

    def _painel(self, env, metodo: str, caminho: str):
        uid, url = self._usuario(env), self.url
        q = {k: v[0] for k, v in parse_qs(env.get("QUERY_STRING", "")).items()}
        if metodo == "GET":
            if caminho == "/api/resumo":
                return painel.resumo(uid, url)
            if caminho == "/api/memorias":
                return painel.buscar_memorias(uid, url, q.get("texto"), q.get("categoria"),
                                              q.get("estado", "ativa"))
            if caminho == "/api/lista":
                return painel.listar(uid, url, q.get("tipo", ""))
            if caminho == "/api/config":
                return painel.configuracao(uid, url)
            if caminho == "/api/exportar":
                self._auditar(env, uid, "exportou_dados")
                return painel.exportar(uid, url)
            raise Erro(404, "Não existe.")
        if metodo != "POST":
            raise Erro(404, "Não existe.")
        corpo = self._corpo(env, MAX_DOCUMENTO if caminho == "/api/documento" else MAX_CORPO)
        if caminho == "/sair":
            contas.sair(env["HTTP_AUTHORIZATION"].partition(" ")[2], url)
            self._auditar(env, uid, "saiu")
            return {"ok": True}
        acao = {"/api/memoria": "editou_memoria", "/api/apagar": "apagou_item",
                "/api/config": "mudou_configuracao", "/api/documento": "enviou_documento"}.get(caminho)
        if acao:
            self._auditar(env, uid, acao)  # o pedido, mesmo que seja recusado; sem conteúdo
        if caminho == "/api/memoria":
            return painel.editar_memoria(uid, url, corpo)
        if caminho == "/api/apagar":
            return painel.apagar(uid, url, corpo)
        if caminho in ("/api/correcao", "/api/recomendacao", "/api/ensino"):
            return painel.decidir(uid, url, caminho.rsplit("/", 1)[1], corpo)
        if caminho == "/api/config":
            return painel.configurar(uid, url, corpo)
        if caminho == "/api/ensinar":
            return painel.ensinar(uid, url, corpo, self.organizador)
        if caminho == "/api/documento":
            r = painel.enviar_documento(uid, url, corpo)
            self.fundo.submit(painel.indexar_depois, uid, url, self.servicos.gerador)
            return r
        if caminho == "/api/manutencao":
            return manutencao.executar(uid, url, forcar=True)
        if caminho in ("/api/apagar-dados", "/api/apagar-conta"):
            chave = f"senha|{uid}"
            self._tentativa(chave)
            senha = corpo.get("senha")
            if not isinstance(senha, str) or not contas.conferir_senha(uid, senha[:200], url):
                self._auditar(env, uid, "senha_recusada")
                raise Erro(400, "Senha incorreta.")
            self._acertou(chave)
            self._auditar(env, uid, "apagou_dados" if caminho == "/api/apagar-dados" else "apagou_conta")
            apagar = painel.apagar_dados if caminho == "/api/apagar-dados" else painel.apagar_conta
            return apagar(uid, url)
        raise Erro(404, "Não existe.")


class _Servidor(ThreadingMixIn, WSGIServer):
    daemon_threads = True
    # No Windows, reaproveitar o endereço deixa VÁRIOS servidores escutarem a mesma porta, e cada
    # pedido cai em qualquer um (inclusive num antigo). Assim, um segundo servidor falha ao ligar.
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        import socket

        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class _SemLog(WSGIRequestHandler):
    timeout = 60  # conexão parada não segura o servidor
    def log_message(self, *args):
        pass


def criar_servidor(app: Aplicacao, porta: int):
    return make_server("127.0.0.1", porta, app, server_class=_Servidor, handler_class=_SemLog)


def servicos_do_ambiente() -> nucleo.Servicos:
    from . import embeddings, extrator, reflexao, resumidor
    from .claude import novo_cliente

    gerador = embeddings.Voyage() if os.getenv("VOYAGE_API_KEY") else None
    # TANYA_PROVEDOR=gemini: a resposta vai pro Gemini e os processos de segundo plano
    # (aprender, resumir, refletir) ficam desligados, porque eles usam o Claude
    provedor = os.getenv("TANYA_PROVEDOR", "claude").lower()
    if provedor == "gemini":
        return nucleo.Servicos(modelo=nucleo.ModeloGemini(), gerador=gerador)
    # TANYA_PROVEDOR=cadeia: Gemini, depois modelos gratuitos do OpenRouter, e o Claude por último
    if provedor == "cadeia":
        return nucleo.Servicos(modelo=nucleo.cadeia_do_ambiente(), gerador=gerador)
    cliente = novo_cliente()
    return nucleo.Servicos(
        modelo=nucleo.ModeloClaude(cliente),
        gerador=gerador,
        extrator=extrator.ExtratorClaude(cliente),
        resumidor=resumidor.ResumidorClaude(cliente),
        reflexor=reflexao.ReflexorClaude(cliente))


def servir(porta: int = 8765) -> None:
    from . import ensino

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    s = servicos_do_ambiente()
    # o ensino guiado usa o Claude; no modo Gemini ele fica desligado (o painel avisa)
    cliente = getattr(s.modelo, "cliente", None)
    app = Aplicacao(s, organizador=ensino.OrganizadorClaude(cliente) if cliente else None)
    if not cliente:
        elos = [n for n, _ in getattr(s.modelo, "elos", [])] or ["gemini"]
        print(f"IAs em uso, nesta ordem: {', '.join(elos)}. "
              "Aprender, resumir, refletir e o ensino guiado ficam desligados (usam o Claude).")
    if contas.acesso_amplo():
        print("AVISO: o servidor está usando um login com poder total no banco. "
              "Crie o limitado com: python -m cerebro acesso-servidor")
    with criar_servidor(app, porta) as servidor:
        print(f"Painel CÉREBRO: abra http://127.0.0.1:{porta}/ no navegador")
        print(f"Cérebro em http://127.0.0.1:{porta} (busca por significado: "
              f"{'ligada' if s.gerador else 'desligada, sem VOYAGE_API_KEY'})")
        servidor.serve_forever()

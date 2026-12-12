"""Contas e login. Senhas com scrypt; do token só o hash fica no banco."""

import hashlib
import hmac
import secrets
from uuid import UUID

from .db import conectar

TAMANHO_MINIMO_SENHA = 10


def _hash_senha(senha: str, sal: bytes) -> bytes:
    return hashlib.scrypt(senha.encode(), salt=sal, n=2**14, r=8, p=1)


def criar_usuario(nome: str, senha: str, url: str | None = None) -> UUID:
    if len(senha) < TAMANHO_MINIMO_SENHA:
        raise ValueError(f"A senha precisa de pelo menos {TAMANHO_MINIMO_SENHA} caracteres.")
    sal = secrets.token_bytes(16)
    with conectar(url) as conn:
        return conn.execute(
            "insert into usuarios (nome, sal, senha_hash) values (%s, %s, %s) returning id",
            (nome.strip(), sal, _hash_senha(senha, sal)),
        ).fetchone()["id"]


def entrar(nome: str, senha: str, dias: int = 30, url: str | None = None) -> str | None:
    """Devolve um token de acesso, ou None se o nome ou a senha não conferem."""
    with conectar(url) as conn:
        u = conn.execute(
            "select id, sal, senha_hash from usuarios where lower(nome) = lower(%s)", (nome.strip(),)
        ).fetchone()
        # calcula o hash mesmo sem usuário, para o tempo não revelar quem existe
        calculado = _hash_senha(senha, u["sal"] if u else b"\0" * 16)
        if not u or not hmac.compare_digest(calculado, u["senha_hash"]):
            return None
        token = secrets.token_urlsafe(32)
        conn.execute(
            "insert into tokens (token_hash, usuario_id, expira_em) "
            "values (%s, %s, now() + make_interval(days => %s))",
            (hashlib.sha256(token.encode()).digest(), u["id"], dias),
        )
        return token


def conferir_senha(usuario_id, senha: str, url: str | None = None) -> bool:
    with conectar(url) as conn:
        u = conn.execute("select sal, senha_hash from usuarios where id = %s", (usuario_id,)).fetchone()
    return bool(u) and hmac.compare_digest(_hash_senha(senha, u["sal"]), u["senha_hash"])


def criar_acesso_servidor(senha: str, url: str | None = None) -> None:
    """Login do banco para o servidor: não é dono das tabelas nem ignora o isolamento."""
    from psycopg import sql

    if len(senha) < TAMANHO_MINIMO_SENHA:
        raise ValueError(f"A senha precisa de pelo menos {TAMANHO_MINIMO_SENHA} caracteres.")
    with conectar(url) as conn:
        # vai já cifrada: a senha em claro não aparece nos registros do banco
        cifrada = conn.pgconn.encrypt_password(senha.encode(), b"tanya_servidor", b"scram-sha-256")
        existe = conn.execute("select 1 from pg_roles where rolname = 'tanya_servidor'").fetchone()
        conn.execute(sql.SQL("{} role tanya_servidor login password {}").format(
            sql.SQL("alter" if existe else "create"), sql.Literal(cifrada.decode())))
        conn.execute("grant tanya_app, tanya_api to tanya_servidor")


def acesso_amplo(url: str | None = None) -> bool:
    """True se o programa está ligado ao banco com um login que ignora o isolamento."""
    with conectar(url) as conn:
        return conn.execute(
            "select rolsuper or rolbypassrls or rolcreaterole as amplo from pg_roles "
            "where rolname = current_user").fetchone()["amplo"]


def auditar(usuario_id, acao: str, ip: str | None = None, url: str | None = None) -> None:
    with conectar(url) as conn:
        conn.execute("insert into auditoria (usuario_id, acao, ip) values (%s, %s, %s)",
                     (usuario_id, acao, ip))


def usuario_do_token(token: str, url: str | None = None) -> UUID | None:
    with conectar(url) as conn:
        r = conn.execute(
            "select usuario_id from tokens where token_hash = %s and expira_em > now()",
            (hashlib.sha256(token.encode()).digest(),),
        ).fetchone()
        return r["usuario_id"] if r else None


def sair(token: str, url: str | None = None) -> None:
    with conectar(url) as conn:
        conn.execute(
            "delete from tokens where token_hash = %s", (hashlib.sha256(token.encode()).digest(),)
        )


def apagar_conta(usuario_id, url: str | None = None) -> None:
    """Apaga a conta e, em cascata, todos os dados dela. Não tem volta."""
    with conectar(url) as conn:
        conn.execute("delete from usuarios where id = %s", (usuario_id,))

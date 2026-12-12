"""Conexão, migrações versionadas e isolamento por usuário."""

import os
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

MIGRACOES = Path(__file__).resolve().parent / "migrations"


def url_do_banco() -> str:
    url = os.getenv("TANYA_BANCO_URL", "").strip()
    if not url:
        raise RuntimeError("Defina TANYA_BANCO_URL (veja .env.example).")
    return url


def conectar(url: str | None = None) -> psycopg.Connection:
    return psycopg.connect(url or url_do_banco(), autocommit=True, row_factory=dict_row)


def migrar(url: str | None = None) -> list[str]:
    """Aplica as migrações que faltam, cada uma inteira ou nada. Devolve as aplicadas."""
    feitas = []
    with conectar(url) as conn:
        conn.execute("select pg_advisory_lock(727001)")  # duas instâncias não migram juntas
        conn.execute(
            "create table if not exists schema_migracoes ("
            "nome text primary key, aplicada_em timestamptz not null default now())"
        )
        aplicadas = {r["nome"] for r in conn.execute("select nome from schema_migracoes")}
        for arq in sorted(MIGRACOES.glob("*.sql")):
            if arq.name in aplicadas:
                continue
            with conn.transaction():
                conn.execute(arq.read_text(encoding="utf-8"))
                conn.execute("insert into schema_migracoes (nome) values (%s)", (arq.name,))
            feitas.append(arq.name)
    return feitas


@contextmanager
def como_usuario(usuario_id, url: str | None = None):
    """Uma transação em que só os dados deste usuário existem (regras RLS do banco).

    Use somente consultas com parâmetros (%s) dentro dela.
    """
    with conectar(url) as conn:
        with conn.transaction():
            conn.execute("set local role tanya_app")
            conn.execute("select set_config('app.usuario_id', %s, true)", (str(usuario_id),))
            yield conn

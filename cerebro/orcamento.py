"""Limite diário (últimas 24 h) de pedidos pagos, por usuário. Todo pedido passa por reservar()."""

from . import db

PADRAO = {"claude": 50, "voyage": 500}


class LimiteAtingido(Exception):
    pass


def limite(conn, servico: str) -> int:
    r = conn.execute("select limite_claude_dia, limite_voyage_dia from configuracoes").fetchone()
    return r[f"limite_{servico}_dia"] if r else PADRAO[servico]


def usado(conn, servico: str) -> int:
    return conn.execute(
        "select count(*) as n from uso_api where servico = %s and criado_em > now() - interval '24 hours'",
        (servico,)).fetchone()["n"]


def reservar(usuario_id, servico: str, finalidade: str, url: str | None = None) -> None:
    """Registra o pedido ANTES de fazê-lo; falhas também contam. Lança LimiteAtingido."""
    with db.como_usuario(usuario_id, url) as conn:
        # dois pedidos ao mesmo tempo não passam juntos pelo último lugar
        conn.execute("select pg_advisory_xact_lock(hashtext(%s))", (f"{usuario_id}:{servico}",))
        if usado(conn, servico) >= limite(conn, servico):
            raise LimiteAtingido(f"Limite diário de pedidos ({servico}) atingido.")
        conn.execute("insert into uso_api (servico, finalidade) values (%s, %s)", (servico, finalidade))

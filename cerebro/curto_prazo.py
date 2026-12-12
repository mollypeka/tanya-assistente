"""Memória de curto prazo: a conversa atual, dentro de um orçamento de tokens."""

from psycopg.types.json import Jsonb

from . import db, orcamento
from .busca import CONSULTA_OU

MANTER_RECENTES = 12        # mensagens que nunca entram no resumo
RESUMIR_A_PARTIR_DE = 30    # mensagens ainda sem resumo
MAX_CARACTERES_POR_RESUMO = 60_000


def estimar_tokens(texto: str) -> int:
    """Estimativa folgada (3 caracteres por token), sem chamar a API."""
    return len(texto) // 3 + 1


def abrir_conversa(conn, dispositivo: str | None = None):
    sessao = conn.execute(
        "insert into sessoes (dispositivo) values (%s) returning id", (dispositivo,)
    ).fetchone()["id"]
    return conn.execute(
        "insert into conversas (sessao_id) values (%s) returning id", (sessao,)
    ).fetchone()["id"]


def adicionar(conn, conversa_id, papel: str, conteudo: str):
    return conn.execute(
        "insert into mensagens (conversa_id, papel, conteudo) values (%s, %s, %s) returning id",
        (conversa_id, papel, conteudo),
    ).fetchone()["id"]


def resumo(conn, conversa_id) -> dict | None:
    r = conn.execute("select resumo from conversas where id = %s", (conversa_id,)).fetchone()
    return r["resumo"] if r else None


def recentes(conn, conversa_id, orcamento: int) -> list[dict]:
    """As últimas mensagens ainda não resumidas que cabem no orçamento, em ordem."""
    linhas = conn.execute(
        "select m.id, m.ordem, m.papel, m.conteudo, m.criada_em from mensagens m "
        "join conversas c on c.id = m.conversa_id "
        "where m.conversa_id = %s and m.ordem > c.resumo_ate order by m.ordem desc limit 200",
        (conversa_id,),
    ).fetchall()
    escolhidas, gasto = [], 0
    for m in linhas:
        gasto += estimar_tokens(m["conteudo"])
        if escolhidas and gasto > orcamento:  # a última mensagem sempre entra
            break
        escolhidas.append(m)
    return escolhidas[::-1]


def retomadas(conn, conversa_id, consulta: str, fora: list, limite: int = 4) -> list[dict]:
    """Trechos antigos DESTA conversa sobre o assunto atual (assunto retomado)."""
    return conn.execute(
        f"select m.id, m.ordem, m.papel, m.conteudo, m.criada_em from mensagens m, {CONSULTA_OU} "
        "where m.conversa_id = %s and not (m.id = any(%s::uuid[])) "
        "and to_tsvector('portuguese', m.conteudo) @@ q "
        "order by ts_rank(to_tsvector('portuguese', m.conteudo), q) desc, m.ordem desc limit %s",
        (consulta, conversa_id, fora, limite),
    ).fetchall()


def pendente_de_resumo(conn, conversa_id) -> dict | None:
    c = conn.execute(
        "select resumo, resumo_ate from conversas where id = %s", (conversa_id,)
    ).fetchone()
    if not c:
        return None
    novas = conn.execute(
        "select ordem, papel, conteudo from mensagens "
        "where conversa_id = %s and ordem > %s order by ordem",
        (conversa_id, c["resumo_ate"]),
    ).fetchall()
    if len(novas) < RESUMIR_A_PARTIR_DE:
        return None
    lote, tamanho = [], 0
    for m in novas[:-MANTER_RECENTES]:
        tamanho += len(m["conteudo"])
        if lote and tamanho > MAX_CARACTERES_POR_RESUMO:
            break
        lote.append(m)
    return {"anterior": c["resumo"], "mensagens": lote,
            "de": c["resumo_ate"], "ate": lote[-1]["ordem"]}


def salvar_resumo(conn, conversa_id, novo: dict, de: int, ate: int) -> bool:
    """Só grava se ninguém resumiu a mesma parte enquanto isso."""
    return conn.execute(
        "update conversas set resumo = %s, resumo_ate = %s where id = %s and resumo_ate = %s",
        (Jsonb(novo), ate, conversa_id, de),
    ).rowcount == 1


def resumir_se_preciso(usuario_id, conversa_id, resumidor, url: str | None = None) -> bool:
    """Pode rodar em segundo plano. A chamada à IA acontece fora de qualquer transação."""
    with db.como_usuario(usuario_id, url) as conn:
        p = pendente_de_resumo(conn, conversa_id)
    if not p:
        return False
    try:
        orcamento.reservar(usuario_id, "claude", "resumo", url)
    except orcamento.LimiteAtingido:
        return False
    novo = resumidor(p["anterior"], p["mensagens"])  # se falhar, nada muda no banco
    with db.como_usuario(usuario_id, url) as conn:
        return salvar_resumo(conn, conversa_id, novo, p["de"], p["ate"])

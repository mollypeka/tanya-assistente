"""Manutenção periódica sem IA: vence o que expirou e SUGERE o resto.

Nada é apagado, juntado ou reescrito sem o usuário aceitar. Cada execução fica registrada.
Para agendar, chame `python -m cerebro agendado` no Agendador de Tarefas ou no cron:
ele faz uma passada e termina.
"""

import re
import unicodedata

from psycopg.types.json import Jsonb

from . import db

DIAS_PARA_REVER = 180
MAX_MEMORIAS = 2000  # as mais recentes; a comparação é de todas com todas


def palavras(texto: str) -> frozenset:
    sem = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return frozenset(re.findall(r"\w+", sem))


def comparar(a: str, b: str) -> str | None:
    """"duplicata" (mesmas palavras), "conflito" (só uma palavra trocada) ou None."""
    pa, pb = palavras(a), palavras(b)
    if pa == pb:
        return "duplicata"
    if len(pa & pb) >= 3 and len(pa - pb) == 1 and len(pb - pa) == 1:
        return "conflito"  # "reunião é na terça" x "reunião é na quinta"
    return None


def recomendar(conn, tipo: str, detalhe: str, a=None, b=None) -> int:
    return conn.execute(
        "insert into recomendacoes (tipo, detalhe, memoria_a, memoria_b) values (%s, %s, %s, %s) "
        "on conflict do nothing", (tipo, detalhe, a, b)).rowcount


def revisar(conn) -> dict:
    r = {"vencidas": 0, "duplicata": 0, "conflito": 0, "antiga": 0}
    r["vencidas"] = conn.execute(
        "update memorias set estado = 'desatualizada' where estado = 'ativa' and expira_em <= now()"
    ).rowcount

    ativas = conn.execute(
        "select id, conteudo, categoria from memorias where estado = 'ativa' "
        "order by atualizada_em desc limit %s", (MAX_MEMORIAS,)).fetchall()
    conjuntos = [palavras(m["conteudo"]) for m in ativas]
    for i, a in enumerate(ativas):
        for j in range(i + 1, len(ativas)):
            if abs(len(conjuntos[i]) - len(conjuntos[j])) > 1:
                continue
            tipo = comparar(a["conteudo"], ativas[j]["conteudo"])
            if tipo:
                x, y = sorted([(a["id"], a["conteudo"]), (ativas[j]["id"], ativas[j]["conteudo"])])
                r[tipo] += recomendar(conn, tipo, f"{x[1]} | {y[1]}", x[0], y[0])

    for m in conn.execute(
            "select id, conteudo from memorias where estado = 'ativa' "
            "and categoria in ('projeto', 'objetivo', 'contexto') "
            "and atualizada_em < now() - make_interval(days => %s)", (DIAS_PARA_REVER,)).fetchall():
        r["antiga"] += recomendar(conn, "antiga", f"Ainda vale? {m['conteudo']}", m["id"])

    r["correcoes_pendentes"] = conn.execute(
        "select count(*) as n from correcoes where estado = 'pendente'").fetchone()["n"]
    r["conhecimentos_sem_conceito"] = conn.execute(
        "select count(*) as n from conhecimentos k where estado = 'ativa' and not exists "
        "(select 1 from conhecimento_conceitos c where c.conhecimento_id = k.id)").fetchone()["n"]
    r["projetos_30_dias"] = {
        p["projeto"]: p["n"] for p in conn.execute(
            "select p as projeto, count(*) as n from experiencias, unnest(projetos) p "
            "where ocorrida_em > now() - interval '30 days' group by p")}
    return r


def responder(conn, recomendacao_id, aceitar: bool) -> bool:
    """Aceitar: arquiva a duplicata ou desatualizada, ou guarda o que foi sugerido lembrar."""
    from . import memorias

    r = conn.execute("select * from recomendacoes where id = %s and estado = 'pendente' for update",
                     (recomendacao_id,)).fetchone()
    if not r:
        return False
    if aceitar:
        if r["tipo"] == "duplicata":
            memorias.atualizar(conn, r["memoria_b"], estado="arquivada")
        elif r["tipo"] in ("antiga", "desatualizada"):
            memorias.atualizar(conn, r["memoria_a"], estado="desatualizada")
        elif r["tipo"] == "lembrar":
            memorias.criar(conn, r["detalhe"], "contexto", "reflexao_aprovada", confianca=0.8)
        # conflito: só o usuário sabe qual vale; ele edita ou arquiva a errada
    conn.execute("update recomendacoes set estado = %s where id = %s",
                 ("aceita" if aceitar else "ignorada", recomendacao_id))
    return True


def devida(conn) -> bool:
    """Está ligada e já passou o intervalo desde a última execução que terminou bem?"""
    c = conn.execute("select manutencao_ativa, intervalo_horas from configuracoes").fetchone()
    ativa, horas = (c["manutencao_ativa"], c["intervalo_horas"]) if c else (True, 24)
    if not ativa:
        return False
    return not conn.execute(
        "select 1 from execucoes where tarefa = 'manutencao' and erro is null "
        "and iniciada_em > now() - make_interval(hours => %s)", (horas,)).fetchone()


def executar(usuario_id, url: str | None = None, *, forcar: bool = False) -> dict | None:
    """Uma passada, com registro. None se desligada ou fora de hora."""
    with db.como_usuario(usuario_id, url) as conn:
        conn.execute("select pg_advisory_xact_lock(hashtext(%s))", (f"{usuario_id}:manutencao",))
        if not forcar and not devida(conn):
            return None
        eid = conn.execute("insert into execucoes (tarefa) values ('manutencao') returning id").fetchone()["id"]
    try:
        with db.como_usuario(usuario_id, url) as conn:
            resultado = revisar(conn)
            conn.execute("update execucoes set terminada_em = now(), resultado = %s where id = %s",
                         (Jsonb(resultado), eid))
    except Exception as e:
        with db.como_usuario(usuario_id, url) as conn:
            conn.execute("update execucoes set terminada_em = now(), erro = %s where id = %s",
                         (f"{type(e).__name__}: {e}"[:500], eid))
        raise
    return resultado

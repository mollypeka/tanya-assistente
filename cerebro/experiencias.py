"""Memória episódica: acontecimentos, com data e ligação com o que veio antes."""


def registrar(conn, tipo: str, resumo: str, origem: str, *, contexto: str | None = None,
              resultado: str | None = None, pessoas: list[str] | None = None,
              projetos: list[str] | None = None, anterior_id=None, ocorrida_em=None):
    """Sem anterior_id, liga à última experiência de um dos mesmos projetos."""
    projetos = projetos or []
    if anterior_id is None and projetos:
        r = conn.execute(
            "select id from experiencias where projetos && %s::text[] "
            "and ocorrida_em <= coalesce(%s, now()) order by ocorrida_em desc limit 1",
            (projetos, ocorrida_em),
        ).fetchone()
        anterior_id = r["id"] if r else None
    return conn.execute(
        "insert into experiencias (tipo, resumo, origem, contexto, resultado, pessoas, projetos, "
        "anterior_id, ocorrida_em) values (%s, %s, %s, %s, %s, %s, %s, %s, coalesce(%s, now())) "
        "returning id",
        (tipo, resumo, origem, contexto, resultado, pessoas or [], projetos, anterior_id,
         ocorrida_em),
    ).fetchone()["id"]


def sequencia(conn, experiencia_id) -> list[dict]:
    """Tudo o que está ligado a esta experiência (antes e depois), em ordem de data."""
    return conn.execute(
        "with recursive liga(id) as ("
        "  select id from experiencias where id = %s"
        "  union"
        "  select case when e.id = l.id then e.anterior_id else e.id end"
        "  from liga l join experiencias e on e.id = l.id or e.anterior_id = l.id"
        "  where case when e.id = l.id then e.anterior_id else e.id end is not null"
        ") select e.* from experiencias e join liga using (id) order by e.ocorrida_em",
        (experiencia_id,),
    ).fetchall()


def do_projeto(conn, projeto: str) -> list[dict]:
    return conn.execute(
        "select * from experiencias where exists "
        "(select 1 from unnest(projetos) p where lower(p) = lower(%s)) order by ocorrida_em",
        (projeto,),
    ).fetchall()

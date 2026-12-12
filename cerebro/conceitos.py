"""Memória semântica: conceitos ligados entre si e aos conhecimentos (Java -> Spring Boot, ...)."""


def criar(conn, nome: str, descricao: str | None = None):
    """Devolve o id; se o nome já existe (sem diferenciar maiúsculas), reaproveita."""
    return conn.execute(
        "insert into conceitos (nome, descricao) values (%s, %s) "
        "on conflict (usuario_id, lower(nome)) do update "
        "set descricao = coalesce(excluded.descricao, conceitos.descricao) returning id",
        (" ".join(nome.split()), descricao)).fetchone()["id"]


def relacionar(conn, de: str, para: str, tipo: str = "relacionado") -> None:
    conn.execute(
        "insert into conceito_relacoes (de_id, para_id, tipo) values (%s, %s, %s) "
        "on conflict do nothing", (criar(conn, de), criar(conn, para), tipo))


def vincular(conn, conhecimento_id, nome: str) -> None:
    conn.execute(
        "insert into conhecimento_conceitos (conhecimento_id, conceito_id) values (%s, %s) "
        "on conflict do nothing", (conhecimento_id, criar(conn, nome)))


def citados(conn, texto: str) -> list:
    """Ids dos conceitos cujo nome aparece como palavra inteira na frase."""
    return [r["id"] for r in conn.execute(
        "select id from conceitos where ' ' || regexp_replace(lower(%s), '[?!.,;:\"()]', ' ', 'g') "
        "|| ' ' like '%%' || ' ' || lower(nome) || ' ' || '%%'", (texto,))]


def conhecimentos_relacionados(conn, ids: list, *, saltos: int = 1, limite: int = 8) -> list[dict]:
    """Conhecimentos dos conceitos e dos vizinhos (nas duas direções), os mais próximos primeiro."""
    if not ids:
        return []
    return conn.execute(
        "with recursive perto(id, distancia) as ("
        "  select unnest(%s::uuid[]), 0"
        "  union"
        "  select case when r.de_id = p.id then r.para_id else r.de_id end, p.distancia + 1"
        "  from perto p join conceito_relacoes r on p.id in (r.de_id, r.para_id)"
        "  where p.distancia < %s"
        ") select k.*, min(p.distancia) as distancia from perto p "
        "join conhecimento_conceitos kc on kc.conceito_id = p.id "
        "join conhecimentos k on k.id = kc.conhecimento_id where k.estado = 'ativa' "
        "group by k.id order by distancia, k.criada_em desc limit %s",
        (ids, saltos, limite)).fetchall()

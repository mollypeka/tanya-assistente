"""Memórias de um usuário. Todas as funções recebem a conexão de db.como_usuario()."""

EDITAVEIS = ("conteudo", "categoria", "confianca", "importancia", "estado", "expira_em")


def criar(conn, conteudo: str, categoria: str, origem: str, *, confianca: float = 0.5,
          importancia: int = 3, expira_em=None, mensagem_id=None) -> tuple[object, bool]:
    """Devolve (id, criada). Se já existe uma ativa igual, devolve a existente."""
    conteudo = " ".join(conteudo.split())
    # uma memória vencida não pode impedir que a mesma informação seja guardada de novo
    conn.execute(
        "update memorias set estado = 'desatualizada' "
        "where estado = 'ativa' and expira_em <= now()"
    )
    nova = conn.execute(
        "insert into memorias (conteudo, categoria, origem, confianca, importancia, expira_em, mensagem_id) "
        "values (%s, %s, %s, %s, %s, %s, %s) "
        "on conflict (usuario_id, chave) where estado = 'ativa' do nothing returning id",
        (conteudo, categoria, origem, confianca, importancia, expira_em, mensagem_id),
    ).fetchone()
    if nova:
        return nova["id"], True
    existente = conn.execute(
        "select id from memorias where estado = 'ativa' "
        "and chave = md5(lower(%s::text))", (conteudo,)
    ).fetchone()
    return existente["id"], False


def obter(conn, memoria_id) -> dict | None:
    return conn.execute("select * from memorias where id = %s", (memoria_id,)).fetchone()


def listar(conn, *, estado: str | None = "ativa", categoria: str | None = None,
           texto: str | None = None, limite: int = 50) -> list[dict]:
    """Ordena por importância e data. Memórias vencidas não contam como ativas."""
    filtros, valores = ["true"], []
    if estado:
        filtros.append("estado = %s")
        valores.append(estado)
        if estado == "ativa":
            filtros.append("(expira_em is null or expira_em > now())")
    if categoria:
        filtros.append("categoria = %s")
        valores.append(categoria)
    if texto:
        filtros.append("strpos(lower(conteudo), lower(%s)) > 0")
        valores.append(texto)
    valores.append(min(max(limite, 1), 500))
    return conn.execute(
        f"select * from memorias where {' and '.join(filtros)} "
        "order by importancia desc, atualizada_em desc limit %s",
        valores,
    ).fetchall()


def atualizar(conn, memoria_id, **campos) -> bool:
    estranhos = set(campos) - set(EDITAVEIS)
    if estranhos or not campos:
        raise ValueError(f"Campos não editáveis ou vazios: {sorted(estranhos)}")
    atribuicoes = ", ".join(f"{c} = %s" for c in campos)  # nomes vêm da lista EDITAVEIS
    cur = conn.execute(
        f"update memorias set {atribuicoes} where id = %s", (*campos.values(), memoria_id)
    )
    return cur.rowcount == 1


def apagar(conn, memoria_id) -> bool:
    """Apaga de vez, inclusive o conteúdo guardado no histórico."""
    return conn.execute("delete from memorias where id = %s", (memoria_id,)).rowcount == 1


def relacionar(conn, de_id, para_id, tipo: str = "relacionada") -> None:
    conn.execute(
        "insert into memoria_relacoes (de_id, para_id, tipo) values (%s, %s, %s) "
        "on conflict do nothing",
        (de_id, para_id, tipo),
    )


def historico(conn, registro_id) -> list[dict]:
    return conn.execute(
        "select acao, antes, depois, criado_em from historico where registro_id = %s order by id",
        (registro_id,),
    ).fetchall()

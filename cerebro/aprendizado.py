"""Aprendizado por correção e preferência, com regras fixas sobre o que o modelo propõe.

- Só aprende do que o usuário escreveu: o trecho citado precisa existir na fala.
- Informação dita com dúvida nunca substitui uma confiável: fica pendente.
- Nunca guarda senhas ou chaves, nem o que o usuário pediu para não guardar.
"""

import re

from . import curto_prazo, db, experiencias, longo_prazo, memorias, orcamento

NAO_GUARDAR = re.compile(r"\bn[aã]o (precisa )?(guard|anot|lembr|memoriz|salv)\w*", re.I)
DUVIDA = re.compile(r"\b(acho|talvez|n[aã]o tenho certeza|n[aã]o sei|parece|pode ser|ser[aá] que|"
                    r"se n[aã]o me engano)\b", re.I)
SEGREDO = re.compile(r"sk-[A-Za-z0-9_-]{8,}|AIza[0-9A-Za-z_-]{20,}|\bpa-[A-Za-z0-9_-]{20,}|"
                     r"\b(senha|password|token|chave da api)\b\s*(é|e|:|=)", re.I)
CONFIANCA_EXPLICITA, CONFIANCA_INCERTA = 0.9, 0.4


def ligado(conn) -> bool:
    r = conn.execute("select aprendizado_automatico from configuracoes").fetchone()
    return r is None or r["aprendizado_automatico"]


def ligar(conn, sim: bool) -> None:
    conn.execute(
        "insert into configuracoes (aprendizado_automatico) values (%s) "
        "on conflict (usuario_id) do update set aprendizado_automatico = excluded.aprendizado_automatico",
        (sim,))


def registros_relacionados(conn, fala: str) -> list[dict]:
    """O que já se sabe sobre o assunto: é o que uma correção pode atingir."""
    achados = longo_prazo.lembrar(conn, fala)
    base = {m["id"]: m for m in achados["memorias"]}
    for m in memorias.listar(conn, limite=20):
        base.setdefault(m["id"], m)
    saida = [{"id": str(i), "tipo": "memoria", "conteudo": m["conteudo"]} for i, m in base.items()]
    saida += [{"id": str(k["id"]), "tipo": "conhecimento", "conteudo": k["conteudo"]}
              for k in achados["conhecimentos"]]
    saida += [{"id": "pref:" + p["chave"], "tipo": "preferencia", "conteudo": p["valor"]}
              for p in conn.execute("select chave, valor from preferencias order by chave")]
    return saida


def _normal(texto: str) -> str:
    return " ".join(texto.split()).lower()


def _preferencia(conn, item, confianca) -> str:
    chave = re.sub(r"\W+", "_", _normal(item.get("chave") or "geral")).strip("_")[:40] or "geral"
    gravou = conn.execute(
        "insert into preferencias (chave, valor, origem, confianca) values (%s, %s, 'conversa', %s) "
        "on conflict (usuario_id, chave) do update set valor = excluded.valor, "
        "origem = excluded.origem, confianca = excluded.confianca "
        # uma dedução não apaga o que o usuário disse com todas as letras
        "where excluded.confianca >= preferencias.confianca",
        (chave, item["conteudo"], confianca)).rowcount
    return "preferencia_guardada" if gravou else "preferencia_ignorada"


def _aplicar_correcao(conn, correcao_id, proposta, memoria_antiga, conhecimento_antigo, mensagem_id=None):
    if memoria_antiga:
        antiga = memorias.obter(conn, memoria_antiga)
        categoria, importancia = antiga["categoria"], antiga["importancia"]
        memorias.atualizar(conn, memoria_antiga, estado="desatualizada")
    else:
        categoria, importancia = "correcao", 4
    if conhecimento_antigo:
        conn.execute("update conhecimentos set estado = 'desatualizada' where id = %s",
                     (conhecimento_antigo,))
    nova, _ = memorias.criar(conn, proposta, categoria, "correcao", confianca=CONFIANCA_EXPLICITA,
                             importancia=importancia, mensagem_id=mensagem_id)
    if memoria_antiga:
        memorias.relacionar(conn, nova, memoria_antiga, "substitui")
    conn.execute("update correcoes set estado = 'aplicada', memoria_nova_id = %s where id = %s",
                 (nova, correcao_id))
    experiencia = experiencias.registrar(conn, "correcao", f"Correção: {proposta}", "conversa")
    conn.execute("update experiencias set memoria_id = %s where id = %s", (nova, experiencia))
    return nova


def _correcao(conn, item, explicito, alvo, mensagem_id) -> str:
    memoria_antiga = alvo["id"] if alvo and alvo["tipo"] == "memoria" else None
    conhecimento_antigo = alvo["id"] if alvo and alvo["tipo"] == "conhecimento" else None
    if alvo and _normal(alvo["conteudo"]) == _normal(item["conteudo"]):
        return "ja_sabia"
    ja = conn.execute(
        "select 1 from correcoes where estado = 'pendente' and proposta = %s", (item["conteudo"],)
    ).fetchone()
    if ja and not explicito:
        return "ja_pendente"
    cid = conn.execute(
        "insert into correcoes (memoria_antiga_id, conhecimento_antigo_id, proposta, trecho) "
        "values (%s, %s, %s, %s) returning id",
        (memoria_antiga, conhecimento_antigo, item["conteudo"], item["trecho"])).fetchone()["id"]
    if not explicito:
        return "correcao_pendente"
    _aplicar_correcao(conn, cid, item["conteudo"], memoria_antiga, conhecimento_antigo, mensagem_id)
    return "correcao_aplicada"


def resolver(conn, correcao_id, aceitar: bool) -> bool:
    """O usuário decide uma correção pendente."""
    c = conn.execute("select * from correcoes where id = %s and estado = 'pendente' for update",
                     (correcao_id,)).fetchone()
    if not c:
        return False
    if aceitar:
        _aplicar_correcao(conn, correcao_id, c["proposta"], c["memoria_antiga_id"],
                          c["conhecimento_antigo_id"])
    else:
        conn.execute("update correcoes set estado = 'rejeitada' where id = %s", (correcao_id,))
    return True


def aplicar(conn, fala: str, itens: list[dict], registros: list[dict], mensagem_id=None) -> list[str]:
    """Aplica as regras a cada item proposto e diz o que aconteceu com cada um."""
    if not ligado(conn):
        return ["aprendizado_desligado"]
    if NAO_GUARDAR.search(fala):
        return ["usuario_pediu_para_nao_guardar"]
    conhecidos = {r["id"]: r for r in registros}
    resultados = []
    for item in itens:
        trecho, conteudo = item.get("trecho", ""), item.get("conteudo", "").strip()
        if not conteudo or not trecho.strip() or _normal(trecho) not in _normal(fala):
            resultados.append("sem_base_na_fala")
            continue
        if SEGREDO.search(conteudo) or SEGREDO.search(trecho):
            resultados.append("segredo_recusado")
            continue
        explicito = bool(item.get("explicito")) and not DUVIDA.search(fala)
        confianca = CONFIANCA_EXPLICITA if explicito else CONFIANCA_INCERTA
        alvo = conhecidos.get(item.get("alvo_id") or "")  # ids inventados são ignorados
        if item["tipo"] == "preferencia":
            resultados.append(_preferencia(conn, item, confianca))
        elif item["tipo"] == "correcao" or (alvo and alvo["tipo"] != "preferencia"):
            # fato que contradiz um registro segue as mesmas regras de uma correção
            resultados.append(_correcao(conn, item, explicito, alvo, mensagem_id))
        elif explicito:
            _, criada = memorias.criar(conn, conteudo, "fato_usuario", "conversa",
                                       confianca=confianca, mensagem_id=mensagem_id)
            resultados.append("fato_guardado" if criada else "ja_sabia")
        else:
            resultados.append("incerto_ignorado")
    return resultados


def aprender_da_fala(usuario_id, conversa_id, fala: str, extrator, url: str | None = None,
                     mensagem_id=None) -> list[str]:
    """Pode rodar em segundo plano. A chamada à IA acontece fora de qualquer transação.

    Chame antes de gravar a fala com curto_prazo.adicionar(), ou passe mensagem_id.
    """
    with db.como_usuario(usuario_id, url) as conn:
        if not ligado(conn):
            return ["aprendizado_desligado"]
        if NAO_GUARDAR.search(fala):
            return ["usuario_pediu_para_nao_guardar"]
        if SEGREDO.search(fala):
            return ["segredo_recusado"]  # nem é enviado para análise
        registros = registros_relacionados(conn, fala)
        anteriores = [{"papel": m["papel"], "conteudo": m["conteudo"]}
                      for m in curto_prazo.recentes(conn, conversa_id, 800)
                      if m["id"] != mensagem_id]
    try:
        orcamento.reservar(usuario_id, "claude", "aprendizado", url)
    except orcamento.LimiteAtingido:
        return ["limite_de_uso_atingido"]
    itens = extrator(fala, anteriores, registros)  # se falhar, nada muda no banco
    with db.como_usuario(usuario_id, url) as conn:
        return aplicar(conn, fala, itens, registros, mensagem_id)


def correcoes_sobre(conn, consulta: str, memoria_ids: list, limite: int = 5) -> list[dict]:
    """Correções que o modelo precisa ver para não repetir o erro (ou para perguntar)."""
    return conn.execute(
        "select c.id, c.estado, c.proposta, c.criada_em, "
        "coalesce(m.conteudo, k.conteudo) as anterior from correcoes c "
        "left join memorias m on m.id = c.memoria_antiga_id "
        "left join conhecimentos k on k.id = c.conhecimento_antigo_id, "
        f"{longo_prazo.CONSULTA_OU} "
        "where c.estado <> 'rejeitada' and (c.memoria_nova_id = any(%s::uuid[]) or "
        "c.memoria_antiga_id = any(%s::uuid[]) or to_tsvector('portuguese', c.proposta || ' ' || "
        "coalesce(m.conteudo, k.conteudo, '')) @@ q) order by c.criada_em desc limit %s",
        (consulta, memoria_ids, memoria_ids, limite)).fetchall()

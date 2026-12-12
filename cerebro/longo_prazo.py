"""Recuperação de longo prazo: "você lembra do projeto que começamos semana passada?"

Devolve só registros que existem no banco. Se não houver, encontrou = False.
"""

import datetime as dt
import re

from . import conceitos, embeddings
from .busca import CONSULTA_OU

_TEMPO = re.compile(
    r"\b(anteontem|ontem|hoje|semana passada|(?:essa|esta|nesta|nessa) semana|"
    r"m[eê]s passado|(?:esse|este|neste|nesse) m[eê]s)\b", re.I)
_ENCHIMENTO = re.compile(
    r"\b(voc[eê]|lembra|lembrar|lembro|sabe|conversa|conversamos|falamos|falei|disse|"
    r"aquilo|aquela|aquele|sobre|qual|foi|minha|meu|que|assunto|fizemos|fiz|fez|aconteceu|rolou)\b",
    re.I)
# palavra na pergunta -> categorias de memória e tipos de experiência que interessam
_PISTAS = [
    (r"projeto", ["projeto"], ["projeto_iniciado"]),
    (r"prefer", ["preferencia"], ["preferencia"]),
    (r"decid|decis", [], ["decisao"]),
    (r"corrig|corre[cç]", ["correcao"], ["correcao"]),
    (r"aprend|ensin", ["ensinamento", "conhecimento"], ["ensinamento"]),
    (r"objetivo|plano", ["objetivo"], []),
    (r"tarefa|conclu", [], ["tarefa_concluida"]),
]


def periodo(texto: str, agora: dt.datetime | None = None):
    """(início, fim) da expressão de tempo na frase, ou None. Semana começa na segunda."""
    m = _TEMPO.search(texto)
    if not m:
        return None
    agora = agora or dt.datetime.now().astimezone()
    hoje = agora.replace(hour=0, minute=0, second=0, microsecond=0)
    dia = dt.timedelta(days=1)
    segunda = hoje - hoje.weekday() * dia
    primeiro = hoje.replace(day=1)
    t = m.group(1).lower()
    if t == "anteontem":
        return hoje - 2 * dia, hoje - dia
    if t == "ontem":
        return hoje - dia, hoje
    if t == "hoje":
        return hoje, hoje + dia
    if t == "semana passada":
        return segunda - 7 * dia, segunda
    if t.endswith("semana"):
        return segunda, segunda + 7 * dia
    if t.endswith("passado"):
        return (primeiro - dia).replace(day=1), primeiro
    return primeiro, (primeiro + 32 * dia).replace(day=1)


def _procurar(conn, tabela, texto_sql, data_sql, filtro, termos, extra_sql, extra, intervalo, limite):
    """Linhas que batem por palavra ou categoria; só com período, as do período."""
    valores = [termos]
    condicoes = [filtro]
    if intervalo:
        condicoes.append(f"{data_sql} >= %s and {data_sql} < %s")
        valores += intervalo
    sql = (
        f"select t.*, ts_rank(to_tsvector('portuguese', {texto_sql}), q) as rank, "
        f"({extra_sql}) as pista, to_tsvector('portuguese', {texto_sql}) @@ q as palavra, "
        # pergunta só com tempo ("o que fizemos ontem?"): vale tudo do período
        f"{'numnode(q) = 0' if intervalo else 'false'} as geral "
        f"from {tabela} t, {CONSULTA_OU} where {' and '.join(condicoes)}"
    )
    sql = (f"select * from ({sql}) r where r.palavra or r.pista or r.geral "
           "order by r.rank + case when r.pista then 0.5 else 0 end desc, "
           f"r.{data_sql.split('.')[-1]} desc limit %s")
    # a ordem dos %s no SQL: pista (no select), consulta (no from), período (no where), limite
    return conn.execute(sql, [*extra, *valores, limite]).fetchall()


def _juntar(por_palavra: list, outros: list, data: str, intervalo) -> list:
    """Acrescenta o que veio por significado ou conceito, sem repetir e respeitando o período."""
    vistos = {r["id"] for r in por_palavra}
    for r in outros:
        if r["id"] not in vistos and (not intervalo or intervalo[0] <= r[data] < intervalo[1]):
            vistos.add(r["id"])
            por_palavra.append(r)
    return por_palavra


def lembrar(conn, consulta: str, *, conversa_atual=None, agora=None, limite: int = 8,
            vetor=None, modelo: str | None = None) -> dict:
    """Com vetor (da pergunta) e modelo, busca também por significado."""
    intervalo = periodo(consulta, agora)
    termos = _ENCHIMENTO.sub(" ", _TEMPO.sub(" ", consulta)).strip(" ?!.,")
    categorias, tipos = [], []
    for padrao, c, t in _PISTAS:
        if re.search(padrao, consulta, re.I):
            categorias += c
            tipos += t

    memorias = _procurar(
        conn, "memorias", "t.conteudo", "t.criada_em",
        "t.estado = 'ativa' and (t.expira_em is null or t.expira_em > now())",
        termos, "t.categoria = any(%s::text[])", [categorias], intervalo, limite)
    experiencias = _procurar(
        conn, "experiencias",
        "t.resumo || ' ' || coalesce(t.contexto, '') || ' ' || coalesce(t.resultado, '')",
        "t.ocorrida_em", "true",
        termos, "t.tipo = any(%s::text[])", [tipos], intervalo, limite)
    conhecimentos = _procurar(
        conn, "conhecimentos", "t.titulo || ' ' || t.conteudo", "t.criada_em",
        "t.estado = 'ativa'", termos, "false", [], intervalo, limite)

    valores = [termos]
    filtro = "true"
    if conversa_atual:
        filtro = "m.conversa_id <> %s"
        valores.append(conversa_atual)
    if intervalo:
        filtro += " and m.criada_em >= %s and m.criada_em < %s"
        valores += intervalo
    mensagens = conn.execute(
        f"select m.papel, m.conteudo, m.criada_em from mensagens m, {CONSULTA_OU} "
        f"where {filtro} and (to_tsvector('portuguese', m.conteudo) @@ q "
        f"{'or numnode(q) = 0' if intervalo else ''}) "
        "order by ts_rank(to_tsvector('portuguese', m.conteudo), q) desc, m.criada_em desc limit %s",
        [*valores, limite],
    ).fetchall()

    trechos = conn.execute(
        "select t.id, t.conteudo, d.nome as documento from trechos t "
        f"join documentos d on d.id = t.documento_id, {CONSULTA_OU} "
        "where to_tsvector('portuguese', t.conteudo) @@ q "
        "order by ts_rank(to_tsvector('portuguese', t.conteudo), q) desc, t.ordem limit 4",
        (termos,)).fetchall()
    conhecimentos = _juntar(
        conhecimentos, conceitos.conhecimentos_relacionados(conn, conceitos.citados(conn, consulta)),
        "criada_em", intervalo)
    if vetor is not None:
        parecidos = embeddings.buscar(conn, vetor, modelo, limite=limite)
        memorias = _juntar(memorias, parecidos["memorias"], "criada_em", intervalo)
        experiencias = _juntar(experiencias, parecidos["experiencias"], "ocorrida_em", intervalo)
        conhecimentos = _juntar(conhecimentos, parecidos["conhecimentos"], "criada_em", intervalo)
        vistos = {t["id"] for t in trechos}
        for t in parecidos["trechos"]:
            if t["id"] not in vistos:
                t["documento"] = conn.execute(
                    "select nome from documentos where id = %s", (t["documento_id"],)).fetchone()["nome"]
                trechos.append(t)

    return {
        "periodo": intervalo, "memorias": memorias, "experiencias": experiencias,
        "conhecimentos": conhecimentos, "mensagens": mensagens, "trechos": trechos,
        "encontrou": bool(memorias or experiencias or conhecimentos or mensagens or trechos),
    }

"""Rotas do painel CÉREBRO. Tudo vem do banco, sempre com o isolamento do usuário (RLS)."""

import base64
import binascii
from uuid import UUID

import psycopg

from . import (aprendizado, contas, db, documentos, embeddings, ensino, manutencao, memorias,
               nucleo, orcamento)

CATEGORIAS = ("fato_usuario", "preferencia", "assunto", "projeto", "ensinamento", "correcao",
              "objetivo", "conhecimento", "contexto")
ESTADOS = ("ativa", "desatualizada", "arquivada")

LISTAS = {
    "conhecimentos": "select id, titulo, conteudo, categoria, fonte, estado, criada_em "
                     "from conhecimentos order by criada_em desc",
    "experiencias": "select id, tipo, resumo, contexto, resultado, projetos, ocorrida_em "
                    "from experiencias order by ocorrida_em desc",
    "correcoes": "select c.id, c.estado, c.proposta, c.justificativa, c.trecho, c.criada_em, "
                 "coalesce(m.conteudo, k.conteudo) as antes from correcoes c "
                 "left join memorias m on m.id = c.memoria_antiga_id "
                 "left join conhecimentos k on k.id = c.conhecimento_antigo_id "
                 "order by (c.estado = 'pendente') desc, c.criada_em desc",
    "preferencias": "select id, chave, valor, confianca, atualizada_em from preferencias order by chave",
    "reflexoes": "select id, conteudo, origem, criada_em from reflexoes order by criada_em desc",
    "recomendacoes": "select id, tipo, detalhe, criada_em from recomendacoes "
                     "where estado = 'pendente' order by criada_em desc",
    "documentos": "select id, nome, tipo, estado, criado_em from documentos order by criado_em desc",
    "ensinos": "select id, texto, proposta, criado_em from ensinos where estado = 'pendente' "
               "order by criado_em desc",
    "auditoria": "select acao, ip, criado_em from auditoria order by criado_em desc",
    "execucoes": "select id, tarefa, iniciada_em, terminada_em, resultado, erro from execucoes "
                 "order by iniciada_em desc",
}
APAGAVEIS = ("memorias", "conhecimentos", "experiencias", "preferencias", "reflexoes", "documentos")

# (nome, tipo, mínimo, máximo)
CONFIG = {
    "aprendizado_automatico": (bool,), "guardar_memorias": (bool,), "manutencao_ativa": (bool,),
    "reflexao_ativa": (bool,), "intervalo_horas": (int, 1, 720),
    "limite_conversa_dia": (int, 0, 10000), "limite_claude_dia": (int, 0, 10000),
    "limite_voyage_dia": (int, 0, 10000), "modelo_conversa": (str,),
}

# apagados nesta ordem; o resto cai em cascata. O registro de uso fica (é o limite de gasto).
CONTEUDO = ("documentos", "conhecimentos", "memorias", "experiencias", "conceitos", "preferencias",
            "correcoes", "reflexoes", "ensinos", "recomendacoes", "execucoes", "conversas", "sessoes")
EXPORTAR = ("configuracoes", "sessoes", "conversas", "mensagens", "memorias", "memoria_relacoes",
            "experiencias", "documentos", "trechos", "conhecimentos", "conceitos",
            "conceito_relacoes", "conhecimento_conceitos", "correcoes", "preferencias", "reflexoes",
            "ensinos", "historico", "uso_api", "execucoes", "recomendacoes", "auditoria")


class Invalido(ValueError):
    pass


def _id(corpo: dict) -> str:
    try:
        return str(UUID(str(corpo.get("id"))))
    except ValueError:
        raise Invalido("Identificador inválido.")


def _sim_nao(corpo: dict, campo: str) -> bool:
    if not isinstance(corpo.get(campo), bool):
        raise Invalido(f"Campo inválido: {campo}.")
    return corpo[campo]


def resumo(uid, url) -> dict:
    with db.como_usuario(uid, url) as conn:
        def contar(tabela, onde="true"):  # nomes fixos, vindos daqui mesmo
            return conn.execute(f"select count(*) as n from {tabela} where {onde}").fetchone()["n"]

        return {
            "contagens": {
                "memorias": contar("memorias", "estado = 'ativa'"),
                "conhecimentos": contar("conhecimentos", "estado = 'ativa'"),
                "experiencias": contar("experiencias"), "documentos": contar("documentos"),
                "preferencias": contar("preferencias"), "reflexoes": contar("reflexoes"),
                "conversas": contar("conversas"), "mensagens": contar("mensagens"),
                "correcoes_pendentes": contar("correcoes", "estado = 'pendente'"),
                "sugestoes_pendentes": contar("recomendacoes", "estado = 'pendente'"),
            },
            "uso_24h": {s: {"usado": orcamento.usado(conn, s), "limite": orcamento.limite(conn, s)}
                        for s in ("conversa", "claude", "voyage")},
        }


def listar(uid, url, tipo: str) -> list:
    if tipo not in LISTAS:
        raise Invalido("Lista desconhecida.")
    with db.como_usuario(uid, url) as conn:
        return conn.execute(LISTAS[tipo] + " limit 200").fetchall()


def buscar_memorias(uid, url, texto=None, categoria=None, estado="ativa") -> list:
    if (categoria and categoria not in CATEGORIAS) or (estado and estado not in ESTADOS):
        raise Invalido("Filtro inválido.")
    with db.como_usuario(uid, url) as conn:
        return [{k: m[k] for k in ("id", "conteudo", "categoria", "origem", "confianca",
                                   "importancia", "estado", "atualizada_em")}
                for m in memorias.listar(conn, texto=texto or None, categoria=categoria or None,
                                         estado=estado or None, limite=200)]


def editar_memoria(uid, url, corpo: dict) -> dict:
    mid, campos = _id(corpo), {}
    if "conteudo" in corpo:
        v = corpo["conteudo"]
        if not isinstance(v, str) or not v.strip() or len(v) > 4000 or "\x00" in v:
            raise Invalido("Conteúdo inválido.")
        campos["conteudo"] = " ".join(v.split())
    for campo, validos in (("categoria", CATEGORIAS), ("estado", ESTADOS),
                           ("importancia", (1, 2, 3, 4, 5))):
        if campo in corpo:
            if corpo[campo] not in validos:
                raise Invalido(f"Campo inválido: {campo}.")
            campos[campo] = corpo[campo]
    if not campos:
        raise Invalido("Nada para mudar.")
    try:
        with db.como_usuario(uid, url) as conn:
            if not memorias.atualizar(conn, mid, **campos):
                raise Invalido("Memória não encontrada.")
    except psycopg.errors.UniqueViolation:
        raise Invalido("Já existe uma memória ativa igual.")
    return {"ok": True}


def apagar(uid, url, corpo: dict) -> dict:
    tipo, rid = corpo.get("tipo"), _id(corpo)
    if tipo not in APAGAVEIS:
        raise Invalido("Tipo desconhecido.")
    with db.como_usuario(uid, url) as conn:
        if not conn.execute(f"delete from {tipo} where id = %s", (rid,)).rowcount:
            raise Invalido("Não encontrado.")
    return {"ok": True}


def decidir(uid, url, o_que: str, corpo: dict) -> dict:
    rid, sim = _id(corpo), _sim_nao(corpo, "aceitar")
    with db.como_usuario(uid, url) as conn:
        if o_que == "correcao":
            feito = aprendizado.resolver(conn, rid, sim)
        elif o_que == "recomendacao":
            feito = manutencao.responder(conn, rid, sim)
        elif sim:
            feito = ensino.aprovar(conn, rid) is not None
        else:
            feito = ensino.rejeitar(conn, rid)
    if not feito:
        raise Invalido("Já foi resolvido.")
    return {"ok": True}


def ensinar(uid, url, corpo: dict, organizador) -> dict:
    texto = corpo.get("texto")
    if not isinstance(texto, str) or not texto.strip() or len(texto) > 20000 or "\x00" in texto:
        raise Invalido("Texto inválido.")
    if not organizador:
        raise Invalido("O ensino guiado não está ligado neste servidor.")
    return ensino.propor(uid, texto, organizador, url)


def enviar_documento(uid, url, corpo: dict) -> dict:
    nome, conteudo = corpo.get("nome"), corpo.get("base64")
    if not isinstance(nome, str) or not nome.strip() or len(nome) > 200 or "\x00" in nome \
            or not isinstance(conteudo, str):
        raise Invalido("Arquivo inválido.")
    try:
        dados = base64.b64decode(conteudo, validate=True)
    except (binascii.Error, ValueError):
        raise Invalido("Arquivo inválido.")
    if len(dados) > documentos.MAX_BYTES:
        raise Invalido("Arquivo maior que 20 MB.")
    with db.como_usuario(uid, url) as conn:
        _, novo = documentos.adicionar(conn, nome.strip(), dados)
    return {"novo": novo}


def configuracao(uid, url) -> dict:
    with db.como_usuario(uid, url) as conn:
        conn.execute("insert into configuracoes default values on conflict do nothing")
        r = conn.execute("select * from configuracoes").fetchone()
    return {"valores": {k: r[k] for k in CONFIG},
            "modelos": list(nucleo.MODELOS), "modelo_do_servidor": nucleo.MODELO}


def configurar(uid, url, corpo: dict) -> dict:
    campos = {}
    for nome, valor in corpo.items():
        if nome not in CONFIG:
            raise Invalido(f"Configuração desconhecida: {nome}.")
        tipo, *faixa = CONFIG[nome]
        if nome == "modelo_conversa":
            valor = valor or None
            ok = valor is None or valor in nucleo.MODELOS
        else:
            ok = type(valor) is tipo and (not faixa or faixa[0] <= valor <= faixa[1])
        if not ok:
            raise Invalido(f"Valor inválido: {nome}.")
        campos[nome] = valor
    if campos:
        with db.como_usuario(uid, url) as conn:
            conn.execute("insert into configuracoes default values on conflict do nothing")
            atribuicoes = ", ".join(f"{c} = %s" for c in campos)  # nomes conferidos em CONFIG
            conn.execute(f"update configuracoes set {atribuicoes}", tuple(campos.values()))
    return {"ok": True}


def exportar(uid, url) -> dict:
    """Todos os dados da conta, menos os vetores (podem ser gerados de novo)."""
    with db.como_usuario(uid, url) as conn:
        return {t: conn.execute(f"select * from {t}").fetchall() for t in EXPORTAR}


def apagar_dados(uid, url) -> dict:
    with db.como_usuario(uid, url) as conn:
        for tabela in CONTEUDO:
            conn.execute(f"delete from {tabela}")
    return {"ok": True}


def apagar_conta(uid, url) -> dict:
    contas.apagar_conta(uid, url)
    return {"ok": True}


def indexar_depois(uid, url, gerador) -> None:
    if gerador:
        try:
            embeddings.indexar(uid, gerador, url)
        except Exception:
            nucleo.log.warning("indexação falhou")

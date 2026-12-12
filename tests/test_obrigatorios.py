"""Os 9 testes obrigatórios do projeto, na ordem em que foram pedidos.

Banco, contas, busca, regras e voz são os de verdade. O Claude é substituído: o que se prova
aqui é o que o sistema guarda e o que entrega ao modelo. O jeito de o Claude responder está em
test_claude_real.py, que só roda com credencial.
"""

import subprocess
import sys
import time
from pathlib import Path

import pgserver
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from cerebro import contas, contexto, curto_prazo, db, documentos, memorias, nucleo
from conftest import SENHA, novo_banco

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assistente  # noqa: E402
import voz  # noqa: E402


class Modelo:
    def __init__(self):
        self.pedidos = []

    def __call__(self, sistema, mensagens):
        self.pedidos.append((sistema, mensagens))
        return "Entendido."

    @property
    def registros(self):
        """O bloco de memória entregue na última pergunta."""
        return self.pedidos[-1][1][-1]["content"][0]["text"]


def extrator(tipo, conteudo, *, alvo_contem=None, chave=None):
    """Faz o papel da análise do Claude para uma fala."""
    def analisar(fala, anteriores, registros):
        alvo = next((r["id"] for r in registros if alvo_contem and alvo_contem in r["conteudo"]), None)
        return [{"tipo": tipo, "conteudo": conteudo, "trecho": fala, "explicito": True,
                 "alvo_id": alvo, "chave": chave}]
    return analisar


def falar(uid, fala, modelo, url, analise=None, conversa=None):
    s = nucleo.Servicos(modelo, extrator=analise)
    r = nucleo.responder(uid, fala, s, url, conversa_id=conversa)
    nucleo.depois_de_responder(uid, fala, r, s, url)
    with db.como_usuario(uid, url) as c:  # nenhuma falha escondida no segundo plano
        assert c.execute("select count(*) as n from execucoes where erro is not null").fetchone()["n"] == 0
    return r


def outra_conversa(uid, url):
    with db.como_usuario(uid, url) as c:
        return curto_prazo.abrir_conversa(c)


def reiniciar(tmp_path, preparar, conferir):
    """PostgreSQL próprio: prepara, desliga de verdade, liga de novo e confere."""
    srv = pgserver.get_server(tmp_path, cleanup_mode="stop")
    try:
        url = novo_banco(srv)
        db.migrar(url)
        uid = contas.criar_usuario("ana", SENHA, url)
        preparar(uid, url)
    finally:
        srv.cleanup()
    srv = pgserver.get_server(tmp_path, cleanup_mode="stop")
    try:
        conferir(uid, make_conninfo(srv.get_uri(), dbname=conninfo_to_dict(url)["dbname"]))
    finally:
        srv.cleanup()


def test_1_ensina_reinicia_e_lembra(tmp_path):
    def ensinar(uid, url):
        falar(uid, "O meu cachorro se chama Biscoito", Modelo(), url,
              extrator("fato", "O cachorro do usuário se chama Biscoito"))

    def perguntar(uid, url):
        m = Modelo()
        falar(uid, "Como se chama o meu cachorro?", m, url, conversa=outra_conversa(uid, url))
        assert "Biscoito" in m.registros

    reiniciar(tmp_path, ensinar, perguntar)


def test_2_correcao_registrada_e_lembrada(url, ana):
    falar(ana, "Minha reunião é na terça", Modelo(), url, extrator("fato", "A reunião é na terça"))
    falar(ana, "Corrigindo: a reunião é na quinta", Modelo(), url,
          extrator("correcao", "A reunião é na quinta", alvo_contem="terça"))
    with db.como_usuario(ana, url) as c:
        assert [m["conteudo"] for m in memorias.listar(c)] == ["A reunião é na quinta"]
        assert c.execute("select estado from correcoes").fetchone()["estado"] == "aplicada"
    m = Modelo()
    falar(ana, "Quando é a reunião?", m, url, conversa=outra_conversa(ana, url))
    assert "quinta" in m.registros and "correção" in m.registros.lower()


def test_3_preferencia_usada_em_outra_sessao(url, ana):
    falar(ana, "Prefiro respostas bem curtas", Modelo(), url,
          extrator("preferencia", "Prefere respostas curtas", chave="tamanho_resposta"))
    m = Modelo()
    falar(ana, "Explique o que é um eclipse", m, url, conversa=outra_conversa(ana, url))
    assert "respostas curtas" in m.registros


def test_4_pergunta_sobre_documento(url, ana):
    with db.como_usuario(ana, url) as c:
        documentos.adicionar(c, "manual.txt", "Para ligar o gerador, gire a chave azul.".encode())
    m = Modelo()
    r = falar(ana, "Como ligar o gerador?", m, url)
    assert "chave azul" in m.registros and "manual.txt" in m.registros
    assert r["fontes"] == ["manual.txt"]


def test_5_duas_contas_isoladas(url, ana, bia):
    falar(ana, "O código do meu armário é treze", Modelo(), url,
          extrator("fato", "O armário da Ana é o treze"))
    m = Modelo()
    falar(bia, "Qual é o armário?", m, url)
    assert "treze" not in str(m.pedidos) and contexto.SEM_REGISTRO in m.registros
    with db.como_usuario(bia, url) as c:
        assert memorias.listar(c, estado=None) == []
        assert c.execute("select count(*) as n from mensagens").fetchone()["n"] == 2  # só as dela


def test_6_sem_registro_nao_ha_o_que_fingir(url, ana):
    m = Modelo()
    falar(ana, "Onde eu guardei o passaporte?", m, url)
    assert contexto.SEM_REGISTRO in m.registros
    assert "não invente" in m.pedidos[-1][0]


def test_7_interromper_a_fala():
    escrito = []

    class Resposta:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def read(self, n):
            return bytes(n)  # áudio sem fim

    original = voz._abrir_audio
    voz._abrir_audio = lambda *a: Resposta()
    try:
        voz.tocar_pcm("oi", escrito.append, lambda: len(escrito) >= 2)
    finally:
        voz._abrir_audio = original
    assert len(escrito) == 2
    inicio = time.monotonic()  # um tocador de verdade (processo) é encerrado na hora
    assistente.tocar_processo([sys.executable, "-c", "import time; time.sleep(30)"], lambda: True)
    assert time.monotonic() - inicio < 5


def test_8_contradicao_duvidosa_nao_substitui_a_confiavel(url, ana):
    falar(ana, "Eu moro em Recife", Modelo(), url, extrator("fato", "O usuário mora em Recife"))
    falar(ana, "Acho que talvez eu more em Natal", Modelo(), url,
          extrator("correcao", "O usuário mora em Natal", alvo_contem="Recife"))
    with db.como_usuario(ana, url) as c:
        assert [m["conteudo"] for m in memorias.listar(c)] == ["O usuário mora em Recife"]
        assert c.execute("select estado from correcoes").fetchone()["estado"] == "pendente"
    m = Modelo()
    falar(ana, "Onde eu moro?", m, url, conversa=outra_conversa(ana, url))
    assert "Recife" in m.registros and "Natal" in m.registros


def test_9_servidor_reiniciado_mantem_os_dados(tmp_path):
    def gravar(uid, url):
        with db.como_usuario(uid, url) as c:
            memorias.criar(c, "dado que precisa sobreviver", "contexto", "teste")
        falar(uid, "registre esta conversa", Modelo(), url)

    def conferir(uid, url):
        with db.como_usuario(uid, url) as c:
            assert [m["conteudo"] for m in memorias.listar(c)] == ["dado que precisa sobreviver"]
            assert c.execute("select count(*) as n from mensagens").fetchone()["n"] == 2
        assert contas.entrar("ana", SENHA, url=url)

    reiniciar(tmp_path, gravar, conferir)

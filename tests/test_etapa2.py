import datetime
import os
from pathlib import Path

import pgserver
import psycopg
import pytest

from cerebro import backup, contas, db, importar_obsidian, memorias
from conftest import SENHA, novo_banco


def contar(conn, tabela):
    return conn.execute(f"select count(*) as n from {tabela}").fetchone()["n"]


def test_migrar_de_novo_nao_faz_nada(url):
    assert db.migrar(url) == []


def test_login(url, ana):
    assert contas.entrar("ana", "senha errada", url=url) is None
    assert contas.entrar("ninguem", SENHA, url=url) is None
    token = contas.entrar("ANA", SENHA, url=url)
    assert contas.usuario_do_token(token, url) == ana
    contas.sair(token, url)
    assert contas.usuario_do_token(token, url) is None
    vencido = contas.entrar("ana", SENHA, dias=-1, url=url)
    assert contas.usuario_do_token(vencido, url) is None


def test_uma_conta_nao_alcanca_a_outra(url, ana, bia):
    with db.como_usuario(ana, url) as c:
        segredo, _ = memorias.criar(c, "segredo da Ana", "fato_usuario", "teste")
    with db.como_usuario(bia, url) as c:
        minha, _ = memorias.criar(c, "memória da Bia", "fato_usuario", "teste")
        assert [m["id"] for m in memorias.listar(c, estado=None)] == [minha]
        assert memorias.obter(c, segredo) is None
        assert memorias.atualizar(c, segredo, conteudo="invadida") is False
        assert memorias.apagar(c, segredo) is False
        assert memorias.historico(c, segredo) == []
    for sql, valores in [
        ("insert into memorias (usuario_id, conteudo, categoria, origem) "
         "values (%s, 'x', 'contexto', 'teste')", (ana,)),
        ("select * from usuarios", ()),
        ("select * from tokens", ()),
        ("insert into historico (usuario_id, tabela, registro_id, acao) "
         "values (%s, 'memorias', %s, 'criada')", (bia, minha)),
    ]:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with db.como_usuario(bia, url) as c:
                c.execute(sql, valores)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with db.como_usuario(bia, url) as c:
            memorias.relacionar(c, minha, segredo)
    with db.como_usuario(ana, url) as c:
        assert memorias.obter(c, segredo)["conteudo"] == "segredo da Ana"


def test_sem_usuario_definido_nada_aparece(url, ana):
    with db.como_usuario(ana, url) as c:
        memorias.criar(c, "algo", "contexto", "teste")
    with db.conectar(url) as c, c.transaction():
        c.execute("set local role tanya_app")
        assert contar(c, "memorias") == 0


def test_duplicata_historico_e_apagar(url, ana):
    with db.como_usuario(ana, url) as c:
        a, criada = memorias.criar(c, "Gosta de café", "preferencia", "teste")
        b, de_novo = memorias.criar(c, "  gosta   de CAFÉ ", "preferencia", "teste")
        assert (criada, de_novo, a) == (True, False, b)
    with db.como_usuario(ana, url) as c:
        memorias.atualizar(c, a, conteudo="Gosta de chá")
    with db.como_usuario(ana, url) as c:
        h = memorias.historico(c, a)
        assert [x["acao"] for x in h] == ["criada", "alterada"]
        assert h[1]["antes"]["conteudo"] == "Gosta de café"
        assert memorias.obter(c, a)["atualizada_em"] > memorias.obter(c, a)["criada_em"]
        assert memorias.apagar(c, a)
        resto = memorias.historico(c, a)
        assert [x["acao"] for x in resto] == ["apagada"]
        assert resto[0]["antes"] is None and resto[0]["depois"] is None
        with pytest.raises(ValueError):
            memorias.atualizar(c, a, usuario_id=ana)


def test_memoria_vencida(url, ana):
    ontem = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=1)
    with db.como_usuario(ana, url) as c:
        velha, _ = memorias.criar(c, "reunião hoje", "contexto", "teste", expira_em=ontem)
        assert memorias.listar(c) == []
        nova, criada = memorias.criar(c, "reunião hoje", "contexto", "teste")
        assert criada and nova != velha
        assert memorias.obter(c, velha)["estado"] == "desatualizada"


def test_apagar_conta_remove_tudo(url, ana):
    with db.como_usuario(ana, url) as c:
        memorias.criar(c, "algo", "contexto", "teste")
    contas.apagar_conta(ana, url)
    with db.conectar(url) as c:
        assert contar(c, "memorias") == 0
        assert contar(c, "historico") == 0


def test_coluna_vetorial_busca_por_cosseno(url, ana):
    """Só o esquema: os embeddings de verdade entram na etapa 4."""
    def eixo(i):
        return "[" + ",".join("1" if j == i else "0" for j in range(1024)) + "]"

    with db.como_usuario(ana, url) as c:
        for i, texto in enumerate(["primeira", "segunda"]):
            mid, _ = memorias.criar(c, texto, "contexto", "teste")
            c.execute("insert into embeddings (memoria_id, modelo, vetor) values (%s, 'vetor-de-teste', %s)",
                      (mid, eixo(i)))
        perto = c.execute(
            "select m.conteudo from embeddings e join memorias m on m.id = e.memoria_id "
            "order by e.vetor <=> %s limit 1", (eixo(1),)).fetchone()
        assert perto["conteudo"] == "segunda"


def test_persiste_depois_de_desligar_o_banco(tmp_path):
    """Liga, grava, desliga o PostgreSQL, liga de novo e lê."""
    srv = pgserver.get_server(tmp_path, cleanup_mode="stop")
    try:
        url = novo_banco(srv)
        db.migrar(url)
        uid = contas.criar_usuario("ana", SENHA, url)
        with db.como_usuario(uid, url) as c:
            mid, _ = memorias.criar(c, "lembre de mim", "fato_usuario", "teste")
    finally:
        srv.cleanup()
    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(url, connect_timeout=3)
    srv = pgserver.get_server(tmp_path, cleanup_mode="stop")
    try:
        from psycopg.conninfo import conninfo_to_dict, make_conninfo

        url = make_conninfo(srv.get_uri(), dbname=conninfo_to_dict(url)["dbname"])
        with db.como_usuario(uid, url) as c:
            assert memorias.obter(c, mid)["conteudo"] == "lembre de mim"
    finally:
        srv.cleanup()


def test_importar_cofre(tmp_path, url, ana):
    cofre = tmp_path / "cofre"
    arquivos = {
        "Comandante.md": "# Comandante\n\n- Mora em uma casa azul\n",
        "Tanya.md": "# Tanya\n\nSou a Major.\n- (2026-01-02) Prefiro relatórios curtos\n",
        "Conhecimento/Java.md": "# Java\n\n- (2026-01-02) Java tem classes\n",
        "Opiniões/Café.md": "# Café\n\n- (2026-01-02) Café é eficiente\n",
        "Diário/2026-01-02.md": "# Diário\n\n- **10:30** Comandante: olá\n  - Tanya: Entendido.\n",
        "Reflexões/Reflexão 2026-01-02.md": "# Reflexão\n\n## 11:00\n\nFui bem.\n",
    }
    for nome, texto in arquivos.items():
        (cofre / nome).parent.mkdir(parents=True, exist_ok=True)
        (cofre / nome).write_text(texto, encoding="utf-8")
    antes = {p: p.read_bytes() for p in cofre.rglob("*.md")}

    with db.como_usuario(ana, url) as c:
        assert importar_obsidian.importar(c, cofre) == {
            "memorias": 1, "conhecimentos": 3, "experiencias": 1, "reflexoes": 1}
    with db.como_usuario(ana, url) as c:
        assert set(importar_obsidian.importar(c, cofre).values()) == {0}
        memorias.atualizar(c, memorias.listar(c)[0]["id"], estado="arquivada")
        assert importar_obsidian.importar(c, cofre)["memorias"] == 0
    assert antes == {p: p.read_bytes() for p in cofre.rglob("*.md")}


def test_backup_e_restauracao(tmp_path, servidor, url, ana, bia, monkeypatch):
    monkeypatch.setenv("PG_BIN", str(Path(pgserver.__file__).parent / "pginstall" / "bin"))
    with db.como_usuario(ana, url) as c:
        mid, _ = memorias.criar(c, "guardar no backup", "fato_usuario", "teste")
    arquivo = tmp_path / "copia.dump"
    backup.fazer(arquivo, url)
    assert os.path.getsize(arquivo) > 0

    destino = novo_banco(servidor)
    backup.restaurar(arquivo, destino)
    with db.como_usuario(ana, destino) as c:
        assert memorias.obter(c, mid)["conteudo"] == "guardar no backup"
    with db.como_usuario(bia, destino) as c:
        assert memorias.obter(c, mid) is None
    assert db.migrar(destino) == []

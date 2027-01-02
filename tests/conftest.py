"""Testes com um PostgreSQL + pgvector de verdade, iniciado pelo pacote pgserver."""

import sys
from pathlib import Path
from uuid import uuid4

import pgserver
import psycopg
import pytest
from psycopg.conninfo import make_conninfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cerebro import contas, db  # noqa: E402

SENHA = "senha-de-teste-123"


@pytest.fixture(autouse=True)
def modo_nuvem_nos_testes_antigos(monkeypatch):
    """O padrão agora é o cérebro próprio; os testes antigos cobrem o modo nuvem.
    Os testes do modo próprio (test_tanya_local.py) tiram esta variável."""
    monkeypatch.setenv("TANYA_NUVEM", "1")


@pytest.fixture(autouse=True)
def voz_dele_fora_dos_testes(monkeypatch, tmp_path):
    """O botão de voz (arquivo .sem-voz) é uma escolha dele; os testes não leem nem mudam."""
    import assistente

    monkeypatch.setattr(assistente, "ARQ_SEM_VOZ", tmp_path / ".sem-voz")


@pytest.fixture(scope="session")
def pasta_banco(tmp_path_factory):
    return tmp_path_factory.mktemp("pg")


@pytest.fixture(scope="session")
def servidor(pasta_banco):
    srv = pgserver.get_server(pasta_banco, cleanup_mode="stop")
    yield srv
    srv.cleanup()


def novo_banco(servidor) -> str:
    nome = f"t_{uuid4().hex}"
    with psycopg.connect(servidor.get_uri(), autocommit=True) as c:
        c.execute(f"create database {nome}")
    return make_conninfo(servidor.get_uri(), dbname=nome)


@pytest.fixture
def url(servidor):
    u = novo_banco(servidor)
    db.migrar(u)
    return u


@pytest.fixture
def ana(url):
    return contas.criar_usuario("ana", SENHA, url)


@pytest.fixture
def bia(url):
    return contas.criar_usuario("bia", SENHA, url)

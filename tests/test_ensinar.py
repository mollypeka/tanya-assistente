import json

import pytest

import assistente


@pytest.fixture
def cofre(monkeypatch, tmp_path):
    monkeypatch.setattr(assistente, "COFRE", tmp_path)
    return tmp_path


def test_lembra_que_guarda_o_fato(cofre):
    assert "Fabinho" in assistente.ensinar("Tanya, lembra que meus apelidos são Fabinho e Binho.")
    assert any("Fabinho e Binho" in f for f in assistente.fatos_comandante())


def test_pergunta_e_conversa_normal(cofre):
    assert assistente.ensinar("lembra que eu te falei do nmap?") is None
    assert assistente.ensinar("quais são os meus apelidos") is None
    assert assistente.ensinar("errado é pensar assim") is None


def test_o_certo_e_corrige_a_ultima_resposta_dela(cofre):
    assistente.anotar_aula("capital da Austrália", "Sydney", "tanya")
    assert assistente.ensinar("o certo é Canberra")
    linha = (cofre / "Aprendizado" / "aulas.jsonl").read_text(encoding="utf-8").splitlines()[-1]
    assert json.loads(linha)["correcao"] == "Canberra"

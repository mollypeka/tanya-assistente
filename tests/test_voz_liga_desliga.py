import assistente


def test_liga_e_desliga_a_voz(monkeypatch, tmp_path):
    monkeypatch.setattr(assistente, "ARQ_SEM_VOZ", tmp_path / ".sem-voz")
    monkeypatch.delenv("TANYA_SEM_VOZ", raising=False)
    faladas = []
    monkeypatch.setattr(assistente, "falar", faladas.append)
    assert not assistente.sem_voz()
    assert assistente.comando_de_voz("Tanya, desliga a voz.")
    assert assistente.sem_voz()
    assert assistente.comando_de_voz("liga a voz")
    assert not assistente.sem_voz() and faladas == ["Voz ligada."]
    assert not assistente.comando_de_voz("como eu desligo a voz do Windows?")


def test_lembrete_vai_so_na_copia_da_pergunta():
    mensagens = [{"role": "system", "content": "s"}, {"role": "user", "content": "oi"}]
    novas = assistente.com_lembrete(mensagens)
    assert novas[-1]["content"].endswith(assistente.LEMBRETE)
    assert mensagens[-1]["content"] == "oi"

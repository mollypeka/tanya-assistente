import treino


def test_v2_e_comparada_com_a_original(monkeypatch, tmp_path):
    (tmp_path / "adaptadores" / "4b-v2").mkdir(parents=True)
    monkeypatch.setattr(treino, "TREINO", tmp_path)
    assert treino.versoes_para_comparar("4b") == ("tanya:4b", "tanya:4b-v2")


def test_v3_e_comparada_com_a_v2(monkeypatch, tmp_path):
    for v in ("4b-v2", "4b-v3"):
        (tmp_path / "adaptadores" / v).mkdir(parents=True)
    monkeypatch.setattr(treino, "TREINO", tmp_path)
    assert treino.versoes_para_comparar("4b") == ("tanya:4b-v2", "tanya:4b-v3")


def test_assinatura_muda_se_o_caderno_ou_as_epocas_mudam(tmp_path):
    c = tmp_path / "caderno.jsonl"
    c.write_text("a", encoding="utf-8")
    antes = treino.assinatura(c, "4b", 3)
    assert antes == treino.assinatura(c, "4b", 3.0)
    assert antes != treino.assinatura(c, "4b", 2)
    c.write_text("b", encoding="utf-8")
    assert antes != treino.assinatura(c, "4b", 3)


def test_treino_parado_mantem_o_caderno(monkeypatch, tmp_path):
    monkeypatch.setattr(treino, "TREINO", tmp_path)
    ponto = treino.ponto_de_controle("4b")
    ponto.parent.mkdir(parents=True)
    ponto.write_bytes(b"x")
    chamadas = []
    monkeypatch.setattr(treino, "montar_caderno", lambda *a: chamadas.append("caderno"))
    monkeypatch.setattr(treino, "provar", lambda t: chamadas.append("prova"))
    import treino_lora
    monkeypatch.setattr(treino_lora, "treinar", lambda *a: chamadas.append("treino"))
    monkeypatch.setattr(treino_lora, "para_ollama", lambda *a: chamadas.append("ollama"))
    monkeypatch.setattr("sys.argv", ["treino.py", "--tudo"])
    treino.main()
    assert chamadas == ["treino", "ollama", "prova"]

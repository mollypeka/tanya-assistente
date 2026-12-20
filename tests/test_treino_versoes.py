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

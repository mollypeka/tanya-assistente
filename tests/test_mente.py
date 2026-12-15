"""Mente coletiva: o que a Tanya do PC aprende chega na do celular, e vice-versa."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mente  # noqa: E402


def git(*args, cwd=None):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main",
                    *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def duas_tanyas(tmp_path, monkeypatch):
    monkeypatch.delenv("TANYA_MENTE_SYNC", raising=False)
    remoto = tmp_path / "mente.git"
    git("init", "--bare", "-q", str(remoto))
    pc = tmp_path / "pc"
    git("clone", "-q", str(remoto), str(pc))
    (pc / "Tanya.md").write_text("# Tanya\n", encoding="utf-8")
    assert mente.guardar(pc, "início", "PC")
    cel = tmp_path / "celular"
    git("clone", "-q", str(remoto), str(cel))
    return pc, cel


def test_o_que_o_pc_aprende_chega_no_celular(duas_tanyas):
    pc, cel = duas_tanyas
    (pc / "Conhecimento").mkdir()
    (pc / "Conhecimento" / "Café.md").write_text("- o Comandante gosta de café sem açúcar\n", encoding="utf-8")
    assert mente.guardar(pc, "conversa", "PC")
    assert mente.puxar(cel) == "mente atualizada"
    assert "sem açúcar" in (cel / "Conhecimento" / "Café.md").read_text(encoding="utf-8")


def test_as_duas_aprendendo_ao_mesmo_tempo_nada_se_perde(duas_tanyas):
    pc, cel = duas_tanyas
    with (pc / "Tanya.md").open("a", encoding="utf-8") as f:
        f.write("- aprendi no PC\n")
    with (cel / "Tanya.md").open("a", encoding="utf-8") as f:
        f.write("- aprendi no celular\n")
    assert mente.guardar(pc, "conversa", "PC")
    assert mente.guardar(cel, "conversa", "celular")  # junta em vez de dar conflito
    assert mente.puxar(pc) == "mente atualizada"
    for lado in (pc, cel):
        texto = (lado / "Tanya.md").read_text(encoding="utf-8")
        assert "aprendi no PC" in texto and "aprendi no celular" in texto


def test_sem_internet_guarda_e_envia_depois(duas_tanyas, tmp_path):
    pc, cel = duas_tanyas
    remoto = tmp_path / "mente.git"
    remoto.rename(tmp_path / "fora-do-ar.git")
    (pc / "Nota.md").write_text("- algo novo\n", encoding="utf-8")
    assert not mente.guardar(pc, "conversa", "PC")  # não enviou, mas guardou aqui
    (tmp_path / "fora-do-ar.git").rename(remoto)
    assert mente.guardar(pc, "de novo", "PC")  # voltou a internet: sobe o que ficou
    mente.puxar(cel)
    assert (cel / "Nota.md").exists()


def test_desligada_nao_mexe_no_git(duas_tanyas, monkeypatch):
    pc, _ = duas_tanyas
    monkeypatch.setenv("TANYA_MENTE_SYNC", "0")
    assert not mente.ativa(pc) and mente.puxar(pc) == ""


def test_conversa_vira_aula(tmp_path, monkeypatch):
    import assistente

    monkeypatch.setattr(assistente, "COFRE", tmp_path)
    assistente.anotar_aula("Que horas são?", "Hora de trabalhar.", "tanya")
    linha = json.loads((tmp_path / "Aprendizado" / "aulas.jsonl").read_text(encoding="utf-8"))
    assert linha["pedido"] == "Que horas são?" and linha["quem"] == "tanya"
    assert linha["nota"] is None and linha["aparelho"] in ("PC", "celular")
    assert (tmp_path / "Aprendizado" / "Leia-me.md").exists()

"""Testes do Terminal da Tanya. Não tocam a rede nem o WSL: tudo é dublê (monkeypatch)."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import capacidades
import terminal


def _cp(saida="ok", codigo=0):
    return subprocess.CompletedProcess(args="x", returncode=codigo, stdout=saida, stderr="")


@pytest.fixture
def kali_falso(monkeypatch, tmp_path):
    """Finge que o Kali está pronto e tudo está instalado; guarda o último comando rodado."""
    estado = {"rodou": None, "mundo": None}
    monkeypatch.setattr(terminal, "kali_pronto", lambda: True)
    monkeypatch.setattr(terminal, "tem_no_kali", lambda f: True)
    monkeypatch.setattr(capacidades, "COFRE", tmp_path)

    def fake_kali(cmd, timeout=600):
        estado["rodou"], estado["mundo"] = cmd, "kali"
        return _cp(f"[saída de: {cmd}]")

    def fake_win(cmd, timeout=600):
        estado["rodou"], estado["mundo"] = cmd, "win"
        return _cp(f"[win: {cmd}]")

    monkeypatch.setattr(terminal, "rodar_kali", fake_kali)
    monkeypatch.setattr(terminal, "rodar_windows", fake_win)
    return estado


def test_a_lingua_lista_os_verbos():
    ajuda = terminal.ferramentas()
    for v in ("varrer", "sub", "bug", "osint", "shodan", "senha", "linux", "win"):
        assert v in ajuda


def test_monta_os_comandos_certos():
    casos = {
        "varrer 127.0.0.1": "nmap -sV -sC -T4 127.0.0.1",
        "sub exemplo.com": "subfinder -d exemplo.com -silent",
        "nuclei https://x.com": "nuclei -u https://x.com -silent",
        "senha h.txt rockyou": "hashcat h.txt /usr/share/wordlists/rockyou.txt",
    }
    for linha, esperado in casos.items():
        v, a = linha.split()[0], linha.split()[1:]
        cmd, _, _ = terminal.VERBOS[v][2](a)
        assert cmd == esperado, f"{linha} -> {cmd}"


def test_osint_escolhe_a_ferramenta_pelo_alvo():
    assert "holehe" in terminal.VERBOS["osint"][2](["fulano@email.com"])[0]
    assert "theHarvester" in terminal.VERBOS["osint"][2](["exemplo.com"])[0]
    assert "sherlock" in terminal.VERBOS["osint"][2](["joaozinho"])[0]


def test_externo_distingue_local_de_fora():
    for dentro in ("127.0.0.1", "localhost", "192.168.0.5", "10.0.0.1", "x.local"):
        assert terminal._externo(dentro) is False
    for fora in ("exemplo.com", "8.8.8.8", "https://site.com/a"):
        assert terminal._externo(fora) is True


def test_alvo_de_fora_pede_autorizacao(kali_falso, monkeypatch):
    monkeypatch.setenv("TANYA_LIBERDADE", "cuidado")
    perguntas = []
    r = terminal.falar("varrer exemplo.com", lambda t: perguntas.append(t) or False)
    assert "não disparei" in r
    assert perguntas and "exemplo.com" in perguntas[0]
    assert kali_falso["rodou"] is None  # não rodou


def test_alvo_local_nao_pede_nada(kali_falso, monkeypatch):
    monkeypatch.setenv("TANYA_LIBERDADE", "cuidado")
    r = terminal.falar("varrer 127.0.0.1", lambda t: pytest.fail(f"perguntou à toa: {t}"))
    assert kali_falso["rodou"] == "nmap -sV -sC -T4 127.0.0.1"
    assert "Pronto" in r


def test_modo_total_nao_pergunta_nem_para_alvo_de_fora(kali_falso, monkeypatch):
    monkeypatch.setenv("TANYA_LIBERDADE", "total")
    terminal.falar("varrer exemplo.com", lambda t: pytest.fail("não era pra perguntar no total"))
    assert kali_falso["rodou"] == "nmap -sV -sC -T4 exemplo.com"


def test_comando_perigoso_nunca_roda(kali_falso):
    r = terminal.falar("linux rm -rf /", lambda t: True)
    assert "não rodo" in r
    assert kali_falso["rodou"] is None


def test_win_roda_no_windows(kali_falso, monkeypatch):
    monkeypatch.setenv("TANYA_LIBERDADE", "total")
    terminal.falar("win Get-Date", lambda t: True)
    assert kali_falso["mundo"] == "win"
    assert kali_falso["rodou"] == "Get-Date"


def test_verbo_desconhecido_explica():
    r = terminal.falar("abracadabra x", lambda t: True)
    assert "não conheço" in r.lower()


def test_instala_quando_falta_a_ferramenta(monkeypatch, tmp_path):
    monkeypatch.setenv("TANYA_LIBERDADE", "cuidado")
    monkeypatch.setattr(capacidades, "COFRE", tmp_path)
    monkeypatch.setattr(terminal, "kali_pronto", lambda: True)
    monkeypatch.setattr(terminal, "tem_no_kali", lambda f: False)  # nunca tem
    pedidos = []
    monkeypatch.setattr(terminal, "instalar_no_kali", lambda p: pedidos.append(p) or "instalei")
    r = terminal.falar("sub exemplo.com", lambda t: False)  # não deixa instalar
    assert "não deixou instalar" in r
    assert pedidos == []

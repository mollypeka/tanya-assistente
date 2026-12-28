import pytest

import voz


def test_fish_lenta_desiste_rapido_e_descansa(monkeypatch):
    monkeypatch.setenv("FISH_API_KEY", "x")
    monkeypatch.setenv("ASSISTENTE_VOZ_SERVICO", "fish")
    monkeypatch.delenv("FISH_ESPERA", raising=False)
    monkeypatch.setattr(voz, "_fish_parada_ate", 0.0)
    pedidos = []

    def lenta(pedido, timeout):
        pedidos.append(timeout)
        raise TimeoutError("demorou")

    for _ in range(2):
        with pytest.raises(voz.FalhaVoz):
            voz._pedir("/v1/tts", {}, lenta)
    assert pedidos == [10]  # a segunda nem tenta: a reserva fala na hora

    monkeypatch.setattr(voz, "_fish_parada_ate", 0.0)  # passou o descanso
    assert voz._pedir("/v1/tts", {}, lambda p, timeout: "som") == "som"

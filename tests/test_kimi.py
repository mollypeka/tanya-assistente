import assistente


class Resposta:
    status_code = 200

    def json(self):
        return {"choices": [{"message": {"content": "oi"}}]}


def test_kimi_desligado_por_padrao(monkeypatch):
    monkeypatch.delenv("TANYA_KIMI", raising=False)
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    assert not assistente.kimi_ligado()


def test_kimi_nao_leva_as_notas_pessoais(monkeypatch):
    monkeypatch.setenv("TANYA_KIMI", "1")
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    monkeypatch.delenv("TANYA_KIMI_MEMORIA", raising=False)
    enviados = []

    def enviar(url, **kw):
        enviados.append((url, kw))
        return Resposta()

    mensagens = [{"role": "system", "content": "Você é Tanya.\n\nNota [[Tanya]]: eu\nSEGREDO"},
                 {"role": "user", "content": "oi"}]
    assert assistente.pedir_local(mensagens, enviar=enviar) == "oi"
    url, kw = enviados[0]
    assert url.startswith("https://integrate.api.nvidia.com/")
    assert "SEGREDO" not in str(kw["json"]) and "Você é Tanya." in kw["json"]["messages"][0]["content"]


def test_servidor_proprio_leva_a_memoria(monkeypatch):
    monkeypatch.setenv("TANYA_PRO_URL", "https://meu.servidor/v1/")
    enviados = []

    def enviar(url, **kw):
        enviados.append((url, kw))
        return Resposta()

    mensagens = [{"role": "system", "content": "Nota [[Tanya]]: MINHA MEMORIA"}, {"role": "user", "content": "oi"}]
    assert assistente.pedir_local(mensagens, enviar=enviar) == "oi"
    assert enviados[0][0] == "https://meu.servidor/v1/chat/completions"
    assert "MINHA MEMORIA" in str(enviados[0][1]["json"])

import prova


class Resposta:
    status_code = 200

    def __init__(self, texto):
        self._texto = texto
        self.text = texto

    def json(self):
        return {"message": {"content": self._texto}}


def test_numero_acha_o_valor_certo():
    assert prova.numero(60)("Fica R$ 60,00, Comandante.")
    assert prova.numero(3)("Levam 3 minutos.")
    assert not prova.numero(60)("Fica R$ 55.")


def test_codigo_certo_passa_e_errado_falha():
    testes = "assert fib(10) == 55"
    certo = "Aqui:\n```python\ndef fib(n):\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n```"
    errado = "```python\ndef fib(n):\n    return n\n```"
    assert prova.codigo(testes)(certo)
    assert not prova.codigo(testes)(errado)


def test_codigo_perigoso_nem_roda():
    perigoso = "```python\nimport os\ndef fib(n):\n    os.remove('x')\n    return 55\n```"
    assert not prova.codigo("assert fib(10) == 55")(perigoso)


def test_codigo_que_trava_nao_prende_a_prova():
    trava = "```python\ndef fib(n):\n    while True:\n        pass\n```"
    assert not prova.codigo("assert fib(1) == 1")(trava)


def test_marcacao_de_acao():
    assert prova.marca(r"<terminal>\s*varrer[^<]*127\.0\.0\.1")("Vou varrer. <terminal>varrer 127.0.0.1</terminal>")
    assert not prova.marca(r"<ler>[^<]*notas\.txt")("Não consigo ler arquivos.")


def test_prova_inteira_com_respostas_perfeitas(monkeypatch, tmp_path):
    monkeypatch.setattr(prova, "SAIDA", tmp_path)
    gabarito = {
        "desconto": "60", "máquinas": "3", "João": "20", "trem": "17:15", "sequência": "42",
        "eh_primo": "```python\ndef eh_primo(n):\n    if n < 2:\n        return False\n    return all(n % d for d in range(2, int(n ** 0.5) + 1))\n```",
        "inverter_palavras": "```python\ndef inverter_palavras(frase):\n    return ' '.join(reversed(frase.split()))\n```",
        "contar_vogais": "```python\ndef contar_vogais(texto):\n    return sum(c in 'aeiou' for c in texto.lower())\n```",
        "fib": "```python\ndef fib(n):\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n```",
        "SSH": "22", "nmap": "Use -sV.", "XSS": "Cross-Site Scripting.", "GPU": "O hashcat.",
        "varredura": "<terminal>varrer 127.0.0.1</terminal>", "versão do Python": "<comando>python --version</comando>",
        "notas.txt": "<ler>notas.txt</ler>", "Austrália": "Canberra.", "fotossíntese": "A planta usa a luz do sol.",
    }

    def enviar(url, json, timeout):
        pergunta = json["messages"][-1]["content"]
        chave = next(k for k in gabarito if k in pergunta)
        return Resposta(gabarito[chave])

    r = prova.aplicar("tanya:teste", enviar=enviar, mostrar=lambda *_: None)
    assert r["nota"] == 100
    assert (tmp_path / f"tanya_teste-{r['dia']}.json").exists()
    assert "100%" in prova.quadro([r])

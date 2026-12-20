import assistente


def preparar(monkeypatch, resposta_do_cerebro):
    """Liga um cérebro de mentira: resposta_do_cerebro(n, fala) devolve o texto e pode pedir outra ação."""
    feito, pensou, falou = [], [], []
    monkeypatch.setattr(assistente, "executar_acao_crua", lambda t, v: feito.append((t, v)) or f"saída de {v}")
    monkeypatch.setattr(assistente, "falar", lambda texto: falou.append(texto))
    monkeypatch.setattr(assistente, "resumir_para_fala", lambda acao, cru: f"resumo: {cru}")

    def pensar(fala, de_ferramenta=False):
        pensou.append((fala, de_ferramenta))
        return resposta_do_cerebro(len(pensou), fala)

    monkeypatch.setattr(assistente, "pensar", pensar)
    assistente.acoes_pendentes.clear()
    return feito, pensou, falou


def test_ela_ve_o_resultado_e_faz_o_proximo_passo(monkeypatch):
    def cerebro(n, fala):
        if n == 1:
            assistente.acoes_pendentes.append(("comando", "type relatorio.txt"))
            return "Achei o relatório, vou abrir."
        return "Pronto: o relatório diz que está tudo certo."

    feito, pensou, falou = preparar(monkeypatch, cerebro)
    assistente.acoes_pendentes.append(("comando", "dir"))
    assistente.executar_acoes_pendentes()

    assert feito == [("comando", "dir"), ("comando", "type relatorio.txt")]
    assert all(de_ferramenta for _, de_ferramenta in pensou) and len(pensou) == 2
    assert "saída de dir" in pensou[0][0]  # ela recebeu o resultado do primeiro passo
    assert falou[-1] == "Pronto: o relatório diz que está tudo certo."


def test_nao_fica_em_circulo_repetindo_a_mesma_acao(monkeypatch):
    def cerebro(n, fala):
        assistente.acoes_pendentes.append(("comando", "dir"))  # tenta repetir sempre
        return "De novo."

    feito, pensou, _ = preparar(monkeypatch, cerebro)
    assistente.acoes_pendentes.append(("comando", "dir"))
    assistente.executar_acoes_pendentes()
    assert feito == [("comando", "dir")]
    assert len(pensou) == 1


def test_para_no_limite_de_passos(monkeypatch):
    monkeypatch.setattr(assistente, "MAX_PASSOS", 2)

    def cerebro(n, fala):
        assistente.acoes_pendentes.append(("comando", f"passo {n}"))  # nunca termina sozinha
        return f"Indo para o passo {n}."

    feito, pensou, falou = preparar(monkeypatch, cerebro)
    assistente.acoes_pendentes.append(("comando", "passo 0"))
    assistente.executar_acoes_pendentes()
    assert len(feito) == 3  # o primeiro + 2 voltas
    assert len(pensou) == 2
    assert falou[-1].startswith("resumo:")  # na última só conta o que deu
    assert not assistente.acoes_pendentes


def test_acao_que_termina_sozinha_nao_volta_ao_cerebro(monkeypatch):
    feito, pensou, falou = preparar(monkeypatch, lambda n, f: "não devia ser chamada")
    monkeypatch.setattr(assistente, "executar_acao", lambda t, v: "Atualizei.")
    assistente.acoes_pendentes.append(("atualizar", ""))
    assistente.executar_acoes_pendentes()
    assert falou == ["Atualizei."] and not pensou and not feito

import json
import subprocess

import pytest

import fabrica_aulas as fa
import treino


class Rodou:
    def __init__(self, saida="", codigo=0):
        self.stdout, self.stderr, self.returncode = saida, "", codigo


@pytest.mark.parametrize("cmd", [
    "Get-ChildItem", "dir", "Get-Content app.log -Tail 20", "Get-Content app.log | Select-String ERROR",
    "Import-Csv vendas.csv | Measure-Object", "python --version", "Get-Content notas.txt | Measure-Object -Line",
])
def test_comandos_de_leitura_passam(cmd):
    assert fa.comando_seguro(cmd)


@pytest.mark.parametrize("cmd", [
    "Get-ChildItem Env:", "type $env:USERPROFILE", "Remove-Item app.log", "Get-Content ..\\segredo.txt",
    "Get-Content C:\\Windows\\win.ini", "Get-ChildItem /", "python -c print(1)", "Get-Content a.txt > b.txt",
    "Invoke-WebRequest http://x", "Get-ChildItem; Remove-Item x", "Get-ChildItem HKCU:", "whoami",
    "Get-Content app.log | Out-File copia.txt", "Start-Process notepad",
])
def test_comandos_perigosos_ou_de_fora_nao_passam(cmd):
    assert not fa.comando_seguro(cmd)


def test_resultado_no_mesmo_formato_do_uso_real(tmp_path):
    ok = fa.rodar_na_sala("dir", tmp_path, rodar=lambda *a, **k: Rodou("app.log"))
    erro = fa.rodar_na_sala("dir", tmp_path, rodar=lambda *a, **k: Rodou("não achei", 1))
    assert ok == "Rodei: app.log" and erro.startswith("Deu erro (código 1):")
    assert fa.rodar_na_sala("Remove-Item x", tmp_path, rodar=lambda *a, **k: pytest.fail("rodou!")) is None


def test_ler_so_dentro_da_sala(tmp_path):
    (tmp_path / "notas.txt").write_text("comprar café", encoding="utf-8")
    assert "comprar café" in fa.ler_na_sala("notas.txt", tmp_path)
    assert "Não achei" in fa.ler_na_sala("..\\..\\segredo.txt", tmp_path)


def test_nunca_aprende_com_modelo_fechado():
    assert fa.consultar("oi", lambda p: ("resposta", "OpenRouter/anthropic/claude-x")) is None
    assert fa.consultar("oi", lambda p: ("resposta", "OpenRouter/openai/gpt-oss-120b:free"))[0] == "resposta"


def test_aula_fundo():
    respostas = iter([("Como funciona o TCP handshake?", "OpenRouter/qwen/qwen3:free"),
                      ("Explicação longa e detalhada. " * 20, "OpenRouter/qwen/qwen3:free")])
    aula = fa.aula_fundo("redes", lambda p: next(respostas))
    assert aula["tipo"] == "fundo" and [m["role"] for m in aula["messages"]] == ["system", "user", "assistant"]
    assert "TEXTO" in aula["messages"][0]["content"]  # estilo aprofundado do modo texto


def test_aula_agente_roda_de_verdade_e_ve_o_resultado(tmp_path):
    falas = iter([("Quantos arquivos tem na pasta?", "OpenRouter/openai/gpt-oss-120b:free"),
                  ("Vou olhar. <comando>Get-ChildItem</comando>", "OpenRouter/openai/gpt-oss-120b:free"),
                  ("Tem 2 arquivos: app.log e notas.txt.", "OpenRouter/openai/gpt-oss-120b:free")])
    aula = fa.aula_agente(tmp_path, ["app.log", "notas.txt"], lambda p: next(falas),
                          rodar=lambda *a, **k: Rodou("app.log\nnotas.txt"))
    papeis = [m["role"] for m in aula["messages"]]
    assert papeis == ["system", "user", "assistant", "user", "assistant"]
    assert "Rodei: app.log" in aula["messages"][3]["content"]
    assert "<comando>" in aula["messages"][0]["content"]  # ela sabe as marcações


def test_aula_com_comando_inseguro_e_descartada(tmp_path):
    falas = iter([("Apaga o log.", "OpenRouter/qwen/qwen3:free"),
                  ("<comando>Remove-Item app.log</comando>", "OpenRouter/qwen/qwen3:free")])
    assert fa.aula_agente(tmp_path, ["app.log"], lambda p: next(falas),
                          rodar=lambda *a, **k: pytest.fail("rodou!")) is None


def test_caderno_quebra_a_tarefa_em_um_exemplo_por_passo(tmp_path):
    apr = tmp_path / "Aprendizado"
    apr.mkdir()
    tarefa = {"tipo": "agente", "professora": "OpenRouter/openai/gpt-oss-120b:free", "messages": [
        {"role": "system", "content": "s"}, {"role": "user", "content": "conta os arquivos"},
        {"role": "assistant", "content": "<comando>dir</comando>"}, {"role": "user", "content": "Rodei: a b"},
        {"role": "assistant", "content": "São 2."}]}
    fechada = dict(tarefa, professora="OpenRouter/anthropic/claude")
    (apr / "tarefas.jsonl").write_text(json.dumps(tarefa) + "\n" + json.dumps(fechada) + "\n", encoding="utf-8")
    destino, conta = treino.montar_caderno(tmp_path, tmp_path / "caderno.jsonl")
    exs = [json.loads(l) for l in destino.read_text(encoding="utf-8").splitlines()]
    assert conta["agente"] == 1 and conta["fora"] == 1
    assert sorted(len(e["messages"]) for e in exs) == [3, 5]
    assert all(e["messages"][-1]["role"] == "assistant" for e in exs)

"""tanya --diagnostico : mostra o que está funcionando e o que falta, com a dica para arrumar."""

import json
import os
import shutil
import subprocess
import urllib.request
from pathlib import Path

PASTA = Path(__file__).resolve().parent
MODULOS = ["assistente", "microfone", "voz", "acoes", "sentidos", "aprender", "pesquisa", "nuvem", "controle",
           "visao", "avatar", "avatar_web"]


def _ok(cond: bool, texto: str, dica: str = "") -> bool:
    print(f"  {'OK ' if cond else 'XX '} {texto}" + ("" if cond or not dica else f"\n       -> {dica}"))
    return cond


def _rodar(cmd: list, tempo: int = 20) -> tuple[int, str]:
    if not shutil.which(cmd[0]):
        return 127, ""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=tempo)
        return r.returncode, (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return 124, "demorou demais"


def rodar(versao: str) -> None:
    print(f"\n=== Diagnóstico da Tanya (versão {versao}) ===\n")
    print("Arquivos:")
    faltando = [m for m in MODULOS if not (PASTA / f"{m}.py").exists()]
    _ok(not faltando, "todos os módulos instalados" if not faltando else f"faltam: {', '.join(faltando)}",
        "rode de novo o instalar-viva.sh do pacote mais novo")

    print("\nChaves:")
    _ok(bool(os.getenv("GEMINI_API_KEY", "").strip()), "GEMINI_API_KEY (cérebro, ouvido, olhos, pesquisa)",
        "echo 'export GEMINI_API_KEY=\"sua chave\"' >> ~/.bashrc && source ~/.bashrc")
    _ok(bool(os.getenv("FISH_API_KEY", "").strip()), "FISH_API_KEY (voz do Fish Audio)", "opcional")
    for nome, var in (("Groq (cérebro reserva + ouvido Whisper)", "GROQ_API_KEY"), ("Cerebras", "CEREBRAS_API_KEY"),
                      ("Mistral", "MISTRAL_API_KEY"), ("GitHub Models", "GITHUB_MODELS_TOKEN"),
                      ("NVIDIA", "NVIDIA_API_KEY"), ("OpenRouter", "OPENROUTER_API_KEY"), ("LLM7", "LLM7_API_KEY"),
                      ("Cohere", "COHERE_API_KEY"), ("Chutes", "CHUTES_API_KEY"), ("Glhf", "GLHF_API_KEY"),
                      ("Ollama Cloud", "OLLAMA_API_KEY"), ("Z AI", "ZAI_API_KEY"), ("xAI Grok", "XAI_API_KEY")):
        _ok(bool(os.getenv(var, "").strip()), f"{var} ({nome})", "opcional: mais uma IA no revezamento")

    print("\nInternet:")
    try:
        urllib.request.urlopen("https://www.google.com/generate_204", timeout=10)
        _ok(True, "internet funcionando")
    except Exception as e:
        _ok(False, f"sem internet ({e})", "ligue o Wi-Fi ou os dados")
    chave = os.getenv("GEMINI_API_KEY", "").strip()
    if chave:
        try:
            corpo = json.dumps({"contents": [{"parts": [{"text": "responda só: ok"}]}]}).encode()
            req = urllib.request.Request(
                "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent",
                corpo, {"x-goog-api-key": chave, "Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=30)
            _ok(True, "Gemini respondeu (a chave funciona)")
        except Exception as e:
            _ok(False, f"Gemini não respondeu: {str(e)[:120]}", "confira a chave em aistudio.google.com")

    print("\nProgramas:")
    for cmd, para, dica in (
            ("termux-microphone-record", "microfone", "pkg install termux-api"),
            ("termux-notification", "notificação com botões", "pkg install termux-api"),
            ("ffmpeg", "ouvido e olhos (converter som e imagem)", "pkg install ffmpeg"),
            ("mpv", "tocar a voz", "pkg install mpv"),
            ("nmap", "ferramentas de rede", "pkg install nmap"),
            ("rclone", "Google Drive", "pkg install rclone")):
        _ok(bool(shutil.which(cmd)), f"{cmd} ({para})", dica)

    print("\nPermissões:")
    cod, saida = _rodar(["termux-notification-list"], 20)
    _ok(cod == 0 and saida.startswith("["), "ler notificações (reagir a mensagens e músicas)",
        "Configurações > Notificações > Acesso a notificações > Termux (ou Termux:API) = ligado")
    cod, saida = _rodar(["termux-clipboard-get"], 10)
    _ok(cod == 0, "área de transferência")
    raiz = Path.home() / "storage" / "shared"
    _ok(raiz.exists(), "armazenamento do celular", "rode: termux-setup-storage")

    print("\nOlhos (pastas de imagens):")
    try:
        import visao
        for fonte in ("print", "zap", "camera", "download"):
            pastas = visao._pastas(fonte)
            if not pastas:
                _ok(False, f"{fonte}: pasta não encontrada",
                    "tire um print primeiro" if fonte == "print" else "o Termux não enxerga essa pasta; use prints")
                continue
            try:
                n = len(visao.imagens(fonte))
                _ok(True, f"{fonte}: {n} imagens em {pastas[0]}")
            except OSError as e:
                _ok(False, f"{fonte}: sem permissão ({e})", "use prints da tela no lugar")
    except Exception as e:
        _ok(False, f"módulo de visão com erro: {e}")

    print("\nControle do celular (app Tanya Device):")
    try:
        import dispositivo
        st = dispositivo.status()
        _ok(True, f"app conectado (versão {st.get('versao')}, nível {st.get('nivel')})")
        _ok(bool(st.get("acessibilidade")), "acessibilidade ligada", "Tanya Device > Ajustes > Acessibilidade")
        _ok(bool(st.get("notificacoes")), "notificações e mídia", "Tanya Device > Ajustes > Notificações e mídia")
        _ok(bool(st.get("gemini")), "chave do Gemini no app", "Tanya Device > Ajustes > Chave do Gemini")
    except Exception as e:
        _ok(False, f"app não respondeu: {e}", "instale o APK, abra uma vez e configure o TANYA_DEVICE_TOKEN")

    print("\nOuvido fora do Termux (app Tanya Device):")
    try:
        import microfone
        m = microfone.Microfone()
        so = m._conectar_app()
        if not os.getenv("TANYA_DEVICE_TOKEN", "").strip():
            _ok(False, "falta o token", "app Tanya Device > Ajustes > Copiar comando, cole aqui e aperte Enter")
        elif not so:
            _ok(False, "o ouvido do app não respondeu",
                "instale o APK device-v5 ou mais novo, abra o app, permita o Microfone e ligue o Ouvido em Ajustes")
        else:
            import time as _t
            dados, fim = b"", _t.time() + 1.5
            so.settimeout(2)
            while _t.time() < fim:
                try:
                    p = so.recv(4096)
                except OSError:
                    break
                if not p:
                    break
                dados += p
            so.close()
            _ok(len(dados) > 8000, f"ouvido do app funcionando (chegou {len(dados) / 32000:.1f} s de som)",
                "o app aceitou, mas não mandou som: abra o app de novo e confira a permissão de Microfone")
    except Exception as e:
        _ok(False, f"erro ao testar o ouvido: {e}")

    print("\nLer mensagens (Zap, Insta...):")
    _ok(os.getenv("ASSISTENTE_LER_MENSAGENS", "1").strip() != "0", "ler mensagens ligado", "tire ASSISTENTE_LER_MENSAGENS=0 do ~/.bashrc")
    try:
        import subprocess as _sp
        r = _sp.run(["termux-notification-list"], capture_output=True, text=True, timeout=25)
        _ok(r.stdout.strip().startswith("["), "Termux pode ler as notificações",
            "Ajustes do Android > Notificações > Acesso a notificações > ligue o Termux (ou Termux:API)")
    except Exception as e:
        _ok(False, f"não consegui ler as notificações: {e}")

    print("\nNuvem:")
    try:
        import nuvem
        _ok(nuvem.configurada(), f"Google Drive ligado ({nuvem.destino()})", "rclone config create drive drive scope=drive")
    except Exception as e:
        _ok(False, f"nuvem com erro: {e}")

    print("\nAjustes ligados/desligados:")
    for var, padrao, texto in (("ASSISTENTE_SENTIDOS", "1", "reagir ao celular"),
                               ("ASSISTENTE_VER_PRINTS", "1", "comentar prints"),
                               ("ASSISTENTE_COMENTAR_EM_VOZ", "1", "comentar em voz"),
                               ("ASSISTENTE_ESTUDOS_DIA", "3", "estudos por dia"),
                               ("ASSISTENTE_AVATAR", "1", "personagem na tela"),
                               ("ASSISTENTE_CHAMAR", "1", "só responde quando chama o nome"),
                               ("ASSISTENTE_LER_MENSAGENS", "1", "ler mensagens e dar palpite"),
                               ("ASSISTENTE_ESPERA_PALPITE", "20", "segundos esperando resposta ao palpite")):
        print(f"       {texto}: {os.getenv(var, padrao)}")
    print("\nOuvir fora do Termux (dica):")
    print("       1) Ajustes do Android > Apps > Termux > Bateria > Sem restrições")
    print("       2) Ajustes > Apps > Termux > Permissões > Microfone > Permitir só durante o uso")
    print("       3) Abra a Tanya com o Termux na tela e só depois troque de app (não feche o Termux)")
    print("\nMande um print desta tela se algo estiver com XX.\n")

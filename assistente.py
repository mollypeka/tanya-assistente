"""
Assistente de voz feminina estilo "Jarvis".

- Cérebro: Gemini (Google, grátis) se houver GEMINI_API_KEY; senão Claude (Anthropic, pago).
- Ouvido: reconhecimento de voz do Google (na nuvem).
- Voz: Microsoft Edge Neural TTS, voz feminina pt-BR (na nuvem, grátis).
- Memória: aprende fatos sobre você e guarda em memoria.json.

Uso no PC:
    python assistente.py           -> modo voz (fale o nome dela para chamar)
    python assistente.py --texto   -> modo digitado (sem microfone)

Uso no celular Android (Termux + app Termux:API):
    python assistente.py           -> aperte Enter e fale
    python assistente.py --continuo -> mãos livres (fale o nome dela para chamar)
    python assistente.py --texto   -> modo digitado
"""

import asyncio
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

# ------------------------------ CONFIGURAÇÃO ------------------------------
NOME = os.getenv("ASSISTENTE_NOME", "Tanya Degurechaff")
# palavras que a chamam (o reconhecimento de voz às vezes escreve "Tânia")
CHAMADAS = [p.strip().lower() for p in os.getenv("ASSISTENTE_CHAMADA", "tanya,tânia,tania,degurechaff").split(",")]

# Voz expressiva (OpenAI). Usada se a variável OPENAI_API_KEY existir.
VOZ_OPENAI = os.getenv("ASSISTENTE_VOZ_OPENAI", "marin")  # femininas: marin, coral, nova, shimmer, sage
VOZ_OPENAI_MODELO = os.getenv("ASSISTENTE_VOZ_MODELO", "gpt-4o-mini-tts-2025-12-15")
TOM_DE_VOZ = os.getenv("ASSISTENTE_TOM", (
    "Fale em português do Brasil, com sotaque brasileiro natural. "
    "Voz de uma garota jovem, mas com postura de oficial militar veterana: firme, seca, "
    "controlada e bem articulada, ritmo de comando. Leve sarcasmo frio nas ironias, "
    "um toque de orgulho. Nunca soe fofa nem infantil."
))
# Voz grátis (Microsoft Edge). Estilos de garota jovem: teste com  tanya --testar-voz
ESTILOS_VOZ = {
    #     voz                               tom      velocidade
    "1": ("pt-BR-ThalitaMultilingualNeural", "+20Hz", "+5%"),
    "2": ("pt-BR-ThalitaMultilingualNeural", "+40Hz", "+8%"),
    "3": ("pt-BR-FranciscaNeural", "+35Hz", "+5%"),
    "4": ("pt-BR-FranciscaNeural", "+60Hz", "+10%"),
    "5": ("pt-BR-ThalitaMultilingualNeural", "+60Hz", "+12%"),
}
ESTILO_VOZ = os.getenv("ASSISTENTE_ESTILO_VOZ", "2")
# Estilo "6" = voz Dora (Kokoro, código aberto, roda no aparelho). Instale com instalar-dora.sh
USAR_DORA = ESTILO_VOZ == "6"
DORA_VELOCIDADE = float(os.getenv("ASSISTENTE_DORA_VELOCIDADE", "1.05"))
VOZ, TOM_HZ, VELOCIDADE = ESTILOS_VOZ.get(ESTILO_VOZ, ESTILOS_VOZ["2"])
VOZ = os.getenv("ASSISTENTE_VOZ", VOZ)
MODELO = os.getenv("ASSISTENTE_MODELO", "claude-opus-5-5")
SEGUNDOS_CONVERSA = 40      # depois de chamar, ela escuta sem precisar do nome por X segundos
MAX_MENSAGENS = 60          # depois disso a conversa recomeça (a memória permanente continua)

NO_CELULAR = "com.termux" in os.environ.get("PREFIX", "")  # rodando no Termux (Android)

PASTA = Path(__file__).resolve().parent
ARQ_MEMORIA = PASTA / "memoria.json"
ARQ_PERSONALIDADE = PASTA / "personalidade.txt"  # edite este arquivo para mudar o jeito dela
DORA_PASTA = PASTA / "dora"


# ------------------------------ MEMÓRIA ------------------------------
def carregar_memoria() -> list[str]:
    if ARQ_MEMORIA.exists():
        try:
            return json.loads(ARQ_MEMORIA.read_text(encoding="utf-8")).get("fatos", [])
        except (json.JSONDecodeError, OSError):
            return []
    return []


def salvar_memoria(fatos: list[str]) -> None:
    ARQ_MEMORIA.write_text(
        json.dumps({"fatos": fatos}, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def aprender(novos: list[str]) -> None:
    fatos = carregar_memoria()
    for f in novos:
        f = f.strip()
        if f and f not in fatos:
            fatos.append(f)
            print(f"  [memória] aprendi: {f}")
    salvar_memoria(fatos)


# ------------------------------ CÉREBRO ------------------------------
# Grátis: Gemini (Google), se a variável GEMINI_API_KEY existir.
# Pago: Claude (Anthropic), se não houver chave do Gemini.
GEMINI_MODELOS = [os.getenv("ASSISTENTE_GEMINI_MODELO", "gemini-4-hydrogen"), "gemini-3.5-flash-lite"]


def usa_gemini() -> bool:
    return bool(os.getenv("GEMINI_API_KEY", "").strip())


_client = None


def cliente_claude():
    global _client
    if _client is None:
        import anthropic

        _client = anthropic.Anthropic()  # usa ANTHROPIC_API_KEY ou o login do `ant auth login`
    return _client


historico: list = []
sistema_atual = ""


def montar_sistema() -> str:
    fatos = carregar_memoria()
    lista = "\n".join(f"- {f}" for f in fatos) or "(ainda não sei nada sobre o usuário)"
    hoje = datetime.date.today().strftime("%d/%m/%Y")
    personalidade = ARQ_PERSONALIDADE.read_text(encoding="utf-8").strip() if ARQ_PERSONALIDADE.exists() else ""
    if usa_gemini():
        pesquisa = "- Você não tem acesso à internet: para notícias, preços e clima de hoje, avise que não consegue ver informação em tempo real."
    else:
        pesquisa = "- Use a pesquisa na internet quando a pergunta depender de informação atual (notícias, preços, clima, resultados)."
    return f"""Você é {NOME}, uma assistente pessoal de voz, feminina, inteligente e espirituosa.
Fale sempre em português do Brasil. Hoje é {hoje}.

{personalidade}

Suas respostas serão FALADAS em voz alta, então:
- Seja breve e natural, como numa conversa (1 a 4 frases, a menos que peçam detalhes).
- Não use markdown, listas, asteriscos, emojis nem links.
{pesquisa}

O que você já sabe sobre o usuário (memória de longo prazo):
{lista}

Aprendizado: quando o usuário revelar algo duradouro sobre ele (nome, gostos, rotina, projetos, pessoas importantes, preferências de como você deve agir), escreva no fim da resposta uma tag por fato, assim:
<lembrar>O usuário se chama Pedro</lembrar>
Não repita fatos que já estão na memória. Essas tags não são lidas em voz alta."""


def nova_conversa() -> None:
    global historico, sistema_atual
    historico = []
    sistema_atual = montar_sistema()  # memória entra no começo de cada conversa


def pensar(fala: str) -> str:
    if not historico or len(historico) > MAX_MENSAGENS:
        nova_conversa()
    texto = pensar_gemini(fala) if usa_gemini() else pensar_claude(fala)
    novos = re.findall(r"<lembrar>(.*?)</lembrar>", texto, flags=re.S)
    if novos:
        aprender(novos)
    texto = re.sub(r"<lembrar>.*?</lembrar>", "", texto, flags=re.S)
    return limpar_para_fala(texto)


def pensar_gemini(fala: str) -> str:
    import httpx

    chave = os.getenv("GEMINI_API_KEY", "").strip()
    passo = {"type": "user_input", "content": [{"type": "text", "text": fala}]}
    r = None
    for modelo in dict.fromkeys(GEMINI_MODELOS):
        try:
            r = httpx.post(
                "https://generativelanguage.googleapis.com/v1beta/interactions",
                headers={"x-goog-api-key": chave, "Api-Revision": "2026-05-20"},
                json={
                    "model": modelo,
                    "store": False,  # a conversa fica só no seu aparelho
                    "system_instruction": sistema_atual,
                    "input": historico + [passo],
                },
                timeout=90,
            )
        except httpx.HTTPError as e:
            print(f"  [erro de conexão] {e}")
            return "Estou sem conexão com a internet."
        if r.status_code == 200:
            if modelo != GEMINI_MODELOS[0]:  # fica com o modelo que funcionou
                GEMINI_MODELOS.remove(modelo)
                GEMINI_MODELOS.insert(0, modelo)
            break
        print(f"  [erro do Gemini] {r.status_code} ({modelo}): {r.text[:300]}")
        if r.status_code not in (404, 429, 500, 503):
            break  # chave errada etc.: trocar de modelo não ajuda

    if r is None or r.status_code != 200:
        codigo = r.status_code if r is not None else 0
        if codigo == 429:
            return "Atingi o limite grátis do Google por agora, Comandante. Tente mais tarde."
        if codigo in (400, 401, 403) and ("key" in r.text.lower() or "chave" in r.text.lower() or codigo != 400):
            print("  [chave] A chave do Gemini foi recusada. Crie outra em aistudio.google.com"
                  " (Get API key) e confira se não ficou 'sua-chave' ou espaços.")
            return "Não consegui entrar no meu cérebro. A chave do Google foi recusada."
        return "Tive um problema no servidor. Tenta de novo."

    passos = r.json().get("steps", [])
    textos = [
        c.get("text", "")
        for s in passos if s.get("type") == "model_output"
        for c in s.get("content", []) if c.get("type") == "text"
    ]
    if not textos:
        print(f"  [Gemini sem resposta] status={r.json().get('status')}")
        return "Não consegui formular uma resposta. Tenta de novo."
    historico.append(passo)
    historico.extend(passos)  # devolve os passos sem mexer, como a documentação pede
    return "".join(textos)


def pensar_claude(fala: str) -> str:
    import anthropic

    client = cliente_claude()
    historico.append({"role": "user", "content": fala})
    textos: list[str] = []
    try:
        for _ in range(5):  # pause_turn: a pesquisa pode pedir para continuar
            resp = client.beta.messages.create(
                model=MODELO,
                max_tokens=4000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",  # se o modelo recusar, outro modelo tenta
                output_config={"effort": "low"},  # rápido, bom para conversa por voz
                system=sistema_atual,
                tools=[{"type": "web_search_20260209", "name": "web_search", "max_uses": 3}],
                messages=historico,
            )
            historico.append({"role": "assistant", "content": resp.content})
            textos += [b.text for b in resp.content if b.type == "text"]
            if resp.stop_reason != "pause_turn":
                break
    except anthropic.AuthenticationError as e:
        historico.pop()
        print(f"  [erro de login no cérebro] {e.message}")
        verificar_chave()
        return "Não consegui entrar no meu cérebro. A chave da Anthropic foi recusada."
    except anthropic.RateLimitError:
        historico.pop()
        return "Estou recebendo pedidos demais agora. Tenta de novo em um minutinho."
    except anthropic.APIConnectionError:
        historico.pop()
        return "Estou sem conexão com a internet."
    except anthropic.APIStatusError as e:
        historico.pop()
        print(f"  [erro da API] {e.status_code}: {e.message}")
        if "credit" in str(e.message).lower():
            print("  [dica] adicione créditos em console.anthropic.com > Billing (é separado do plano do claude.ai).")
            return "Meu cérebro está sem créditos, Comandante. Adicione saldo no Console da Anthropic."
        return "Tive um problema no servidor. Tenta de novo."
    except Exception as e:  # ex.: nenhuma chave configurada
        historico.pop()
        print(f"  [erro] {e}")
        verificar_chave()
        return "Não consegui entrar no meu cérebro. Veja a mensagem na tela."

    if resp.stop_reason == "refusal":
        nova_conversa()
        return "Desculpa, com isso eu não posso ajudar."

    return "".join(textos)


def verificar_chave() -> None:
    """Mostra o que há de errado com a chave da Anthropic, sem revelar a chave."""
    chave = os.getenv("ANTHROPIC_API_KEY", "")
    if not chave:
        print("  [chave] ANTHROPIC_API_KEY não está definida neste terminal."
              " No celular: rode  source ~/.bashrc  (ou feche e abra o Termux).")
    elif "sua-chave" in chave:
        print("  [chave] Você deixou o texto de exemplo 'sua-chave-anthropic'. Troque pela chave de verdade.")
    elif chave != chave.strip() or " " in chave:
        print("  [chave] A chave tem espaços. Copie de novo, sem espaços antes ou depois.")
    elif not chave.startswith("sk-ant-"):
        print(f"  [chave] A chave deveria começar com 'sk-ant-', mas começa com '{chave[:6]}'."
              " Crie uma em console.anthropic.com > API Keys.")
    else:
        print(f"  [chave] Formato ok (sk-ant-...{chave[-4:]}, {len(chave)} caracteres)."
              " Se foi recusada, ela pode ter sido apagada no Console: crie uma nova.")


def limpar_para_fala(texto: str) -> str:
    texto = re.sub(r"https?://\S+", "", texto)
    texto = re.sub(r"[*#_`>|]", "", texto)
    return re.sub(r"\s+", " ", texto).strip()


# ------------------------------ VOZ (FALAR) ------------------------------
_mixer_pronto = False


def falar(texto: str) -> None:
    print(f"{NOME}: {texto}")
    if not texto:
        return
    if NO_CELULAR:
        falar_celular(texto)
    else:
        falar_pc(texto)


_aviso_openai = False

# --- Voz Dora (Kokoro) ---
# A biblioteca kokoro-onnx pede dois pacotes que não existem para Android
# (espeakng_loader e phonemizer). Aqui criamos versões mínimas que usam o
# programa espeak-ng do Termux. Só são usadas se os pacotes reais não existirem.
_COMPAT = {
    "espeakng_loader.py": (
        "import os\n"
        "P = os.environ.get('PREFIX', '/usr')\n"
        "def get_library_path():\n"
        "    lib = os.path.join(P, 'lib', 'libespeak-ng.so')\n"
        "    return lib if os.path.exists(lib) else 'libc.so'\n"
        "def get_data_path():\n"
        "    return os.path.join(P, 'share', 'espeak-ng-data')\n"
    ),
    "phonemizer/__init__.py": (
        "import re, shutil, subprocess\n"
        "_BIN = shutil.which('espeak-ng') or shutil.which('espeak') or 'espeak-ng'\n"
        "def _ipa(trecho, lang):\n"
        "    r = subprocess.run([_BIN, '-q', '--ipa', '-v', lang, trecho], capture_output=True, text=True)\n"
        "    return ' '.join(r.stdout.replace('_', ' ').split())\n"
        "def phonemize(text, language='pt-br', preserve_punctuation=True, with_stress=True, **kw):\n"
        "    saida = ''\n"
        "    for parte in re.split(r'([.,!?;:])', text):\n"
        "        if not parte.strip():\n"
        "            continue\n"
        "        if parte in '.,!?;:':\n"
        "            saida += parte\n"
        "        else:\n"
        "            saida += (' ' if saida else '') + _ipa(parte.strip(), language)\n"
        "    return saida\n"
    ),
    "phonemizer/backend/__init__.py": "",
    "phonemizer/backend/espeak/__init__.py": "",
    "phonemizer/backend/espeak/wrapper.py": (
        "class EspeakWrapper:\n"
        "    @staticmethod\n"
        "    def set_data_path(p):\n"
        "        pass\n"
        "    @staticmethod\n"
        "    def set_library(p):\n"
        "        pass\n"
    ),
}
_kokoro = None
_kokoro_falhou = False


def carregar_dora():
    global _kokoro, _kokoro_falhou
    if _kokoro is not None or _kokoro_falhou:
        return _kokoro
    modelo, vozes = DORA_PASTA / "kokoro-v1.0.onnx", DORA_PASTA / "voices-v1.0.bin"
    if not (modelo.exists() and vozes.exists()):
        print("  [voz Dora] arquivos não encontrados. Rode: bash ~/tanya-assistente/instalar-dora.sh")
        _kokoro_falhou = True
        return None
    try:
        compat = DORA_PASTA / "compat"
        for nome, codigo in _COMPAT.items():
            destino = compat / nome
            destino.parent.mkdir(parents=True, exist_ok=True)
            if not destino.exists() or destino.read_text(encoding="utf-8") != codigo:
                destino.write_text(codigo, encoding="utf-8")
        sys.path.append(str(compat))  # no fim: pacotes reais, se existirem, têm prioridade

        from kokoro_onnx import Kokoro

        print("  [voz Dora] carregando (alguns segundos na primeira vez)...")
        _kokoro = Kokoro(str(modelo), str(vozes))
    except Exception as e:
        print(f"  [voz Dora indisponível, usando outra voz] {e}")
        _kokoro_falhou = True
    return _kokoro


def gerar_dora(texto: str, arq: Path) -> bool:
    global _kokoro_falhou
    k = carregar_dora()
    if k is None:
        return False
    try:
        import wave

        import numpy as np

        amostras, taxa = k.create(texto, voice="pf_dora", speed=DORA_VELOCIDADE, lang="pt-br")
        dados = (np.clip(amostras, -1.0, 1.0) * 32767).astype(np.int16)
        with wave.open(str(arq), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(taxa)
            w.writeframes(dados.tobytes())
        return True
    except Exception as e:
        print(f"  [voz Dora falhou, usando outra voz] {e}")
        _kokoro_falhou = True
        return False


def gerar_audio(texto: str, base: Path) -> Path | None:
    """Gera o arquivo de som da fala e devolve o caminho (ou None se nenhuma voz funcionar).
    Ordem: Dora (se estilo 6) > OpenAI (se houver chave) > Microsoft Edge."""
    global _aviso_openai
    if USAR_DORA and not _kokoro_falhou:
        wav = base.with_suffix(".wav")
        if gerar_dora(texto, wav):
            return wav
    arq = base.with_suffix(".mp3")
    chave = os.getenv("OPENAI_API_KEY", "").strip()
    if chave and not _aviso_openai:
        try:
            import httpx  # já vem junto com o pacote anthropic

            # tenta o modelo escolhido; se ele não existir, tenta os de reserva
            modelos = [VOZ_OPENAI_MODELO, "gpt-4o-mini-tts", "tts-1"]
            erro = ""
            for modelo in dict.fromkeys(modelos):
                corpo = {"model": modelo, "voice": VOZ_OPENAI, "input": texto[:4000],
                         "response_format": "mp3"}
                if modelo.startswith("tts-1"):
                    corpo["voice"] = "nova"  # tts-1 não tem marin nem aceita instruções
                else:
                    corpo["instructions"] = TOM_DE_VOZ
                r = httpx.post(
                    "https://api.openai.com/v1/audio/speech",
                    headers={"Authorization": f"Bearer {chave}"},
                    json=corpo,
                    timeout=60,
                )
                if r.status_code == 200:
                    arq.write_bytes(r.content)
                    return arq
                erro = f"{r.status_code} ({modelo}): {r.text[:300]}"
                if r.status_code in (401, 403, 429):
                    break  # chave errada, sem permissão ou sem crédito: trocar de modelo não ajuda
            raise RuntimeError(erro)
        except Exception as e:
            print(f"  [voz OpenAI falhou, usando a Francisca] {e}")
            if "401" in str(e) or "429" in str(e):
                print("  [dica] 401 = chave errada. 429 'insufficient_quota' = conta OpenAI sem crédito"
                      " (adicione saldo em platform.openai.com > Billing).")
            _aviso_openai = True  # não tenta de novo nesta sessão, para não atrasar a fala
    try:
        import edge_tts

        asyncio.run(
            edge_tts.Communicate(texto, VOZ, rate=VELOCIDADE, pitch=TOM_HZ).save(str(arq))
        )
        return arq
    except Exception as e:
        print(f"  [voz Francisca indisponível] {e}")
        return None


def falar_celular(texto: str) -> None:
    # Dora, OpenAI ou Francisca se o mpv estiver instalado; senão, a voz do Android.
    base = Path(tempfile.gettempdir()) / "assistente_fala"
    arq = gerar_audio(texto, base) if shutil.which("mpv") else None
    if arq:
        subprocess.run(["mpv", "--no-video", "--really-quiet", str(arq)])
        arq.unlink(missing_ok=True)
        return
    # voz do Android, mais aguda para soar jovem
    subprocess.run(["termux-tts-speak", "-l", "pt", "-n", "BR", "-p", "1.4", "-r", "1.1", texto])


def falar_pc(texto: str) -> None:
    global _mixer_pronto
    import pygame

    if not _mixer_pronto:
        pygame.mixer.init()
        _mixer_pronto = True

    base = Path(tempfile.gettempdir()) / f"assistente_{int(time.time() * 1000)}"
    arq = None
    try:
        arq = gerar_audio(texto, base)
        if not arq:
            return
        pygame.mixer.music.load(str(arq))
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy():
            time.sleep(0.05)
        pygame.mixer.music.unload()
    except Exception as e:  # sem internet ou sem áudio: pelo menos o texto aparece
        print(f"  [voz indisponível] {e}")
    finally:
        if arq:
            arq.unlink(missing_ok=True)


# ------------------------------ OUVIDO (ESCUTAR) ------------------------------
_rec = None
_mic = None


def ouvir() -> str:
    if NO_CELULAR:
        # Usa o reconhecimento de voz do próprio Android (app Termux:API).
        try:
            r = subprocess.run(
                ["termux-speech-to-text"], capture_output=True, text=True, timeout=30
            )
        except subprocess.TimeoutExpired:
            return ""
        linhas = [l.strip() for l in r.stdout.splitlines() if l.strip()]
        return linhas[-1] if linhas else ""
    return ouvir_pc()


def ouvir_pc() -> str:
    global _rec, _mic
    import speech_recognition as sr

    if _rec is None:
        _rec, _mic = sr.Recognizer(), sr.Microphone()
        _rec.pause_threshold = 0.8
        with _mic as fonte:
            print("  [calibrando o microfone, fique em silêncio...]")
            _rec.adjust_for_ambient_noise(fonte, duration=1)

    with _mic as fonte:
        try:
            audio = _rec.listen(fonte, timeout=10, phrase_time_limit=20)
        except sr.WaitTimeoutError:
            return ""
    try:
        return _rec.recognize_google(audio, language="pt-BR")
    except sr.UnknownValueError:
        return ""
    except sr.RequestError as e:
        print(f"  [reconhecimento de voz indisponível] {e}")
        return ""


# ------------------------------ LOOP PRINCIPAL ------------------------------
DESPEDIDAS = ("desligar", "pode desligar", "tchau", "até logo", "encerrar")


def testar_voz() -> None:
    """Toca todos os estilos de voz para você escolher o seu."""
    global VOZ, TOM_HZ, VELOCIDADE, USAR_DORA
    frase = "Major Tanya Degurechaff se apresentando, Comandante. Missão cumprida."
    if (DORA_PASTA / "kokoro-v1.0.onnx").exists():
        USAR_DORA = True
        print("\n--- Estilo 6: voz Dora (Kokoro, roda no aparelho)")
        falar(f"Estilo 6. {frase}")
        USAR_DORA = False
        time.sleep(0.5)
    for n, (voz, tom, vel) in ESTILOS_VOZ.items():
        VOZ, TOM_HZ, VELOCIDADE = voz, tom, vel
        print(f"\n--- Estilo {n}: {voz}, tom {tom}, velocidade {vel}")
        falar(f"Estilo {n}. {frase}")
        time.sleep(0.5)
    print("\nGostou de algum? Salve o número escolhido (exemplo com o estilo 3):")
    print("  sed -i '/ASSISTENTE_ESTILO_VOZ/d' ~/.bashrc && echo 'export ASSISTENTE_ESTILO_VOZ=\"3\"' >> ~/.bashrc && source ~/.bashrc")


def main() -> None:
    if "--testar-voz" in sys.argv:
        testar_voz()
        return
    modo_texto = "--texto" in sys.argv
    apertar_enter = NO_CELULAR and "--continuo" not in sys.argv and not modo_texto
    if usa_gemini():
        print(f"  [cérebro] Gemini (grátis), modelo {GEMINI_MODELOS[0]}")
        if "sua-chave" in os.getenv("GEMINI_API_KEY", ""):
            print("  [chave] Você deixou o texto de exemplo 'sua-chave'. Troque pela chave de verdade.")
    else:
        print(f"  [cérebro] Claude (pago), modelo {MODELO}")
        chave = os.getenv("ANTHROPIC_API_KEY", "")
        if NO_CELULAR and (not chave or "sua-chave" in chave or not chave.strip().startswith("sk-ant-")):
            verificar_chave()
            print("  [dica] Para usar grátis, configure GEMINI_API_KEY (veja o CELULAR.md).")
    nova_conversa()
    if modo_texto:
        falar(f"Major {NOME} se apresentando, Comandante. Aguardo ordens por escrito.")
    elif apertar_enter:
        falar(f"Major {NOME} se apresentando, Comandante. Aperte Enter e dê a ordem.")
    else:
        falar(f"Major {NOME} se apresentando, Comandante. Chame Tanya e dê a ordem.")

    ativa_ate = 0.0
    while True:
        try:
            if modo_texto:
                fala = input("Você: ").strip()
            else:
                if apertar_enter:
                    input("[Enter para falar] ")
                fala = ouvir()
        except (EOFError, KeyboardInterrupt):
            break
        if not fala:
            continue
        if not modo_texto:
            print(f"Você: {fala}")

        baixa = fala.lower()
        if not modo_texto and not apertar_enter:
            chamou = any(p in baixa for p in CHAMADAS)
            if not chamou and time.time() > ativa_ate:
                continue  # não falaram com ela
            if chamou:
                resto = fala
                for p in CHAMADAS + ["major", "majora"]:
                    resto = re.sub(re.escape(p), "", resto, flags=re.I)
                resto = resto.strip(" ,.!?")
                if not resto:
                    falar("Às ordens, Comandante.")
                    ativa_ate = time.time() + SEGUNDOS_CONVERSA
                    continue

        if len(baixa) < 40 and any(p in baixa for p in DESPEDIDAS):
            falar("Entendido. Encerrando operações. Dispensada, Comandante.")
            break
        if "esqueça tudo" in baixa or "apague sua memória" in baixa:
            salvar_memoria([])
            nova_conversa()
            falar("Pronto, apaguei tudo o que eu sabia sobre você.")
            continue

        falar(pensar(fala))
        ativa_ate = time.time() + SEGUNDOS_CONVERSA


if __name__ == "__main__":
    main()

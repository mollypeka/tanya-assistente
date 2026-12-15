# tanya-assistente

## Tanya com cérebro próprio (padrão no PC)

A Tanya pensa só com o cérebro dela, um modelo aberto rodando no Ollama deste computador.
Nenhuma IA de fora (Gemini, OpenRouter, Claude) responde por ela.

| Parte | O que usa | Precisa de internet? |
| --- | --- | --- |
| Cérebro | Ollama, modelo `tanya` (muda com `TANYA_MODELO`) | Não |
| Ouvido | Whisper (`faster-whisper`), na placa de vídeo se houver | Não (o modelo é baixado só na primeira vez) |
| Voz | Fish Audio com `TANYA_VOZ_FISH=1`; senão a Dora (Kokoro), que roda no PC | Fish: sim. Dora: não |

Abrir: `Falar-com-a-Tanya.cmd` (voz Fish) ou `Falar-com-a-Tanya.cmd dora` (tudo offline).
Digitando: `Falar-com-a-Tanya.cmd dora --texto`.

Instalar as peças, uma vez:

```
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

A voz Dora fica em `dora/` (`kokoro-v1.0.onnx` e `voices-v1.0.bin`, das versões de
[kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx/releases)).

Variáveis:

- `TANYA_MODELO`: modelo do Ollama (padrão `tanya`).
- `TANYA_LOCAL_URL`: endereço do Ollama (padrão `http://127.0.0.1:11434`; fora deste PC, só https).
- `TANYA_OUVIDO_MODELO`: modelo do Whisper (padrão `large-v3-turbo`; sem placa de vídeo usa o `small`).
- `TANYA_VOZ_FISH=1`: fala com a voz da Fish Audio; a Fish só lê o texto que a Tanya escreveu.
- `TANYA_NUVEM=1`: volta para o modo antigo, com as IAs e vozes da nuvem.

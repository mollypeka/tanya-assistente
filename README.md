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
- `TANYA_INTERNET=0`: ela fica 100% offline (sem pesquisa e sem estudar na internet).

### O que ela faz além de conversar

| Capacidade | Como | Arquivo |
| --- | --- | --- |
| Pesquisar na internet | sozinha, quando precisa de algo atual; offline ela avisa | `assistente.py` |
| Ler arquivos e aprender | jogue PDF, .txt, .docx, .csv ou código na pasta `Para ler`, ou diga "lê o arquivo X". Fica em `Biblioteca/` do cofre | `capacidades.py` |
| Mexer no PC | "roda o comando X". Liberdade (`TANYA_LIBERDADE`): `cuidado` (padrão) faz sozinha o que é seguro e o que fica na pasta `Oficina` dela, e pergunta antes de apagar ou mudar coisas suas, fechar programas, mexer em serviços, registro ou git; `total` não pergunta; `perguntar` pergunta tudo. Comandos que apagam disco ou mexem em segurança ela nunca roda. Tudo fica anotado em `Ações.md` | `capacidades.py` |
| Pacotes e atualização | "instala o pacote X", "se atualiza" (puxa o código novo e os pacotes) | `capacidades.py` |
| Skills | "instala a skill <link>" (GitHub, .md, .zip) ou cria sozinha com `<skill>` | `skills.py` |
| Aprender sozinha | estuda na Wikipédia e nas notícias algumas vezes por dia; guarda palavras, gostos e interesses | `aprender.py` |
| Moldar a personalidade | anota como foi mudando em `Personalidade.md` (vale mais que o texto original) | `aprender.py` |
| Decidir e contar | anota as decisões em `Decisões.md` e conta as novidades em `Recados.md` na próxima conversa | `capacidades.py` |
| Melhorar o próprio código | "melhora você pra ...": mostra a mudança e só aplica com o seu sim. Desfazer: `--desfazer` | `autoaperfeicoar.py` |
| Professoras | IAs abertas e grátis (gpt-oss, Qwen, DeepSeek, GLM) dão nota e corrigem as respostas dela em segundo plano. Nunca respondem por ela | `professoras.py` |

Pelo terminal: `python assistente.py --ler arquivo.pdf`, `--skill <link>`, `--skills`, `--remover-skill X`,
`--estudar tema`, `--melhorar "pedido"`, `--desfazer`, `--atualizar`, `--corrigir`.

Professoras: cada uma entra se a chave existir (`CEREBRAS_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`,
`NVIDIA_API_KEY`, `CHUTES_API_KEY`, `SILICONFLOW_API_KEY`, `MODELSCOPE_API_KEY`, `ZAI_API_KEY`, `LLM7_API_KEY`,
`OLLAMA_API_KEY`). Só modelos de licença aberta, que permitem treinar com o que escrevem.
`TANYA_PROFESSORAS=0` desliga; `TANYA_CORRECOES_DIA` (padrão 40) e `ASSISTENTE_ESTUDOS_DIA` (padrão 3) limitam o uso.

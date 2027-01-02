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
| Texto grande e respostas fundas | lê texto grande colado (a memória de trabalho cresce sozinha até ~24 mil tokens). Na voz usa o `tanya:4b` (`TANYA_MODELO_VOZ`), que cabe em placa de 8 GB e, no modo texto ou em pergunta complexa, responde completa, passo a passo; na voz fica curta e rápida. Raciocínio escondido opcional com `TANYA_RACIOCINIO=1` (vale a pena no cérebro grande do servidor) | `assistente.py` |
| Ler arquivos e aprender | jogue PDF, .txt, .docx, .csv ou código na pasta `Para ler`, ou diga "lê o arquivo X". Fica em `Biblioteca/` do cofre | `capacidades.py` |
| Mexer no PC | "roda o comando X". Liberdade (`TANYA_LIBERDADE`): `cuidado` (padrão) faz sozinha o que é seguro e o que fica na pasta `Oficina` dela, e pergunta antes de apagar ou mudar coisas suas, fechar programas, mexer em serviços, registro ou git; `total` não pergunta; `perguntar` pergunta tudo. Comandos que apagam disco ou mexem em segurança ela nunca roda. Tudo fica anotado em `Ações.md` | `capacidades.py` |
| Terminal de segurança | a língua dela: `varrer <alvo>`, `sub <domínio>`, `bug <alvo>`, `osint <e-mail/nome>`, `shodan <busca>`, `senha <hashes>`, `linux <cmd>`, `win <cmd>`. Roda o arsenal (nmap, hashcat, Wireshark, Burp, sqlmap, OSINT, bughunter) no Kali (WSL2). Só em alvos autorizados | `terminal.py` |
| Pacotes e atualização | "instala o pacote X", "se atualiza" (puxa o código novo e os pacotes) | `capacidades.py` |
| Skills | "instala a skill <link>" (GitHub, .md, .zip) ou cria sozinha com `<skill>` | `skills.py` |
| Aprender sozinha | estuda na Wikipédia e nas notícias algumas vezes por dia; guarda palavras, gostos e interesses | `aprender.py` |
| Moldar a personalidade | anota como foi mudando em `Personalidade.md` (vale mais que o texto original) | `aprender.py` |
| Decidir e contar | anota as decisões em `Decisões.md` e conta as novidades em `Recados.md` na próxima conversa | `capacidades.py` |
| Melhorar o próprio código | "melhora você pra ...": mostra a mudança e só aplica com o seu sim. Desfazer: `--desfazer` | `autoaperfeicoar.py` |
| Agente de vários passos | depois de agir ela VÊ o resultado e faz o próximo passo sozinha, até terminar (no máx. `TANYA_PASSOS`, padrão 4). Não repete a mesma ação e cada passo segue as regras de liberdade | `assistente.py` |
| Fábrica de aulas | `python fabrica_aulas.py --fundo 20 --agente 10`: professoras de licença aberta criam aulas de respostas aprofundadas e de tarefas no terminal que RODAM de verdade (só leitura, numa pasta de aula). O `treino.py --caderno` junta tudo, um exemplo por passo | `fabrica_aulas.py` |
| Voz reserva rápida | se a Fish demorar mais de 10 s (`FISH_ESPERA`), a reserva (Dora) fala e ela tenta a voz principal de novo depois de 3 minutos | `voz.py` |
| Ligar e desligar a voz | diga ou digite `desliga a voz` / `liga a voz` | `assistente.py` |
| Cérebro Kimi (opcional) | `Tanya-com-Kimi.cmd`: responde com o Kimi K3.1 Pro no servidor de testes da NVIDIA (chave `NVIDIA_API_KEY`). O que você escreve sai do PC; as notas pessoais não vão. Sem resposta, usa o cérebro local | `assistente.py` |
| Janela da Tânia | `Abrir-Tanya.cmd`: conversa com microfone e anexos, 30 rostos, editor colorido, terminal, automações e medidores | `interface/` |
| Motor próprio | o cérebro dela roda direto no llama.cpp (MIT), sem o Ollama: `python motor.py --instalar` | `motor.py` |
| Servidor próprio da Tanya Pro | com `TANYA_PRO_URL`, ela pensa num servidor seu, com a memória inteira; `cerebro_pro.py` leva memória e aulas para o Drive no backup | `assistente.py`, `cerebro_pro.py` |
| Aprender com você | "lembra que ..." guarda um fato; "o certo é ..." corrige a última resposta (vale mais no treino). Para digitar: `Escrever-para-a-Tanya.cmd`. A janela do app do Ollama NÃO tem as memórias dela | `assistente.py` |
| Prova (medir se melhorou) | `python prova.py tanya:4b tanya:4b-v2`: 18 perguntas que se conferem sozinhas (raciocínio, programação com código executado, segurança, agente, conversa). Notas em `Treino/provas/` | `prova.py` |
| Professoras | IAs abertas e grátis (gpt-oss, Qwen, DeepSeek, GLM) dão nota e corrigem as respostas dela em segundo plano. Nunca respondem por ela | `professoras.py` |

Pelo terminal: `python assistente.py --ler arquivo.pdf`, `--skill <link>`, `--skills`, `--remover-skill X`,
`--estudar tema`, `--melhorar "pedido"`, `--desfazer`, `--atualizar`, `--corrigir`.

### O terminal de segurança dela (Kali no WSL2)

A Tanya tem um terminal próprio, com uma língua curta que só ela fala, e uma ponte entre dois mundos: o
Windows roda um Linux de verdade por baixo (WSL2 + Kali), então o arsenal roda nativo, sem recompilar nada.
Ela decide sozinha se o comando é do lado Linux (Kali) ou do Windows.

- **Arsenal (no Kali):** nmap, hashcat, tshark/Wireshark, Burp Suite, sqlmap, nikto, whatweb, wpscan, amass,
  theHarvester, recon-ng, spiderfoot, ffuf, gobuster, e o bughunter (subfinder, httpx, nuclei, katana,
  feroxbuster, dalfox). OSINT e Shodan inclusos. No Windows: Burp Suite e Wireshark.
- **A língua dela:** `varrer <alvo>` (nmap), `portas`, `web`, `sub` (subdomínios), `dir`, `nuclei`, `sqli`,
  `bug <domínio>` (a corrente do bughunter), `osint <e-mail/domínio/usuário>`, `shodan <busca>`,
  `senha <hashes> <wordlist>` (hashcat), `rede` (tshark), `linux <cmd cru>`, `win <cmd cru>`. Diga
  `ferramentas` para ver tudo. Na mão: `python terminal.py "varrer 127.0.0.1"`.
- **Instalar o ambiente:** `wsl --install -d kali-linux` e depois rodar `pentest/provisao-kali.sh` dentro do
  Kali (como root). A Shodan precisa da chave uma vez: `python terminal.py "linux shodan init <chave>"`.
- **Segurança:** são ferramentas de teste ofensivo. Só use em alvos seus ou com autorização por escrito.
  A Tanya pergunta antes de mirar um alvo de fora (a não ser com `TANYA_LIBERDADE=total`), nunca roda os
  comandos da lista PERIGOSOS, e anota tudo em `Ações.md`. `TANYA_KALI` muda o nome da distro do WSL.

### Backup diário

`backup-diario.ps1` (tarefa agendada, todo dia às 22h) manda o código para o GitHub, a mente para o repositório
privado e, para o Google Drive (pasta `Tanya-Backup`), **só o que é insubstituível e pequeno**: o projeto inteiro
(treino incluso) e a lista das imagens do Docker. O histórico do que mudou em cada dia fica 30 dias em `antigos/`.

O que é **grande e refazível fica de fora** — o Drive grátis é só 15 GB. Não precisa de backup: o cérebro (modelos
do Ollama) e o ouvido (Whisper) se baixam de novo, e o arsenal do terminal se remonta com `pentest/provisao-kali.sh`.
Para incluir esses gigantes mesmo assim (`cerebro-ollama/`, `ouvido-whisper/`, `wsl-kali/`), rode com `TANYA_BACKUP_PESADO=1`.

Professoras: cada uma entra se a chave existir (`CEREBRAS_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`,
`NVIDIA_API_KEY`, `CHUTES_API_KEY`, `SILICONFLOW_API_KEY`, `MODELSCOPE_API_KEY`, `ZAI_API_KEY`, `LLM7_API_KEY`,
`OLLAMA_API_KEY`). Só modelos de licença aberta, que permitem treinar com o que escrevem.
`TANYA_PROFESSORAS=0` desliga; `TANYA_CORRECOES_DIA` (padrão 40) e `ASSISTENTE_ESTUDOS_DIA` (padrão 3) limitam o uso.

# O cérebro grande da Tanya (servidor alugado)

Para a Tanya "bater de frente" com as grandes, o que mais pesa é o tamanho do cérebro, e isso depende da
placa de vídeo. Os 8 GB do PC só rodam modelos pequenos. Uma placa grande alugada por hora roda um cérebro
aberto grande, que chega perto da fronteira — e você só paga quando usa.

O código da Tanya **já aceita um cérebro remoto**: ela pensa onde `TANYA_LOCAL_URL` apontar, e só aceita
endereço local (`127.0.0.1`) ou `https`. O túnel SSH faz o servidor virar "localhost" no seu PC — seguro e
sem precisar configurar HTTPS. Os scripts aqui deixam isso pronto.

## 1. Onde alugar (GPU por hora)

Preços de dez/2026, indicativos (confira no site antes — variam por dia e por host):

| Serviço | Jeito | Preço aprox. |
| --- | --- | --- |
| **Vast.ai** | marketplace, mais barato | H100 a partir de ~US$ 1,67/h; A100 às vezes < US$ 1,30/h. Confiabilidade varia por host |
| **RunPod** | fácil, confiável | H100 ~US$ 4,39/h; bom para começar |
| **Lambda** | confiável | H100 ~US$ 3,79–3,99/h |
| Thunder / Spheron / HyperAI | baratos | A100 80GB ~US$ 1,0–1,8/h; H100 spot ~US$ 1,30/h |

**Para começar:** uma **A100 80GB (~US$ 1,3–1,8/h)** na Vast.ai ou RunPod é o melhor custo por poder — roda um
cérebro de classe 70B com folga. Escolha uma imagem com Ubuntu + CUDA.

## 2. Qual cérebro (escolha pela VRAM da placa)

Modelos abertos (dez/2026). Ponha o nome em `TANYA_MODELO_BASE` antes de rodar o script.

| VRAM | Modelo sugerido | Para quê |
| --- | --- | --- |
| 24 GB (ex. L40S, 4090) | `qwen3:32b` ou `gpt-oss:20b` ou Devstral Small 2 | código + agente, começo honesto |
| 48–80 GB (A100/H100) | `gpt-oss:120b` ou um 70B | forte em tudo: conversa, raciocínio, código, agente |
| 8×GPU (nó grande, caro) | DeepSeek V4 / Kimi K3.1 | o mais perto da fronteira aberta; só se o bolso deixar |

Regra: pegue o modelo aberto mais forte cuja licença você aceita e que **caiba na VRAM** (pesos + contexto).
Para os quatro focos que você quer (agente, código, raciocínio, segurança), o alvo bom é a faixa 70B / gpt-oss-120b
numa A100/H100.

## 3. Deixar pronto (uma vez, na máquina alugada)

```bash
export TANYA_MODELO_BASE=gpt-oss:120b   # ou o que couber na sua GPU (tabela acima)
bash provisao-servidor.sh
```

Isso instala o Ollama, puxa o cérebro grande e cria o modelo `tanya` nele.

## 4. Usar (no seu PC, sempre que quiser o cérebro grande)

```powershell
powershell -ExecutionPolicy Bypass -File servidor\conectar.ps1 usuario@IP-do-servidor
```

Abre o túnel seguro e sobe a Tanya já pensando no cérebro grande. Ao fechar a Tanya, o túnel fecha e o
servidor para de ser cobrado quando você desligar a máquina alugada. Sem servidor, ela volta sozinha para o
cérebro local do PC.

> Os quatro focos (agente, programação, raciocínio, segurança) crescem com o tamanho do cérebro **e** com o
> sistema em volta (ferramentas, memória, aprendizado). O servidor cuida do cérebro; o resto já está no projeto.

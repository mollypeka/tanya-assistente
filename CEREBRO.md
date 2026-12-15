# Cérebro da Tanya

Banco de dados das memórias e o servidor que pensa com ele. A Tanya (`assistente.py`) só usa
o cérebro quando `TANYA_CEREBRO_URL` está definida; sem isso, funciona como antes (Obsidian).

## O que há (etapa 2)
- Tabelas com migrações versionadas em `cerebro/migrations/`
- Contas com senha e token; cada conta só enxerga os próprios dados (RLS do PostgreSQL)
- Memórias: criar, listar, editar, arquivar, apagar, relacionar, validade e histórico
- Importação do cofre do Obsidian (só leitura; Skills ficam para a etapa 6)
- Backup e restauração

## O que há (etapa 3)
- Curto prazo (`curto_prazo.py`): conversa atual dentro de um orçamento de tokens,
  retomada de assunto e resumo estruturado sem apagar as mensagens
- Longo prazo (`longo_prazo.py`): busca por palavras, categoria e período
  ("ontem", "semana passada", "mês passado")
- Episódica (`experiencias.py`): acontecimentos ligados em sequência
- `contexto.py`: escolhe o que enviar ao modelo

Ainda não há: busca por significado (etapa 4), registro automático do que é dito
(etapas 5, 7 e 8) nem ligação com o `assistente.py`.

O resumo de conversas longas (`resumidor.py`) usa a API do Claude
(`claude-opus-5-5`, ou `TANYA_MODELO_RESUMO`). Precisa de `ant auth login` ou
`ANTHROPIC_API_KEY` e gasta créditos. **Ainda não foi testado contra a API real.**
Há limite por chamada, mas não um limite de gasto por dia (etapa 7).

## O que há (etapa 4)
- `embeddings.py`: vetores da Voyage AI (`voyage-4`, 1024 dimensões; o modelo fica
  gravado em cada vetor) e busca por significado, exata e separada por conta
- `conceitos.py`: conceitos ligados entre si ("Java" leva ao que há sobre "Spring Boot").
  Hoje os conceitos são criados pelo código; extrair do que é dito vem depois
- Se a Voyage falhar, a busca segue por palavras e avisa (`falha_na_busca`)

Para ligar: crie uma chave no painel da Voyage, defina `VOYAGE_API_KEY` no terminal e rode
`.venv\Scripts\python -m cerebro indexar NOME`. O texto das memórias é enviado à Voyage.

**Ainda não testado com a Voyage de verdade.** O limite de similaridade
(`TANYA_SIMILARIDADE_MINIMA`, padrão 0.4) não foi calibrado. Com a chave definida,
`pytest tests/test_voyage_real.py -s` testa e mostra os valores.

## O que há (etapa 5)
- `extrator.py`: o Claude propõe o que há para aprender numa fala
- `aprendizado.py`: regras fixas decidem. Só vale o que está na fala; dúvida não substitui
  informação confiável (fica pendente até o usuário aceitar ou rejeitar); senhas, chaves e
  "não guarde isso" são respeitados; dá para desligar o aprendizado (`ligar(conn, False)`)
- Correções aplicadas e conflitos pendentes entram no contexto

Cada fala analisada é um pedido à API do Claude (`TANYA_MODELO_APRENDIZADO`, padrão
`claude-opus-5-5`); o limite de gasto vem na etapa 7. **Ainda não testado com o Claude de
verdade** (`tests/test_claude_real.py`). O ensino guiado de um assunto vem na etapa 6.

## O que há (etapa 6)
- `documentos.py`: PDF, DOCX, TXT, Markdown e CSV (até 20 MB), consulta e exclusão.
  O contexto diz de qual documento veio cada trecho. PDF escaneado não é lido
- `ensino.py`: o Claude organiza o que foi ensinado e faz perguntas; só vira
  conhecimento depois de aprovado (ainda não testado com o Claude de verdade)

```powershell
.venv\Scripts\python -m cerebro documento adicionar NOME arquivo.pdf
```
Também há `documento listar NOME` e `documento apagar NOME ID`.

## O que há (etapa 7)
- `orcamento.py`: limite diário de pedidos pagos por conta (padrão: 50 ao Claude e
  500 à Voyage em 24 h). Conta pedidos, não tokens nem valores em dinheiro
- `manutencao.py`: sem IA. Vence o que expirou e sugere duplicatas, conflitos e
  informações antigas; nada é alterado sem aceitar (`responder`)
- `reflexao.py`: o Claude registra o que foi aprendido numa conversa e sugere o que
  lembrar ou rever (ainda não testado com o Claude de verdade)

```powershell
.venv\Scripts\python -m cerebro agendado
```
Faz uma passada nas contas em que já é hora e termina. O agendamento em si (Agendador de
Tarefas ou cron) você configura no servidor; nenhum foi criado. A reflexão e os resumos
serão disparados pela conversa na etapa 8.

## O que há (etapa 8)
- `nucleo.py`: monta o contexto, pergunta ao Claude (`claude-opus-5-5`, com pesquisa na
  internet), grava a conversa e, em segundo plano, aprende, resume, reflete e indexa
- `api.py`: `/entrar`, `/conversar` e `/saude`
- Limite próprio de 200 respostas por dia; o do trabalho em segundo plano passou a 200
- **Ainda não testado com o Claude de verdade**

### Ligar
No servidor, com `TANYA_BANCO_URL` e a credencial da Anthropic definidas:
```powershell
.venv\Scripts\python -m cerebro migrar
```
```powershell
.venv\Scripts\python -m cerebro criar-usuario NOME
```
```powershell
.venv\Scripts\python -m cerebro servir
```
No mesmo computador da Tanya:
```powershell
$env:TANYA_CEREBRO_URL = "http://127.0.0.1:8765"
```
```powershell
python assistente.py --entrar
```
Depois use a Tanya como sempre. **No celular** é preciso um endereço `https://` (o servidor
só escuta no próprio computador; o HTTPS na frente ainda não foi montado).

No modo cérebro, o cofre do Obsidian não é lido nem escrito (traga-o com `importar`), e as
"skills" do cofre não são usadas.

## Voz ElevenLabs e interrupção (etapa 9)
Funciona com ou sem o cérebro. Sem configurar, as vozes de antes continuam.
**Ainda não testada com uma conta ElevenLabs de verdade.**

| Variável | Para quê |
|---|---|
| `ELEVENLABS_API_KEY` | sua chave (nunca no código nem no chat) |
| `ELEVENLABS_VOICE_ID` | a voz; `python assistente.py --vozes` lista as da sua conta |
| `ELEVENLABS_MODELO` | padrão `eleven_flash_v2_5` (rápido); `eleven_multilingual_v2` (mais natural) |
| `ELEVENLABS_VELOCIDADE` | 0.7 a 1.2 |
| `ELEVENLABS_ESTABILIDADE` | 0 a 1, padrão 0.45; menor é mais expressiva |
| `ELEVENLABS_ESTILO`, `ELEVENLABS_SEMELHANCA` | 0 a 1 |
| `ELEVENLABS_LIMITE_CARACTERES_DIA` | padrão 20000, contado em cada aparelho |
| `ELEVENLABS_SEM_RESERVA` | `1`: se falhar, só mostra o texto |

Voz da Voice Library: adicione-a à sua conta no site e use o ID dela.
Se a voz falhar, a Tanya avisa antes de usar outra.

### Fish Audio (no lugar da ElevenLabs)
| Variável | Para quê |
|---|---|
| `FISH_API_KEY` | sua chave (nunca no código nem no chat) |
| `FISH_VOICE_ID` | o ID do modelo de voz; `--vozes` lista os da sua conta |
| `FISH_MODELO` | padrão `s3-pro-free` (gratuito, com limites de uso); `s3-pro` é pago |
| `FISH_VELOCIDADE` | 0.5 a 2.0 |
| `FISH_TEMPERATURA` | 0 a 1; maior é mais expressiva |

Com as duas configuradas, `ASSISTENTE_VOZ_SERVICO=fish` escolhe a Fish. Para as duas:
`ASSISTENTE_VOZ_LIMITE_CARACTERES_DIA` e `ASSISTENTE_VOZ_SEM_RESERVA=1`.
Clone apenas a sua voz ou a de quem autorizou. **Não testada com uma conta real.**

**Interromper a fala:** aperte uma tecla (Windows) ou Enter (Termux). Com fone de ouvido,
`ASSISTENTE_INTERROMPER_POR_VOZ=1` também para quando você fala (só no computador;
`ASSISTENTE_LIMIAR_VOZ` ajusta a sensibilidade). Com a voz do Android, a interrupção pode
não cortar o som. O áudio chega em streaming, mas a resposta do modelo ainda é esperada inteira.

## Painel CÉREBRO (etapa 10)
Com o servidor ligado (`python -m cerebro migrar` e depois `python -m cerebro servir`), abra
http://127.0.0.1:8765/ e entre com a sua conta.

Visão geral, memórias (pesquisar, editar, apagar), conhecimento e ensino com aprovação,
experiências, correções e preferências, reflexões, sugestões e execuções, documentos e
configurações (aprendizado, gravação das conversas, manutenção, limites, modelo das respostas,
exportar e apagar). Apagar tudo ou a conta pede a senha. "Apagar meus dados" mantém o
registro de pedidos pagos, para o limite diário não zerar.

A exportação não inclui os vetores de busca (são gerados de novo com `indexar`).

## Segurança (etapa 11)
- Cada conta só enxerga o que é dela (RLS); o servidor deve usar o login limitado
  `tanya_servidor` (`acesso-servidor`), que não altera tabelas nem ignora o isolamento
- Auditoria do que foi feito na conta, sem conteúdo, que o aplicativo não apaga
- 5 senhas erradas a cada 5 minutos; 120 pedidos por minuto por conta; limites diários pagos
- Documentos vão ao modelo como dado; o modelo não tem ferramentas que ajam (só pesquisa)
- Senhas com scrypt; do token só o hash; chaves só em variáveis de ambiente
- **Sem criptografia própria dos textos** (use disco cifrado) e sem HTTPS próprio: o
  servidor só escuta em 127.0.0.1

## Instalar e rodar (PowerShell, Python 3.12)
```powershell
py -3.12 -m venv .venv
```
```powershell
.venv\Scripts\python -m pip install -r requirements-cerebro.txt
```
Precisa de PostgreSQL 15+ com pgvector. Com o usuário **dono** do banco:
```powershell
$env:TANYA_BANCO_URL = Read-Host "Endereço do banco (usuário dono)"
```
```powershell
.venv\Scripts\python -m cerebro migrar
```
```powershell
.venv\Scripts\python -m cerebro acesso-servidor
```
```powershell
.venv\Scripts\python -m cerebro criar-usuario NOME
```
Para servir, troque o endereço pelo do usuário `tanya_servidor`, entre na Anthropic
(`ant auth login` ou `ANTHROPIC_API_KEY`) e rode:
```powershell
.venv\Scripts\python -m cerebro servir
```
`migrar`, `agendado`, `backup` e `restaurar` são tarefas do dono do banco.

Outros comandos: `importar NOME PASTA_DO_COFRE`, `indexar NOME`,
`documento adicionar|listar|apagar NOME`, `backup ARQUIVO`, `restaurar ARQUIVO` (em banco vazio).

## Testar
```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
```
```powershell
.venv\Scripts\python -m pytest tests -q
```
O `pgserver` dos testes serve só para testar, não para guardar suas memórias.
O relatório final está em `RELATORIO.md`.

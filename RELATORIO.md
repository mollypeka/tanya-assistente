# Relatório final — sistema cognitivo da Tanya (12/12/2026)

## Resumo
As 11 etapas têm código e testes. **97 testes passam e 4 são pulados.** Os pulados são os que
falam com o Claude e a Voyage de verdade: **nenhuma integração paga (Claude, Voyage,
ElevenLabs) foi testada ainda**, por falta das chaves. Nada foi hospedado.

## Funcionalidades implementadas
- Banco PostgreSQL + pgvector com 9 migrações versionadas e isolamento por conta (RLS)
- Memória curta, longa, episódica e semântica (conceitos); busca por palavras, período e significado
- Aprendizado por correção, preferência, ensino aprovado e documentos (PDF, DOCX, TXT, MD, CSV)
- Reflexão, manutenção que só sugere, limites diários e registro de execuções
- Núcleo com Claude, API, ligação com o `assistente.py`
- Voz ElevenLabs ou Fish Audio com áudio em streaming, ajustes e interrupção
- Painel CÉREBRO com dados reais, exportação e exclusão
- Login limitado no banco, auditoria, limites de tentativas e de pedidos

## Parcial ou diferente do pedido
| Item | Situação |
|---|---|
| Respostas em streaming | Só o áudio. A resposta do Claude é esperada inteira antes de falar |
| Trocar de modelo de IA | O núcleo aceita qualquer função; só o Claude está implementado |
| Configurar modelos | O painel escolhe só o modelo das respostas; os demais, por variável |
| Interromper falando | Só no computador, com fone. No celular, Enter; a voz do Android pode não parar |
| Skills, humor e opiniões do Obsidian | Não funcionam no modo cérebro; as Skills não são importadas |
| Reconhecimento de voz | Mantido o que já existia (Google no PC, Android no celular) |
| Criptografia | Sem criptografia própria dos textos: use disco cifrado |
| Painel | Conferidos no navegador: login, visão geral, memórias e configurações. As outras abas, só pela API |

## Os 9 testes obrigatórios (`tests/test_obrigatorios.py`)
Todos passam com banco, contas, regras e busca de verdade e o **Claude substituído**: provam o
que é guardado e entregue ao modelo, não como o modelo responde.

| # | Teste | Resultado |
|---|---|---|
| 1 | Ensinar, reiniciar o banco e lembrar | passa |
| 2 | Correção registrada e lembrada | passa |
| 3 | Preferência usada em outra sessão | passa |
| 4 | Pergunta sobre documento, com a fonte | passa |
| 5 | Duas contas isoladas | passa |
| 6 | Pergunta sem registro | passa só o aviso entregue ao modelo; a resposta real falta testar |
| 7 | Interromper a fala | passa (áudio simulado; processo de som encerrado de verdade) |
| 8 | Contradição duvidosa não substitui a confiável | passa |
| 9 | Servidor reiniciado mantém os dados | passa |

Testes que falharam na versão final: nenhum.

## Pendências
1. Testar com Claude, Voyage e ElevenLabs de verdade; calibrar `TANYA_SIMILARIDADE_MINIMA`
2. Escolher onde hospedar o PostgreSQL e o servidor, com HTTPS (necessário para o celular)
3. Ouvir a voz e testar no celular
4. Agendar `python -m cerebro agendado` no servidor
5. Importar o seu cofre do Obsidian de verdade
6. Auditoria de dependências (não foi feita)

## Arquivos
- **Criados:** `cerebro/` (código, migrações e painel), `voz.py`, `tests/`, `CEREBRO.md`,
  `RELATORIO.md`, `.env.example`, `.gitignore`, `requirements-cerebro.txt`, `requirements-dev.txt`
- **Modificados:** `assistente.py`, `CELULAR.md`, `instalar-celular.sh`, `instalar-dora.sh`

## Serviços externos
| Serviço | Para quê | O que é enviado |
|---|---|---|
| Anthropic (Claude) | responder, aprender, resumir, refletir | falas e memórias relevantes |
| Voyage AI (opcional) | busca por significado | textos das memórias, documentos e perguntas |
| ElevenLabs ou Fish Audio (opcional) | voz | o texto das respostas |
| Google / Android | reconhecimento de voz (já existia) | o áudio |
| Gemini, OpenRouter, OpenAI, Edge | modo antigo, sem o cérebro | como antes |

## Variáveis de ambiente
Obrigatórias no servidor: `TANYA_BANCO_URL` e a credencial da Anthropic (`ant auth login` ou
`ANTHROPIC_API_KEY`). No aparelho, para usar o cérebro: `TANYA_CEREBRO_URL`.

- **Servidor (opcionais):** `VOYAGE_API_KEY`, `PG_BIN`, `TANYA_PERSONALIDADE`,
  `TANYA_PESQUISA_WEB`, `TANYA_MODELO_CONVERSA`, `TANYA_MODELO_APRENDIZADO`,
  `TANYA_MODELO_RESUMO`, `TANYA_MODELO_REFLEXAO`, `TANYA_MODELO_EMBEDDINGS`,
  `TANYA_SIMILARIDADE_MINIMA`
- **Voz:** as `ELEVENLABS_*` (tabela em `CEREBRO.md`), `ASSISTENTE_INTERROMPER_POR_VOZ`,
  `ASSISTENTE_LIMIAR_VOZ`
- **Já existiam:** `ASSISTENTE_*`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `OPENROUTER_MODELO`,
  `IA_URL`, `IA_CHAVE`, `IA_MODELO`, `OPENAI_API_KEY`, `TANYA_COFRE`

## Como executar localmente
Veja "Instalar e rodar" em `CEREBRO.md`.

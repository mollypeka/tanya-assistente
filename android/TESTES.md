# Testes do Tanya Device Control

## Automáticos (rodam no GitHub a cada build)
Lógica de segurança, leitura das respostas da IA, trava contra repetição, habilidades parecidas
e ida-e-volta das ações (`app/src/test/.../LogicaTest.kt`). Se algum falhar, o APK não é publicado.

## No aparelho (Samsung Galaxy A55) — marque conforme testar
| # | Teste | Como pedir | O que conferir |
|---|-------|------------|----------------|
| 1 | Abrir um aplicativo | "abre o YouTube" | o app abre; o painel diz "confirmado na tela" |
| 2 | Pesquisar uma imagem | "procura papel de parede de anime no Pinterest" | o Pinterest abre com a busca |
| 3 | Apresentar resultados | no Pinterest: pin > Compartilhar > Mandar para a Tanya | aparece em Papéis > Opções recebidas |
| 4 | Salvar uma imagem autorizada | idem 3 (só por Compartilhar ou link) | a miniatura aparece no app |
| 5 | Aplicar papel de parede | "coloca na tela de bloqueio" | pede confirmação e aplica |
| 6 | Verificar a alteração | — | resultado diz "confirmado pelo Android"; entra no Histórico |
| 7 | Abrir uma conversa | "manda pro João que vou atrasar" | o WhatsApp abre na conversa certa |
| 8 | Preparar uma mensagem | — | o texto aparece no campo |
| 9 | Solicitar confirmação | — | pergunta com destinatário e texto (voz, app e notificação) |
| 10 | Enviar e verificar | responder "sim" | só diz "enviada" se a mensagem apareceu na conversa |
| 11 | Interromper uma tarefa | botão Parar (app ou notificação) | para na hora |
| 12 | Recuperar uma habilidade aprendida | "aprenda a X", depois pedir X de novo | a 2ª vez usa a habilidade (painel mostra o caminho) |

## Depende de permissão ou integração
- Acessibilidade (tocar/ler a tela). No Android 13+ pode precisar de "Permitir configurações restritas".
- Acesso a notificações (mídia e notificações).
- Contatos e SMS (mensagens).
- Pinterest: não há API pública de busca; a busca abre no app e a imagem vem por Compartilhar ou link público.
- WhatsApp: o envio é pela tela do próprio WhatsApp (acessibilidade); se o WhatsApp mudar a tela, a habilidade
  pede nova validação.

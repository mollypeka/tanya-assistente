# Tanya Device Control

App Android que dá à Tanya controle **real** do celular: ler a tela, tocar em botões, abrir apps, trocar papel
de parede, mandar mensagens com confirmação e verificação, e aprender procedimentos reutilizáveis.

O APK é gerado pelo GitHub Actions a cada push neste ramo (aba **Releases** > `device-vN` > `app-debug.apk`).

Peças principais:
- `access/` serviço de acessibilidade (lê a tela, toca, digita, rola, print no Android 11+)
- `capture/` captura de tela por MediaProjection (plano B, com consentimento)
- `notif/` notificações e controle de mídia
- `agent/` planejador, agente que olha a tela, segurança, habilidades nativas e aprendidas
- `wallpaper/` papel de parede (receber imagem por Compartilhar, conferir qualidade, aplicar e verificar)
- `messages/` WhatsApp e SMS com envio verificado
- `bridge/` ponte local `127.0.0.1:8833` para a Tanya do Termux (token obrigatório)
- `data/` Room: habilidades, histórico de papéis de parede, tarefas e rotinas
- `routines/` WorkManager para rotinas (nível 3)

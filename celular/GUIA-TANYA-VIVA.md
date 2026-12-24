# Tanya Viva no celular

A Tanya agora aparece na tela, por cima dos outros apps, e pode mexer no celular quando você pede.

## Instalar (uma vez)
1. Instale pelo **F-Droid** o app **Termux:GUI** (o mesmo lugar de onde veio o Termux e o Termux:API).
2. No Termux:
   ```
   unzip -o /sdcard/Download/tanya-viva.zip -d ~/tanya-viva-pacote && bash ~/tanya-viva-pacote/instalar-viva.sh
   ```
3. Permissões (Configurações do Android > Apps):
   - **Termux:GUI** e **Termux** -> *Sobrepor a outros apps*: permitir. Sem isso ela não aparece e não consegue abrir apps.
   - **Termux:API** -> *Microfone* (obrigatório). *Contatos*, *Telefone* e *SMS* só se quiser que ela ligue ou mande SMS.
   - Para ela ler notificações: Configurações > Notificações > *Acesso a notificações* > Termux:API.
   - Para mudar o brilho: Termux:API > *Alterar configurações do sistema*.

## Usar
- `tanya` : ela aparece na tela, fala e ouve. Pode trocar de app que ela continua.
- **Arrastar** a personagem: muda ela de lugar (ela fica ali por 2 minutos antes de voltar a passear).
- **Tocar** nela enquanto fala: ela se cala na hora e te ouve.
- Ela muda de cara: ouvindo, pensando, falando, irritada, feliz.
- `tanya --sem-avatar` : sem a personagem na tela.
- `tanya --texto` : conversa digitada.

## Ela vive sozinha na tela
- **Anda pela tela** sozinha, para em cantos diferentes e de vez em quando faz gestos (ajusta as orelhas, faz paz, fica curiosa, entediada...).
- **Toque longo** nela: abre uma caixinha para você **escrever** pra ela em vez de falar.
- Quando você **liga a tela**, ela dá tchau.
- **Reage ao que você faz no celular**, com cara nova, balão de fala e às vezes comentando em voz alta:
  - notificação nova (app e título; o texto da mensagem só se você liberar, veja abaixo)
  - música que começou a tocar (Spotify, YouTube Music...)
  - texto que você copiou
  - **erro em comando do Termux** ("Erro no Termux. Nada grave... acho.") e comandos como git push e pip install
  - bateria baixa, colocou ou tirou da tomada
  - você **sacudiu** o celular (ela fica tonta)
  - muito tempo sem falar com ela (fica com sono) e madrugada
- Ela comenta em voz no máximo a cada 90 segundos; no resto mostra só o balão.
- Para ver os erros do Termux, o instalador põe um gancho no `~/.bashrc`: abra uma **sessão nova** do Termux
  (deslize da esquerda > New session) e use os comandos lá, com ela rodando na outra.

## O que ela faz no celular (é só pedir falando)
Abrir apps · pesquisar no Google · YouTube · tocar música (Spotify ou YouTube Music) · abrir site · mapa ·
alarme · timer · lembrete · lanterna · volume · brilho · WhatsApp com a mensagem pronta (você aperta enviar) ·
copiar texto · ler o que está copiado · bateria · ler notificações · vibrar ·
**ligar** e **mandar SMS** (ela sempre pergunta "Confirma?" antes; responda "sim" ou "pode").

## Trocar o visual
Coloque seus próprios desenhos PNG (fundo transparente, mesmos nomes) em `~/tanya/sprites/`:
parada, piscando, falando_1, falando_2, ouvindo, ouvindo_2, pensando, irritada, irritada_falando,
feliz, feliz_falando, susto, andando_1, andando_2.

## Ajustes (no ~/.bashrc)
- `export ASSISTENTE_COMENTAR_EM_VOZ=0` : ela só mostra o balão, sem falar sozinha
- `export ASSISTENTE_COMENTAR_A_CADA=180` : comentários com voz no máximo a cada 3 minutos
- `export ASSISTENTE_SENTIR_NOTIF_TEXTO=1` : ela lê também o TEXTO das notificações (ele vai para o Gemini)
- `export ASSISTENTE_SACUDIR=0` : não usa o sensor de movimento
- `export ASSISTENTE_SENTIDOS=0` : desliga todas as reações ao celular
- `export ASSISTENTE_AVATAR_TAMANHO=1.5` : personagem maior (0.5 a 3)
- `export ASSISTENTE_AVATAR_PASSEAR=0` : ela não anda sozinha
- `export ASSISTENTE_AVATAR=0` : desliga a personagem

## Voltar à versão anterior
```
cp ~/tanya/assistente-antes-da-viva.py ~/tanya/assistente.py
```

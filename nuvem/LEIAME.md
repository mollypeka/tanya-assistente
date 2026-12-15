# Tanya na nuvem (Oracle Cloud gratuito + Tailscale)

A Tanya inteira (servidor, banco, documentos) passa a morar num servidor da Oracle.
Funciona com o PC desligado. O acesso é **privado**: só os aparelhos da sua conta Tailscale
abrem o endereço; nada fica aberto para a internet.

## 1. Criar o servidor na Oracle (você faz)
1. Crie a conta em cloud.oracle.com (plano *Always Free*; pedem cartão só para verificar).
2. Menu > Compute > Instances > **Create instance**.
3. Image: **Ubuntu** (22.04 ou 24.04). Shape: **Ampere (VM.Standard.A1.Flex)**, 1 OCPU e 6 GB
   já bastam. Se disser que não tem capacidade, tente outro "Availability domain" ou mais tarde.
4. Em *Add SSH keys*, escolha **Generate a key pair** e baixe a **chave privada** (.key).
   Guarde em `C:\Users\<você>\.ssh\oracle.key`.
5. Crie e anote o **Public IP address** da instância.

Não precisa abrir porta nenhuma no firewall da Oracle: o Tailscale funciona sem isso.

## 2. Preparar os arquivos no PC
Com o Docker e o banco ligados, na pasta do projeto:
```powershell
powershell -ExecutionPolicy Bypass -File nuvem\preparar-envio.ps1
```

## 3. Enviar e instalar
Troque `IP` pelo IP público da instância. Se o ssh reclamar de permissão da chave, rode antes:
```powershell
icacls $HOME\.ssh\oracle.key /inheritance:r /grant:r "$($env:USERNAME):(R)"
```
```powershell
scp -i $HOME\.ssh\oracle.key cerebro-backups\tanya.dump cerebro-backups\tanya-programa.tgz ubuntu@IP:~
```
```powershell
ssh -i $HOME\.ssh\oracle.key ubuntu@IP
```
Já dentro do servidor:
```bash
mkdir -p ~/tanya && tar -xzf ~/tanya-programa.tgz -C ~/tanya && cd ~/tanya
bash nuvem/instalar-servidor.sh ~/tanya.dump
```
O script pede uma senha nova para o banco e a `GEMINI_API_KEY`, e no fim mostra um link do
Tailscale: abra, entre com a mesma conta do celular. Depois ele mostra o endereço
`https://....ts.net`.

Depois de restaurar, apague as cópias do banco (têm seus dados pessoais):
```bash
rm ~/tanya.dump ~/tanya-programa.tgz
```
E no PC: `Remove-Item cerebro-backups\tanya.dump`.

## 4. Usar no celular
Instale o Tailscale no celular, entre com a mesma conta e abra o endereço `https://....ts.net`.
Entre com o seu nome e senha da Tanya (os mesmos do PC, porque o banco foi copiado).

## Manutenção
- Ver se está rodando: `systemctl status tanya-cerebro`
- Ver o registro: `journalctl -u tanya-cerebro -n 50`
- Reiniciar: `sudo systemctl restart tanya-cerebro`
- Atualizar o programa: gere o `.tgz` de novo no PC, envie, extraia por cima em `~/tanya` e
  reinicie o serviço.

A partir daqui, a Tanya "oficial" é a da nuvem. O que você ensinar no celular fica lá, não no
banco do PC.

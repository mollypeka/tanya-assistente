# Tanya no celular Android (100% grátis)

- Cérebro: Gemini, do Google (plano grátis)
- Voz: Francisca da Microsoft, ou a voz do próprio Android (grátis)
- Ouvido: reconhecimento de voz do Android (grátis)

## 1. Apps (instale pelo F-Droid, não pela Play Store)
- **Termux**
- **Termux:API**: é a ponte que deixa o Termux usar o microfone e a voz do celular

Abra o Termux:API uma vez e permita o **microfone**.

## 2. Baixar e instalar (no Termux, um comando por vez)
```
pkg install -y git
```
```
git clone https://github.com/mollypeka/tanya-assistente
```
```
bash ~/tanya-assistente/instalar-celular.sh
```

## 3. Chave grátis do Gemini
1. No navegador do celular, entre em **aistudio.google.com** com sua conta Google.
2. Toque em **Get API key** > **Create API key** e copie a chave.
3. No Termux, **digite** `echo 'export GEMINI_API_KEY="`, **cole** a chave e **digite** `"' >> ~/.bashrc`. Depois aperte Enter.
   A linha fica assim (com a sua chave):
   ```
   echo 'export GEMINI_API_KEY="AIza...sua chave..."' >> ~/.bashrc
   ```
4. Depois:
   ```
   source ~/.bashrc
   ```

## 4. Usar
- `tanya`: aperte Enter e fale.
- `tanya --continuo`: mãos livres. Diga "Tanya, ..." (o celular apita a cada escuta).
- `tanya --texto`: digitado.

## Atualizar depois
```
cd ~/tanya-assistente && git pull && cp assistente.py voz.py personalidade.txt ~/tanya/
```

## O que saber sobre o grátis
- Tem limite de uso por dia. Se passar, ela avisa e volta a funcionar no dia seguinte.
- No plano grátis, o Google pode usar as conversas para melhorar os produtos dele. Não conte senhas nem dados sensíveis para ela.
- Ela não pesquisa na internet: não sabe notícias, clima nem preços de hoje.

**Voz:** se a Francisca não instalar, ela usa a voz do Android. Para essa voz ser feminina, vá em
Configurações > **Saída de texto para fala** e escolha uma voz feminina.

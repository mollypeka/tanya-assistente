# Tanya no celular Android

O cérebro e a voz continuam na nuvem; o celular só ouve e toca o som.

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
A instalação demora uns 10 a 20 minutos. Deixe a tela ligada.

## 3. Chaves (troque o texto entre aspas)
Cérebro (obrigatório):
```
echo 'export ANTHROPIC_API_KEY="sua-chave-anthropic"' >> ~/.bashrc
```
Voz expressiva da OpenAI (opcional):
```
echo 'export OPENAI_API_KEY="sua-chave-openai"' >> ~/.bashrc
```
```
source ~/.bashrc
```

## 4. Usar
- `tanya`: aperte Enter e fale.
- `tanya --continuo`: mãos livres. Diga "Tanya, ..." (o celular apita a cada escuta).
- `tanya --texto`: digitado.

## Atualizar depois
```
cd ~/tanya-assistente && git pull && cp assistente.py personalidade.txt ~/tanya/
```

**Voz:** com a chave da OpenAI e o `mpv` instalados, ela usa a voz expressiva. Sem a chave, usa a
Francisca. Se nenhuma das duas funcionar, usa a voz do Android. Nesse caso, escolha uma voz feminina
em Configurações > **Saída de texto para fala**.

**Rodar com a tela apagada:** no Termux, rode `termux-wake-lock`.

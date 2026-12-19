# Guia — Evolution API v2 (WhatsApp Business via QR Code)

Este guia conecta o **número dedicado do Magaby Beauty** ao bot **sem CNPJ** e sem verificação da Meta.

> A integração com a API oficial da Meta continua intacta no código! No futuro, se abrir MEI/CNPJ, basta mudar `WHATSAPP_PROVIDER=meta` no `.env`.

---

## 1. Subir tudo na VPS da Hostinger

Com o Docker e Docker Compose instalados na VPS:

1. Envie a pasta do projeto para a VPS (incluindo `.env` e `credentials/service_account.json`).
2. No `.env`, defina uma chave forte para `EVOLUTION_API_KEY` (ex.: uma senha longa aleatória) e confirme:
   ```env
   WHATSAPP_PROVIDER=evolution
   EVOLUTION_API_URL=http://evolution-api:8080
   EVOLUTION_API_KEY=sua_chave_secreta_forte
   EVOLUTION_INSTANCE_NAME=magaby
   ```
3. Suba todos os serviços (`magaby-bot`, `evolution-api`, `postgres` e `redis`):
   ```bash
   docker compose up -d --build
   ```

O webhook global já é configurado automaticamente pelo `docker-compose.yml`:
`http://magaby-bot:8000/webhook/evolution` (comunicação interna direta entre containers — **nem precisa de HTTPS para o webhook funcionar!**).

---

## 2. Criar a instância e gerar o QR Code

Execute na VPS (substitua `SUA_CHAVE` pela mesma `EVOLUTION_API_KEY` do `.env`):

```bash
curl -X POST http://localhost:8080/instance/create \
  -H "apikey: SUA_CHAVE" \
  -H "Content-Type: application/json" \
  -d '{
    "instanceName": "magaby",
    "integration": "WHATSAPP-BAILEYS",
    "qrcode": true
  }'
```

Para ver o QR Code no navegador, acesse o painel gerenciador da Evolution API:
`http://IP_DA_SUA_VPS:8080/manager`
*(Informe a mesma `EVOLUTION_API_KEY` para entrar, abra a instância `magaby` e clique em **Get QR Code**.)*

---

## 3. Conectar o número do Magaby Beauty

1. No celular do salão, abra o **WhatsApp Business**.
2. Vá em **⋮ > Aparelhos conectados > Conectar um aparelho**.
3. Escaneie o QR Code exibido pela Evolution API.

Assim que aparecer **Connected / Open**, mande um **"Oi!"** (ou áudio!) de outro celular para o número do salão — o agente já vai responder, agendar no Google Agenda e atualizar a planilha de clientes automaticamente!

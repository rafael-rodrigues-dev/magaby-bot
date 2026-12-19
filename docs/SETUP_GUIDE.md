# Guia de Configuração — Magaby Beauty

Este guia mostra o passo a passo para conectar **Google Agenda + Planilhas**, **API oficial do WhatsApp (Meta)** e **HTTPS na VPS Hostinger**.

---

## 1. Google Cloud (Service Account — Agenda e Planilhas)

A **Service Account** é a forma mais simples e estável para rodar em VPS, pois não exige login no navegador nem expira token.

1. Acesse o [Google Cloud Console](https://console.cloud.google.com/) e selecione (ou crie) seu projeto.
2. Em **APIs e Serviços > Biblioteca**, ative:
   - **Google Calendar API**
   - **Google Sheets API**
3. Vá em **IAM e administrador > Contas de serviço > Criar conta de serviço**.
   - Dê um nome como `magaby-bot`.
4. Clique na conta criada > aba **Chaves > Adicionar chave > Criar nova chave > JSON**.
5. Salve o arquivo baixado em `credentials/service_account.json` na pasta do projeto.
   - Copie o `client_email` que aparece dentro desse JSON (algo como `magaby-bot@seu-projeto.iam.gserviceaccount.com`).
6. **Compartilhe o Google Agenda da Maíne**:
   - Abra o Google Agenda > Configurações da agenda > **Compartilhar com pessoas específicas**.
   - Adicione o `client_email` com permissão **Fazer alterações em eventos**.
   - Se for a agenda principal, em `.env` use `GOOGLE_CALENDAR_ID=primary` ou o ID exato da agenda (em *Integrar agenda > ID da agenda*).
7. **Compartilhe a Google Planilha (CRM e Funil)**:
   - Crie uma planilha no Google Sheets com uma aba chamada `Clientes` (ou ajuste `GOOGLE_SHEETS_TAB_NAME` no `.env`).
   - Clique em **Compartilhar** e adicione o `client_email` como **Editor**.
   - Copie o ID da URL da planilha (`https://docs.google.com/spreadsheets/d/SEU_ID_AQUI/edit`) e coloque em `GOOGLE_SHEETS_SPREADSHEET_ID` no `.env`.
   - O cabeçalho (`Telefone`, `Nome`, `Etapa do Funil`, etc.) é criado automaticamente pelo bot na primeira atualização!

---

## 2. API Oficial do WhatsApp (Meta Cloud API) — Usando Número de Teste

Você **não precisa comprar um número novo agora** para validar tudo. A Meta oferece um número de teste gratuito:

1. Acesse [Meta for Developers](https://developers.facebook.com/) e entre com sua conta vinculada ao Meta Business.
2. Clique em **Meus Apps > Criar App**.
   - Selecione o caso de uso **Outros > Empresa** e conecte ao seu portfólio empresarial.
3. No painel do app, adicione o produto **WhatsApp** e clique em **Configuração da API**.
4. Nessa tela você verá:
   - **Número de teste** (gratuito para testes!)
   - **Identificação do número de telefone (`Phone Number ID`)** → copie para `WHATSAPP_PHONE_NUMBER_ID`.
   - **Token de acesso temporário** → copie para `WHATSAPP_ACCESS_TOKEN`.
     *(Para produção, depois criaremos um Usuário do Sistema no Business Manager para gerar um token permanente.)*
   - Em **Para**, adicione seu próprio WhatsApp pessoal na lista de destinatários autorizados de teste.
5. **Configure o Webhook** (depois que o servidor estiver acessível via HTTPS):
   - No menu lateral: **WhatsApp > Configuração > Webhook > Editar**.
   - **URL de callback:** `https://SEU_ENDERECO_HTTPS/webhook/whatsapp`
   - **Token de verificação:** o mesmo valor de `WHATSAPP_VERIFY_TOKEN` no seu `.env`.
   - Clique em **Verificar e salvar**.
   - Depois clique em **Gerenciar** nos campos de webhook e assine **`messages`**.

Quando você comprar o número exclusivo do Magaby Beauty (chip que **não** esteja ativo no app WhatsApp), basta adicionar o número na mesma tela de **Configuração da API**, verificar via SMS/ligação e trocar o `WHATSAPP_PHONE_NUMBER_ID`.

---

## 3. HTTPS gratuito (para testes e para a VPS Hostinger)

A Meta exige **HTTPS** válido no webhook.

### Opção A — Testando do seu computador (mais rápido)
Use o Cloudflare Tunnel (gratuito, sem cadastro):
```bash
cloudflared tunnel --url http://localhost:8000
```
Ele gera um endereço `https://xxxx.trycloudflare.com`. Use `https://xxxx.trycloudflare.com/webhook/whatsapp` no painel da Meta.

### Opção B — Na VPS da Hostinger (produção)
1. Crie um subdomínio gratuito no [DuckDNS](https://www.duckdns.org/) (ex.: `magaby-beauty.duckdns.org`) apontando para o IP público da sua VPS Hostinger.
   *(Ou compre um domínio `.com.br` depois.)*
2. Na VPS, edite o arquivo `Caddyfile` colocando esse subdomínio.
3. Descomente o serviço `caddy` no `docker-compose.yml`.
4. Suba tudo com:
   ```bash
   docker compose up -d --build
   ```
O Caddy gera e renova o certificado HTTPS automaticamente!

---

## 4. Reativar a IA após atendimento humano

Quando a Maíne concluir o atendimento de uma cliente que caiu em transbordo humano, reative o bot chamando:
```bash
curl -X POST https://SEU_ENDERECO_HTTPS/admin/contacts/5511999999999/resume \
  -H "X-API-Key: SUA_ADMIN_API_KEY"
```

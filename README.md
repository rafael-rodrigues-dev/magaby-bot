# Magaby Beauty — Agente de IA no WhatsApp

Agente de IA em Python (FastAPI) integrado à **API oficial do WhatsApp (Meta Cloud API)**, **Google Gemini** (texto + compreensão de áudio), **Google Agenda** e **Google Planilhas** (CRM e funil de vendas).

## Funcionalidades

- Atendimento acolhedor e descontraído com emojis (Magaby Beauty).
- Catálogo configurado: Progressiva (3h, R$ 180), Botox (3h, R$ 180), Escova (1h, R$ 50) e Unha em Gel (3h, R$ 50).
- Permite múltiplos serviços no mesmo atendimento.
- Respeita horário de funcionamento (Seg–Sáb, 08:00–19:00), 6h de antecedência mínima e 30 min de intervalo entre atendimentos.
- Agendar, consultar, reagendar e cancelar direto no Google Agenda da Maíne Gabrielle.
- Lembrete automático no WhatsApp **3 horas antes** do horário.
- Compreensão nativa de **áudios** recebidos no WhatsApp via Gemini.
- Sincronização de clientes e **funil de vendas** no Google Sheets (`Entrou em contato`, `Em negociação`, `Agendado`, `Concluído`, `Desistiu`, `Cancelado`, `Atendimento humano`).
- **Transbordo humano** automático (pausa a IA e alerta a Maíne) para reclamações, avaliação de química/cor complexa ou pedido da cliente.

## Como rodar localmente (sem Meta ainda)

1. Crie o ambiente virtual e instale as dependências:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. Copie `.env.example` para `.env`, coloque sua `GEMINI_API_KEY` e defina `MOCK_GOOGLE=true` para testar sem credenciais Google.
3. Teste no terminal:
   ```bash
   python scripts/chat_cli.py
   ```
4. Ou suba o servidor FastAPI:
   ```bash
   uvicorn app.main:app --reload --port 8000
   ```

## Testes automatizados

```bash
pytest
```

## Guia de Configuração Completo

Veja [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md) para configurar:
1. Google Cloud (Service Account, Google Agenda e Google Planilhas)
2. Meta WhatsApp Cloud API (com **número de teste gratuito** antes de comprar o número definitivo)
3. Deploy na VPS da Hostinger com HTTPS gratuito

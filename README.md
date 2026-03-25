# 🛒 PriceTracker — Sistema de Monitoramento de Preços em E-commerce

Sistema automatizado de web scraping, armazenamento e análise de séries temporais de preços, com detecção de falsas promoções e alertas em tempo real.

---

## 📁 Estrutura do Projeto

```
price_tracker/
├── config/           # Configurações globais e variáveis de ambiente
├── scraper/          # Módulos de coleta (Playwright + Selenium fallback)
├── database/         # Modelos, repositórios e migrações (SQLite/PostgreSQL)
├── analytics/        # Análise de séries temporais e detecção de anomalias
├── scheduler/        # Agendamento de jobs periódicos (APScheduler)
├── alerts/           # Sistema de alertas (e-mail, Telegram, webhook)
├── api/              # API REST para consulta e integração (FastAPI)
├── exports/          # Relatórios gerados (CSV, JSON)
├── logs/             # Logs de execução
├── tests/            # Testes unitários e de integração
├── main.py           # Ponto de entrada principal
└── requirements.txt  # Dependências
```

---

## ⚙️ Instalação

```bash
# 1. Clone o repositório
git clone https://github.com/seu-usuario/price_tracker.git
cd price_tracker

# 2. Crie e ative o ambiente virtual
python -m venv venv
source venv/bin/activate  # Linux/Mac
venv\Scripts\activate     # Windows

# 3. Instale as dependências
pip install -r requirements.txt

# 4. Instale os navegadores do Playwright
playwright install chromium

# 5. Configure as variáveis de ambiente
cp config/.env.example config/.env
# Edite config/.env com suas configurações
```

---

## 🚀 Uso

```bash
# Rodar o sistema completo (scraping + scheduler + API)
python main.py

# Apenas scraping imediato
python main.py --mode scrape

# Apenas API REST
python main.py --mode api

# Gerar relatório analítico
python main.py --mode report --days 30

# Rodar scheduler em background
python main.py --mode schedule
```

---

## 🔍 Funcionalidades

| Módulo | Descrição |
|---|---|
| **Scraper** | Coleta preços com Playwright (headless) + fallback Selenium |
| **Database** | Persistência SQLite (dev) / PostgreSQL (prod) com histórico completo |
| **Analytics** | Detecção de falsas promoções, tendências e outliers estatísticos |
| **Scheduler** | Jobs periódicos configuráveis (cron ou intervalo) |
| **Alertas** | Notificações por e-mail, Telegram e webhook customizado |
| **API REST** | FastAPI com endpoints para consulta de preços e histórico |

---

## 📊 Detecção de Falsas Promoções

O sistema usa múltiplos critérios para identificar falsas promoções:

- **Análise de preço de referência**: verifica se o "preço original" nunca foi praticado
- **Janela de 90 dias**: compara com o preço mínimo histórico real
- **Z-Score**: detecta inflações artificiais antes de descontos
- **Regra dos 7 dias**: identifica aumentos de preço 7 dias antes de "promoções"

---

## 🔔 Alertas Configuráveis

```python
# config/.env
ALERT_PRICE_DROP_THRESHOLD=0.10   # Alerta se preço cair mais de 10%
ALERT_FAKE_PROMO_THRESHOLD=0.20   # Alerta se promoção for suspeita
TELEGRAM_BOT_TOKEN=seu_token
TELEGRAM_CHAT_ID=seu_chat_id
EMAIL_SMTP_HOST=smtp.gmail.com
```

# 🚀 Guia Completo — Do Zero ao GitHub

---

## PRÉ-REQUISITO: Instalar o Git

Antes de tudo, verifique se o Git está instalado:

```bash
git --version
```

Se não estiver instalado:
- **Windows**: baixe em https://git-scm.com/download/win e instale
- **Mac**: rode `brew install git` ou instale o Xcode Command Line Tools
- **Linux (Ubuntu/Debian)**: `sudo apt install git`

---

## PASSO 1 — Configure o Git (só na primeira vez)

```bash
git config --global user.name "Seu Nome"
git config --global user.email "seu@email.com"
```

---

## PASSO 2 — Crie uma conta no GitHub

Acesse https://github.com/signup e crie sua conta gratuita.

---

## PASSO 3 — Crie o repositório no GitHub

1. Acesse https://github.com/new
2. Preencha:
   - **Repository name**: `price-tracker`
   - **Description**: Sistema automatizado de monitoramento de preços em e-commerce
   - **Visibility**: Public ou Private (sua escolha)
3. **NÃO** marque "Add a README file" (já temos um)
4. Clique em **"Create repository"**
5. Copie a URL que aparece — vai ser algo como:
   `https://github.com/SEU-USUARIO/price-tracker.git`

---

## PASSO 4 — Abra o terminal na pasta do projeto

```bash
# Navegue até a pasta do projeto
cd caminho/para/price_tracker

# Verifique que está no lugar certo (deve listar main.py, requirements.txt etc.)
ls
```

---

## PASSO 5 — Inicialize o repositório Git local

```bash
# Inicializa o git na pasta
git init

# Confirma que o .gitignore existe (protege o .env de ir pro GitHub)
cat .gitignore | grep ".env"
```

---

## PASSO 6 — Faça o primeiro commit

```bash
# Adiciona todos os arquivos ao staging
git add .

# Verifica o que vai ser commitado (opcional mas recomendado)
git status

# Cria o primeiro commit
git commit -m "feat: sistema de monitoramento de preços em e-commerce

- Web scraping com Playwright (Mercado Livre + Amazon)
- Banco de dados SQLite/PostgreSQL com histórico de preços
- Detecção de falsas promoções com análise estatística
- Alertas via Telegram, e-mail e webhook
- API REST com FastAPI
- Dashboard web
- Scheduler com APScheduler"
```

---

## PASSO 7 — Conecte ao repositório do GitHub

```bash
# Adiciona o repositório remoto
git remote add origin https://github.com/SEU-USUARIO/price-tracker.git

# Renomeia a branch principal para 'main'
git branch -M main
```

---

## PASSO 8 — Envie para o GitHub

```bash
git push -u origin main
```

O terminal vai pedir suas credenciais:
- **Username**: seu usuário do GitHub
- **Password**: atenção! Não é a senha da conta — é um **Personal Access Token**

### Como gerar o Token:
1. Acesse https://github.com/settings/tokens
2. Clique em **"Generate new token (classic)"**
3. Dê um nome (ex: "price-tracker")
4. Marque a permissão **"repo"**
5. Clique em **Generate token**
6. **Copie o token agora** (não aparece novamente!)
7. Use esse token como senha no `git push`

---

## PASSO 9 — Confirme que subiu

Acesse `https://github.com/SEU-USUARIO/price-tracker` no browser.
Todos os arquivos devem estar lá. O `config/.env` **NÃO** deve aparecer (está no `.gitignore`).

---

## PRÓXIMOS COMMITS (fluxo do dia a dia)

```bash
# Após fazer alterações no código:
git add .
git commit -m "fix: corrige seletor do scraper Amazon"
git push
```

---

## DICAS IMPORTANTES

### ✅ O que PODE ir para o GitHub:
- Todo o código `.py`
- `config/.env.example` (com valores de exemplo, sem credenciais reais)
- `requirements.txt`
- `README.md`
- `dashboard/index.html`

### ❌ O que NUNCA deve ir para o GitHub:
- `config/.env` (token do Telegram, senhas, chaves)
- `*.db` (banco de dados com seus dados)
- `logs/` (logs de execução)
- `venv/` (ambiente virtual, muito pesado)

O `.gitignore` já cuida de tudo isso automaticamente.

---

## RODANDO O PROJETO DEPOIS DE CLONAR

Quando alguém (ou você em outro computador) clonar o repositório:

```bash
# 1. Clona
git clone https://github.com/SEU-USUARIO/price-tracker.git
cd price-tracker

# 2. Instala dependências
python -m pip install -r requirements.txt
playwright install chromium

# 3. Configura o ambiente
cp config/.env.example config/.env
# Edite config/.env com suas credenciais reais

# 4. Inicializa o banco
python main.py init

# 5. Adiciona produtos e roda
python main.py add-product --url "URL_DO_PRODUTO" --name "Nome"
python main.py scrape

# 6. Abre o dashboard
# Abra dashboard/index.html no browser
# Configure a URL da API em Configurações → http://localhost:8000

# 7. Sobe a API
python main.py api
```

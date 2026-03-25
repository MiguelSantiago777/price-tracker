FROM python:3.12-slim

# Dependências do sistema para Playwright
RUN apt-get update && apt-get install -y \
    wget curl gnupg ca-certificates \
    fonts-liberation libasound2 libatk-bridge2.0-0 libatk1.0-0 \
    libcups2 libdbus-1-3 libdrm2 libgbm1 libgtk-3-0 libnspr4 \
    libnss3 libxcomposite1 libxdamage1 libxfixes3 libxkbcommon0 \
    libxrandr2 xdg-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Instala browsers do Playwright
RUN playwright install chromium
RUN playwright install-deps chromium

COPY . .

# Cria diretórios necessários
RUN mkdir -p logs exports

# Inicializa o banco na primeira execução
RUN python -c "from database.connection import init_db; init_db()" || true

EXPOSE 8000

CMD ["python", "main.py", "all"]

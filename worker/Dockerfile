# Imagem oficial do Playwright já traz o Chromium e as dependências
FROM mcr.microsoft.com/playwright/python:v1.49.0-jammy
WORKDIR /app
COPY requirements-worker.txt .
RUN pip install --no-cache-dir -r requirements-worker.txt
COPY worker ./worker
COPY robo ./robo
COPY ia ./ia
COPY scripts ./scripts
COPY testes ./testes
EXPOSE 8001
CMD ["uvicorn", "worker.app:app", "--host", "0.0.0.0", "--port", "8001"]

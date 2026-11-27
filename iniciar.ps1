# Sobe tudo no Windows (PowerShell). Rode na pasta do projeto:
#   powershell -ExecutionPolicy Bypass -File .\iniciar.ps1
$ErrorActionPreference = "Stop"

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host "Criei o arquivo .env. TROQUE as senhas, salve e rode este script de novo." -ForegroundColor Yellow
    notepad .env
    exit
}

docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "O Docker Desktop nao esta rodando. Abra o Docker Desktop, espere 'Engine running' e rode de novo." -ForegroundColor Red
    exit 1
}

$cfg = @{}
Get-Content .env | Where-Object { $_ -match '^\s*([^#=]+)=(.*)$' } | ForEach-Object { $cfg[$matches[1].Trim()] = $matches[2].Trim() }
$llm = if ($cfg['LLM_MODELO']) { $cfg['LLM_MODELO'] } else { 'qwen2.5:3b' }
$emb = if ($cfg['EMBED_MODELO']) { $cfg['EMBED_MODELO'] } else { 'nomic-embed-text' }

Write-Host "1/5 Subindo containers (a 1a vez demora: baixa imagens e cria 1,6 milhão de linhas)..." -ForegroundColor Cyan
docker compose up -d --build

Write-Host "2/5 Baixando modelos de IA locais ($llm e $emb)..." -ForegroundColor Cyan
docker compose exec -T ollama ollama pull $llm
docker compose exec -T ollama ollama pull $emb

Write-Host "3/5 Esperando o worker ficar pronto..." -ForegroundColor Cyan
for ($i = 0; $i -lt 60; $i++) {
    try { Invoke-RestMethod http://localhost:8001/health -TimeoutSec 3 | Out-Null; break } catch { Start-Sleep 5 }
}

if (-not (Test-Path .venv)) {
    Write-Host "Criando ambiente Python local para a CLI e os testes..." -ForegroundColor Cyan
    python -m venv .venv
    .\.venv\Scripts\python -m pip install -q -r requirements.txt
}

Write-Host "4/5 Carregando a base de conhecimento do RAG e criando os tokens dos usuarios..." -ForegroundColor Cyan
docker compose exec -T worker python -m ia.rag_ingest
.\.venv\Scripts\python scripts\criar_tokens.py

Write-Host "5/5 Importando e publicando o fluxo no n8n..." -ForegroundColor Cyan
docker compose exec -T n8n n8n import:workflow --input=/workflows/lme_workflow.json
docker compose exec -T n8n n8n publish:workflow --id=lmeAutomacao0001
docker compose restart n8n

Write-Host ""
Write-Host "Pronto! Teste com:" -ForegroundColor Green
Write-Host "  .\.venv\Scripts\python cli.py consultar --usuario u_ana --cns 898000000000001"
Write-Host "n8n: http://localhost:5678  |  simulador: http://localhost:8080"

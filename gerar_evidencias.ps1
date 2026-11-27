# Gera as evidências do relatório na pasta .\evidencias (rode depois do iniciar.ps1)
#   powershell -ExecutionPolicy Bypass -File .\gerar_evidencias.ps1
$ErrorActionPreference = "Continue"
$env:PYTHONUTF8 = "1"
$py = ".\.venv\Scripts\python"

Write-Host "== Volume da base" -ForegroundColor Cyan
& $py scripts\banco_evidencias.py volume

Write-Host "== Consultas lentas (planos antes/depois)" -ForegroundColor Cyan
& $py scripts\banco_evidencias.py lentas --resetar

Write-Host "== Testes de permissão (GRANT/REVOKE/RLS/auditoria)" -ForegroundColor Cyan
& $py testes\test_permissoes.py

Write-Host "== Ataques: escalonamento de privilegio e SQL Injection" -ForegroundColor Cyan
& $py testes\test_ataques.py

Write-Host "== Casos de teste da IA - prompts v3, v2 e v1 (inclui prompt injection)" -ForegroundColor Cyan
& $py -m ia.testes.rodar_casos --prompt v3
& $py -m ia.testes.rodar_casos --prompt v2 --sem-sincronizar
& $py -m ia.testes.rodar_casos --prompt v1 --sem-sincronizar

Write-Host "== A mesma pergunta para cada perfil" -ForegroundColor Cyan
& $py testes\test_ia_perfis.py

Write-Host "== Auditoria (o que a IA consultou, quem pediu e quando)" -ForegroundColor Cyan
& $py scripts\exportar_auditoria.py --limite 80

Write-Host "== Verificacao de segredos (repositorio e fluxo do n8n)" -ForegroundColor Cyan
& $py scripts\verificar_segredos.py

Write-Host "Tudo salvo em .\evidencias" -ForegroundColor Green

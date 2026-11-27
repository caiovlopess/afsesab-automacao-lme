#!/bin/bash
# Roda automaticamente na PRIMEIRA subida do container do PostgreSQL.
# As senhas vêm do arquivo .env (nunca ficam no repositório).
set -euo pipefail

PSQL=(psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB")
DIR=${INIT_SQL_DIR:-/docker-entrypoint-initdb.d/sql}

echo ">> 10 schema"
"${PSQL[@]}" -f "$DIR/10_schema.sql"
echo ">> 20 perfis e permissões"
"${PSQL[@]}" \
  -v ia_pw="$IA_AGENTE_PASSWORD" \
  -v robo_pw="$ROBO_PASSWORD" \
  -v rag_pw="$RAG_PASSWORD" \
  -f "$DIR/20_perfis.sql"
echo ">> 30 RLS e regras"
"${PSQL[@]}" -f "$DIR/30_rls_regras.sql"
echo ">> 40 volume (pode levar 1-2 minutos)"
"${PSQL[@]}" -f "$DIR/40_volume.sql"
echo ">> banco pronto"

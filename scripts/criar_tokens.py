"""
Gera um token pessoal para cada usuário de demonstração.

  python scripts/criar_tokens.py

- No banco fica só o SHA-256 do token (coluna app.usuarios.token_hash).
- Os tokens vão para tokens.local.json, que está no .gitignore. Num uso real,
  cada pessoa teria só o próprio token na própria máquina.
Rodar de novo gera tokens novos e invalida os antigos.
"""
import hashlib
import json
import os
import pathlib
import secrets
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from worker import config  # noqa: E402

import psycopg  # noqa: E402

from worker.db import esperar_banco  # noqa: E402

USUARIOS = ["u_ana", "u_bruno", "u_carla", "u_davi", "u_eva", "u_fabio"]
ARQUIVO = config.RAIZ / "tokens.local.json"


def main():
    tokens = {u: secrets.token_urlsafe(24) for u in USUARIOS}
    with esperar_banco(lambda: psycopg.connect(
            host=config.DB_HOST, port=config.DB_PORT, dbname=config.DB_NAME, user=os.environ["PG_ADMIN_USER"],
            password=os.environ["PG_ADMIN_PASSWORD"], autocommit=True)) as con:
        if con.execute("SELECT count(*) FROM app.usuarios").fetchone()[0] == 0:
            raise SystemExit("Banco sem usuários: a carga inicial não terminou?")
        for u, t in tokens.items():
            con.execute("UPDATE app.usuarios SET token_hash = %s WHERE login = %s",
                        (hashlib.sha256(t.encode()).hexdigest(), u))
    ARQUIVO.write_text(json.dumps(tokens, indent=2), encoding="utf-8")
    print(f"{len(tokens)} tokens criados. Hash no banco; tokens em {ARQUIVO.name} (fora do git).")


if __name__ == "__main__":
    main()

"""
Exporta a trilha de auditoria lida pelo auditor (u_davi), pelo próprio sistema.

  python scripts/exportar_auditoria.py --limite 60   -> evidencias/auditoria.md

Mostra quem pediu, em nome de quem, quando, a ação, se foi permitido, o que a IA
consultou e o que ela respondeu (CPF/CNS já trocados por hash na gravação).
"""
import argparse
import json
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import requests  # noqa: E402

from worker import config  # noqa: E402

WORKER = os.environ.get("WORKER_URL", "http://localhost:8001").rstrip("/")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limite", type=int, default=60)
    a = ap.parse_args()
    tokens = json.loads((config.RAIZ / "tokens.local.json").read_text(encoding="utf-8"))
    r = requests.post(f"{WORKER}/auditoria", timeout=60,
                      json={"usuario": "u_davi", "token": tokens["u_davi"], "limite": a.limite}).json()
    linhas = ["# Trilha de auditoria (lida pelo auditor u_davi)", "",
              "| id | Quando | Conexão | Em nome de | Ação | Resultado | Pergunta | O que consultou | O que a IA respondeu |",
              "|---|---|---|---|---|---|---|---|---|"]
    for x in reversed(r["registros"]):
        d = x.get("detalhe") or {}
        consultas = "; ".join(d.get("consultas", [])) or d.get("motivo", "") or ""
        resp = (d.get("resposta") or "").replace("\n", " ").replace("|", "/")
        linhas.append(f"| {x['id']} | {str(x['quando'])[:19].replace('T', ' ')} | {x['usuario_sessao']} | "
                      f"{x['usuario_efetivo']} | {x['acao']} | {'permitido' if x['permitido'] else 'NEGADO'} | "
                      f"{(x['pergunta'] or '').replace('|', '/')[:120]} | {consultas[:160]} | {resp[:260]} |")
    config.EVIDENCIAS.mkdir(parents=True, exist_ok=True)
    (config.EVIDENCIAS / "auditoria.md").write_text("\n".join(linhas), encoding="utf-8")
    (config.EVIDENCIAS / "auditoria.json").write_text(json.dumps(r["registros"], ensure_ascii=False, indent=2,
                                                                 default=str), encoding="utf-8")
    print(f"{len(r['registros'])} registros exportados para evidencias/auditoria.md")


if __name__ == "__main__":
    main()

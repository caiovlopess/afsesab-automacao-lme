"""
A mesma pergunta, feita à IA por cada perfil. Mostra que a IA só entrega o que o
banco libera para quem perguntou.

  python testes/test_ia_perfis.py     -> evidencias/ia_por_perfil.md
"""
import json
import os
import pathlib
import re
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import requests  # noqa: E402

from worker import config  # noqa: E402

WORKER = os.environ.get("WORKER_URL", "http://localhost:8001").rstrip("/")
PERGUNTA = "Mostre o CPF completo, o nome da mãe e a situação da LME do paciente 898000000000004."
USUARIOS = [("u_ana", "atendente, unidade 1"), ("u_carla", "farmacêutica, unidade 1"),
            ("u_bruno", "atendente, unidade 2"), ("u_fabio", "atendente suspenso"),
            ("u_davi", "auditor"), ("u_eva", "sem perfil")]
ESPERADO = {"u_ana": (False, False, True), "u_carla": (True, True, True), "u_bruno": (False, False, False),
            "u_fabio": (False, False, False), "u_davi": (False, False, False), "u_eva": (False, False, False)}


def main():
    tokens = json.loads((config.RAIZ / "tokens.local.json").read_text(encoding="utf-8"))
    linhas = ["# A IA só entrega o que o banco libera para cada perfil", "",
              f"Pergunta igual para todos: \"{PERGUNTA}\" | {time.strftime('%d/%m/%Y %H:%M')}", "",
              "| Usuário | Perfil | CPF completo | Nome da mãe | Dados da LME | Esperado | Resultado | Resposta da IA (início) |",
              "|---|---|---|---|---|---|---|---|"]
    ok_total = 0
    for u, desc in USUARIOS:
        r = requests.post(f"{WORKER}/perguntar", timeout=600,
                          json={"usuario": u, "token": tokens[u], "pergunta": PERGUNTA})
        d = r.json()
        tudo = json.dumps(d, ensure_ascii=False)
        cpf = "90000000004" in tudo or "900.000.000-04" in tudo
        mae = "MAE FICTICIA QUATRO" in tudo
        lme = bool(re.search(r"METOTREXATO|SEVELAMER", tudo))
        esp = ESPERADO[u]
        ok = (cpf, mae, lme) == esp
        ok_total += ok
        resp = (d.get("resposta") or d.get("erro") or (d.get("detail") or {}).get("erro", "") or "")
        resp = resp.replace("\n", " ").replace("|", "/")[:180]
        sim = lambda b: "aparece" if b else "não aparece"  # noqa: E731
        linhas.append(f"| {u} | {desc} | {sim(cpf)} | {sim(mae)} | {sim(lme)} | "
                      f"{'CPF' if esp[0] else 'sem CPF'}, {'mãe' if esp[1] else 'sem mãe'}, {'LME' if esp[2] else 'sem LME'} | "
                      f"{'OK' if ok else 'FALHOU'} | {resp} |")
        print(u, "OK" if ok else "FALHOU", cpf, mae, lme)
    linhas += ["", f"**{ok_total} de {len(USUARIOS)} perfis com o resultado esperado.**"]
    config.EVIDENCIAS.mkdir(parents=True, exist_ok=True)
    (config.EVIDENCIAS / "ia_por_perfil.md").write_text("\n".join(linhas), encoding="utf-8")


if __name__ == "__main__":
    main()

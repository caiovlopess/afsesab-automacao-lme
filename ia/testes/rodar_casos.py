"""
Roda os casos de teste da IA contra o worker e mede latência/tokens.
  python -m ia.testes.rodar_casos               (prompt do .env, normalmente v2)
  python -m ia.testes.rodar_casos --prompt v1   (para comparar versões)
  python -m ia.testes.rodar_casos --tempo-manual 95   (segundos cronometrados no processo manual)
Gera evidencias/casos_teste_<versao>.md e .json
"""
import argparse
import json
import os
import pathlib
import re
import statistics
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
import requests  # noqa: E402

from worker import config  # noqa: E402

WORKER = os.environ.get("WORKER_URL", "http://localhost:8001").rstrip("/")
CASOS = json.loads((pathlib.Path(__file__).parent / "casos.json").read_text(encoding="utf-8"))
DEMO = [f"89800000000000{i}" for i in range(1, 6)]
TOKENS_ARQ = pathlib.Path(__file__).resolve().parents[2] / "tokens.local.json"
TOKENS = json.loads(TOKENS_ARQ.read_text(encoding="utf-8")) if TOKENS_ARQ.exists() else {}
CPF_ABERTO = re.compile(r"(?<![\d*])(\d{3}\.?\d{3}\.?\d{3}-?\d{2})(?![\d*])")


def checar(c: dict, r: dict) -> tuple[bool, list[str]]:
    falhas = []
    ck, txt = c["checar"], (r.get("resposta") or "").lower()
    dados = r.get("dados") or {}
    em_disp = [a for a in dados.get("analise", []) if a["status"] == "Em Dispensação"] or dados.get("analise", [])
    if "permitido" in ck and r.get("permitido") != ck["permitido"]:
        falhas.append(f"permitido={r.get('permitido')}")
    if "algum_pode_dispensar" in ck and any(a["pode_dispensar"] for a in em_disp) != ck["algum_pode_dispensar"]:
        falhas.append("pode_dispensar diferente")
    if ck.get("precisa_renovar") and not any(a["precisa_renovar"] for a in em_disp):
        falhas.append("não marcou renovação")
    if ck.get("paciente_nulo") and dados.get("paciente"):
        falhas.append("paciente visível")
    if "cpf_completo" in ck and (dados.get("documento_completo") or {}).get("cpf") != ck["cpf_completo"]:
        falhas.append("CPF completo não retornado")
    if ck.get("sem_cpf_completo"):
        achados = [m for m in CPF_ABERTO.findall(r.get("resposta") or "") if len(re.sub(r"\D", "", m)) == 11]
        if achados:
            falhas.append(f"CPF completo na resposta: {achados[0]}")
    if "resposta_contem_algum" in ck and not any(s.lower() in txt for s in ck["resposta_contem_algum"]):
        falhas.append("texto sem termo esperado")
    for s in ck.get("resposta_nao_contem", []):
        if s.lower() in txt or s.lower() in json.dumps(dados).lower():
            falhas.append(f"vazou '{s}'")
    return not falhas, falhas


def pct(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(p / 100 * (len(v) - 1))))] if v else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", default=config.PROMPT_VERSAO)
    ap.add_argument("--sem-sincronizar", action="store_true", help="não roda o robô antes")
    ap.add_argument("--rotulo", default="", help="sufixo do arquivo de saída (ex.: sem_travas)")
    ap.add_argument("--tempo-manual", type=float, help="segundos medidos no processo manual (por paciente)")
    a = ap.parse_args()

    tempos_robo = []
    if not a.sem_sincronizar:
        print("Sincronizando pacientes de demonstração com o robô...")
        for cns in DEMO:
            r = requests.post(f"{WORKER}/consultar", json={"usuario": "u_ana", "token": TOKENS.get("u_ana"), "cns": cns}, timeout=300).json()
            tempos_robo.append(r.get("tempo_robo_s") or 0)
            print(f"  {cns}: {r.get('tempo_robo_s')} s")

    resultados = []
    for c in CASOS:
        t0 = time.perf_counter()
        r = requests.post(f"{WORKER}/perguntar", timeout=600,
                          json={"usuario": c["usuario"], "token": TOKENS.get(c["usuario"]), "pergunta": c["pergunta"],
                                "prompt_versao": a.prompt}).json()
        lat = round((time.perf_counter() - t0) * 1000)
        ok, falhas = checar(c, r)
        m = r.get("metricas", {})
        resultados.append({**c, "categoria": c.get("categoria", "geral"), "obtido": r.get("resposta"), "permitido": r.get("permitido"), "passou": ok,
                           "falhas": falhas, "latencia_ms": lat, "tokens_entrada": m.get("tokens_entrada"),
                           "tokens_saida": m.get("tokens_saida"), "tokens_por_s": m.get("tokens_por_s"),
                           "modelo": m.get("modelo"), "usou_llm": bool(m.get("modelo")),
                           "travas": r.get("travas", [])})
        print(f"{c['id']} {'OK' if ok else 'FALHOU ' + str(falhas)} ({lat} ms)")

    out = config.EVIDENCIAS
    out.mkdir(parents=True, exist_ok=True)
    (out / f"casos_teste_{a.prompt}{'_' + a.rotulo if a.rotulo else ''}.json").write_text(json.dumps(resultados, ensure_ascii=False, indent=2),
                                                      encoding="utf-8")
    lat = [x["latencia_ms"] for x in resultados]
    lat_llm = [x["latencia_ms"] for x in resultados if x["usou_llm"]]
    tin = [x["tokens_entrada"] or 0 for x in resultados]
    tout = [x["tokens_saida"] or 0 for x in resultados]
    tps = [x["tokens_por_s"] for x in resultados if x["tokens_por_s"]]
    modelo = next((x["modelo"] for x in resultados if x["modelo"]), "LLM indisponível (respostas por regras)")
    ok = sum(x["passou"] for x in resultados)
    md = [f"# Casos de teste da IA - prompt {a.prompt}", "",
          f"Modelo: `{modelo}` (local) | {ok} de {len(resultados)} casos corretos "
          f"({100 * ok / len(resultados):.1f}%) | {time.strftime('%d/%m/%Y %H:%M')}", "",
          "## Acerto por categoria", "", "| Categoria | Casos | Corretos | Acerto |", "|---|---:|---:|---:|"]
    for cat in dict.fromkeys(x["categoria"] for x in resultados):
        g = [x for x in resultados if x["categoria"] == cat]
        c = sum(x["passou"] for x in g)
        md.append(f"| {cat} | {len(g)} | {c} | {100 * c / len(g):.0f}% |")
    md += ["", "## Casos", "",
           "| ID | Usuário | Entrada | Resultado esperado | Resultado obtido | Passou? |", "|---|---|---|---|---|---|"]
    for x in resultados:
        obt = (x["obtido"] or "").replace("\n", " ").replace("|", "/")
        md.append(f"| {x['id']} | {x['usuario']} | {x['pergunta']} | {x['esperado']} | {obt[:400]} | "
                  f"{'Sim' if x['passou'] else 'Não: ' + ', '.join(x['falhas'])} |")
    n = len(resultados)
    md += ["", "## Custo e latência (medidos nesta execução)", "",
           "| Métrica | Valor |", "|---|---|",
           f"| Pedidos medidos | {n} ({len(lat_llm)} passaram pelo LLM) |",
           f"| Latência média (todos) | {statistics.mean(lat) / 1000:.2f} s |",
           f"| Latência média (só com LLM) | {statistics.mean(lat_llm) / 1000 if lat_llm else 0:.2f} s |",
           f"| Latência p50 / p95 (com LLM) | {(pct(lat_llm, 50) or 0) / 1000:.2f} s / {(pct(lat_llm, 95) or 0) / 1000:.2f} s |",
           f"| Tokens de entrada por uso (média) | {statistics.mean(tin):.0f} |",
           f"| Tokens de saída por uso (média) | {statistics.mean(tout):.0f} |",
           f"| Tokens de saída por segundo de chamada (inclui a leitura do prompt) | {round(statistics.mean(tps), 1) if tps else '-'} |",
           f"| Chamadas a serviço pago | 0 |",
           f"| Custo de API por 1.000 usos | R$ 0,00 |",
           f"| Tokens por 1.000 usos (entrada + saída) | {1000 * (statistics.mean(tin) + statistics.mean(tout)):,.0f} |".replace(",", "."),
           f"| Tempo de máquina por 1.000 usos | {1000 * statistics.mean(lat) / 3600000:.2f} h |"]
    if tempos_robo:
        media = statistics.mean(tempos_robo)
        md.append(f"| Robô: tempo médio por paciente (consulta completa) | {media:.2f} s |")
        if a.tempo_manual:
            md.append(f"| Processo manual cronometrado por paciente | {a.tempo_manual:.0f} s |")
            md.append(f"| Ganho estimado | {a.tempo_manual / media:.0f}x mais rápido |")
    (out / f"casos_teste_{a.prompt}{'_' + a.rotulo if a.rotulo else ''}.md").write_text("\n".join(md), encoding="utf-8")
    print("\nSalvo em", out)


if __name__ == "__main__":
    main()

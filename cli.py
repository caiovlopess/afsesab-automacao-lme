"""
Interface de linha de comando do atendente/farmacêutico (não é site nem app web).
Por padrão chama os fluxos do n8n; com --direto chama o worker sem passar pelo n8n.

Exemplos:
  python cli.py consultar  --usuario u_ana   --cns 898000000000001
  python cli.py lote       --usuario u_ana   --cns 898000000000001 898000000000002 898000000000003
  python cli.py perguntar  --usuario u_ana   "A LME do CNS 898000000000001 pode ser dispensada?"
  python cli.py propor     --usuario u_ana   --cns 898000000000001
  python cli.py propostas  --usuario u_carla
  python cli.py aprovar    --usuario u_carla --proposta 1
  python cli.py rejeitar   --usuario u_carla --proposta 1
  python cli.py auditoria  --usuario u_davi
Usuários de demonstração: u_ana (atendente, unid. 1), u_bruno (atendente, unid. 2),
u_carla (farmacêutica, unid. 1), u_davi (auditor), u_eva (sem perfil).
"""
import argparse
import json
import os
import sys

import requests

from worker.config import carregar_env

carregar_env()
N8N = os.environ.get("N8N_URL", "http://localhost:5678/webhook").rstrip("/")
ARQ_TOKENS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tokens.local.json")


def token_de(usuario: str) -> str | None:
    """Token pessoal do usuário (gerado por scripts/criar_tokens.py)."""
    try:
        with open(ARQ_TOKENS, encoding="utf-8") as f:
            return json.load(f).get(usuario)
    except FileNotFoundError:
        return None
WORKER = os.environ.get("WORKER_URL", "http://localhost:8001").rstrip("/")

ROTAS = {  # comando: (webhook n8n, rota do worker)
    "consultar": ("lme-consulta", "/consultar"),
    "lote": ("lme-lote", None),
    "perguntar": ("ia-pergunta", "/perguntar"),
    "propor": ("baixa-propor", "/baixa/propor"),
    "propostas": ("baixa-pendentes", "/baixa/pendentes"),
    "aprovar": ("baixa-decidir", "/baixa/decidir"),
    "rejeitar": ("baixa-decidir", "/baixa/decidir"),
    "auditoria": ("auditoria", "/auditoria"),
}


def chamar(cmd: str, corpo: dict, direto: bool):
    hook, rota = ROTAS[cmd]
    if direto and cmd == "lote":
        return [chamar("consultar", {"usuario": corpo["usuario"], "token": corpo["token"], "cns": c}, True)
                for c in corpo["cns"]]
    url = f"{WORKER}{rota}" if direto else f"{N8N}/{hook}"
    try:
        r = requests.post(url, json=corpo, timeout=600)
    except requests.ConnectionError:
        alvo = "worker (porta 8001)" if direto else "n8n (porta 5678) - o fluxo está ativo/publicado? ou use --direto"
        sys.exit(f"Não consegui conectar no {alvo}: {url}")
    try:
        return r.json()
    except ValueError:
        return {"erro": f"HTTP {r.status_code}", "texto": r.text[:500]}


def negado(d) -> str | None:
    if isinstance(d, dict):
        if d.get("permitido") is False and "resposta" not in d:
            return d.get("erro")
        if isinstance(d.get("detail"), dict):
            return d["detail"].get("erro")
        if isinstance(d.get("detail"), str):
            return d["detail"]
    return None


def mostrar_analise(d: dict):
    pac = d.get("paciente")
    if not pac:
        print("  Paciente não encontrado na sua unidade.")
        return
    cpf = pac.get("cpf") or pac.get("cpf_mascarado")
    cns = pac.get("cns") or pac.get("cns_mascarado")
    print(f"  Paciente: {pac['nome']}  |  CPF: {cpf}  |  CNS: {cns}  |  Nasc.: {pac['data_nasc']}")
    for a in d.get("analise", []):
        marca = "PODE DISPENSAR" if a["pode_dispensar"] else "não dispensar"
        print(f"  - APAC {a['apac']} [{a['status']}] {a['vig_inicio']} a {a['vig_fim']}")
        print(f"      {a['medicamento']}")
        if a["vigente"]:
            print(f"      mês {a['mes_atual']}/3 | autorizado {a['autorizado_mes_atual']} | "
                  f"já dispensado {a['dispensado_mes_atual']} | saldo {a['saldo_mes_atual']} -> {marca}")
        print(f"      motivo: {a['motivo']}" + ("  | ATENÇÃO: iniciar renovação" if a["precisa_renovar"] else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comando", choices=ROTAS.keys())
    ap.add_argument("texto", nargs="?", help="pergunta (para 'perguntar')")
    ap.add_argument("--usuario", required=True)
    ap.add_argument("--cns", nargs="*")
    ap.add_argument("--cpf")
    ap.add_argument("--rme", action="store_true", help="também lê o RME (só farmacêutico recebe o texto)")
    ap.add_argument("--proposta", type=int)
    ap.add_argument("--prompt", help="versão do prompt (v1/v2)")
    ap.add_argument("--direto", action="store_true", help="chama o worker direto, sem n8n")
    ap.add_argument("--json", action="store_true", help="mostra a resposta completa em JSON")
    ap.add_argument("--token", help="token pessoal (padrão: o do usuário em tokens.local.json)")
    a = ap.parse_args()

    c = a.comando
    corpo = {"usuario": a.usuario, "token": a.token or token_de(a.usuario)}
    if c in ("consultar", "propor"):
        if not (a.cns or a.cpf):
            sys.exit("Informe --cns ou --cpf")
        corpo.update({"cns": a.cns[0] if a.cns else None, "cpf": a.cpf, "rme": a.rme})
    elif c == "lote":
        corpo["cns"] = a.cns or []
    elif c == "perguntar":
        corpo.update({"pergunta": a.texto or "", "prompt_versao": a.prompt})
    elif c in ("aprovar", "rejeitar"):
        corpo.update({"proposta_id": a.proposta, "aprovar": c == "aprovar"})

    d = chamar(c, corpo, a.direto)
    if a.json:
        print(json.dumps(d, ensure_ascii=False, indent=2, default=str))
        return
    erro = negado(d)
    if erro:
        print(f"[NEGADO] {erro}")
        return
    if c == "consultar":
        print(f"[{d.get('perfil')}] consulta feita pelo robô em {d.get('tempo_robo_s')} s")
        mostrar_analise(d)
        for t in d.get("rme_texto", []):
            print("\n--- RME ---\n" + t)
    elif c == "lote":
        itens = d if isinstance(d, list) else d.get("pacientes", [])
        if isinstance(d, dict):
            print(f"{d.get('total')} pacientes em {d.get('tempo_total_robo_s')} s de robô")
        for it in itens:
            if isinstance(it, dict) and "analise" in it:
                mostrar_analise(it)
            elif isinstance(it, dict) and "lmes" in it:
                print(f"\n  {it['paciente'] or 'não encontrado'} ({it['tempo_robo_s']} s)")
                for l in it["lmes"]:
                    print(f"    APAC {l['apac']} {l['medicamento'][:40]} | mês {l['mes']} | saldo {l['saldo']} | "
                          f"{'PODE DISPENSAR' if l['pode_dispensar'] else 'não'} - {l['motivo']}"
                          + (" | RENOVAR" if l['renovar'] else ""))
                if not it["lmes"]:
                    print("    nenhuma LME em dispensação")
            else:
                print(" ", json.dumps(it, ensure_ascii=False))
    elif c == "perguntar":
        print(d.get("resposta"))
        m = d.get("metricas", {})
        print(f"\n(perfil: {d.get('perfil')} | permitido: {d.get('permitido')} | prompt {m.get('prompt_versao')} | "
              f"{m.get('latencia_total_ms')} ms | tokens {m.get('tokens_entrada')}/{m.get('tokens_saida')})")
    elif c == "propor":
        for p in d.get("propostas_criadas", []):
            print(f"Proposta #{p['id']} criada: {p['quantidade']}x {p['medicamento']} (mês {p['mes_ref']}) "
                  f"- aguardando farmacêutico")
        for p in d.get("nao_propostas", []):
            print(f"Sem proposta para {p['medicamento']}: {p['motivo']}")
    elif c == "propostas":
        for p in d.get("propostas", []):
            print(f"#{p['id']:<4} {p['status']:<10} {p['quantidade']}x {p['medicamento'][:45]:<45} "
                  f"mês {p['mes_ref']} | propôs {p['proposto_por']} | decidiu {p['decidido_por'] or '-'} "
                  f"| {p['detalhe'] or ''}")
    elif c in ("aprovar", "rejeitar"):
        print(f"Proposta #{d['proposta']['id']}: {d['proposta']['status']} por {d['proposta']['decidido_por']}")
        if d.get("execucao"):
            e = d["execucao"]
            print(("Baixa feita no sistema: " if e["ok"] else "Baixa NÃO realizada: ") + e["mensagem"])
    elif c == "auditoria":
        for r in reversed(d.get("registros", [])):
            print(f"{r['id']:>4} {str(r['quando'])[:19]} sessão={r['usuario_sessao']:<13} "
                  f"pedido_por={r['usuario_efetivo']:<13} {r['acao']:<18} "
                  f"{'PERMITIDO' if r['permitido'] else 'NEGADO':<9} {(r['pergunta'] or '')[:60]}")


if __name__ == "__main__":
    main()

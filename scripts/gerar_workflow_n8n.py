"""Gera n8n/lme_workflow.json (rode de novo se mudar algum endpoint)."""
import json
import pathlib
import uuid

WORKER = "http://worker:8001"
nodes, conns = [], {}


def nid():
    return str(uuid.uuid4())


def add(node):
    node.setdefault("id", nid())
    nodes.append(node)
    return node["name"]


def liga(a, b):
    conns.setdefault(a, {"main": [[]]})["main"][0].append({"node": b, "type": "main", "index": 0})


def webhook(nome, path, y):
    return add({"name": nome, "type": "n8n-nodes-base.webhook", "typeVersion": 2, "position": [0, y],
                "webhookId": nid(),
                "parameters": {"httpMethod": "POST", "path": path, "responseMode": "responseNode", "options": {}}})


def http(nome, rota, y, x=260, corpo="={{ JSON.stringify($json.body) }}"):
    return add({"name": nome, "type": "n8n-nodes-base.httpRequest", "typeVersion": 4.2, "position": [x, y],
                "parameters": {"method": "POST", "url": WORKER + rota, "sendBody": True, "specifyBody": "json",
                               "jsonBody": corpo,
                               "options": {"timeout": 300000, "response": {"response": {"neverError": True}}}}})


def responder(nome, y, x=520):
    return add({"name": nome, "type": "n8n-nodes-base.respondToWebhook", "typeVersion": 1.1, "position": [x, y],
                "parameters": {"respondWith": "json", "responseBody": "={{ JSON.stringify($json) }}", "options": {}}})


def code(nome, js, y, x):
    return add({"name": nome, "type": "n8n-nodes-base.code", "typeVersion": 2, "position": [x, y],
                "parameters": {"jsCode": js}})


simples = [
    ("Consulta LME", "lme-consulta", "/consultar"),
    ("Pergunta IA", "ia-pergunta", "/perguntar"),
    ("Propor baixa", "baixa-propor", "/baixa/propor"),
    ("Listar propostas", "baixa-pendentes", "/baixa/pendentes"),
    ("Decidir baixa", "baixa-decidir", "/baixa/decidir"),
    ("Auditoria", "auditoria", "/auditoria"),
]
for i, (titulo, path, rota) in enumerate(simples):
    y = i * 200
    w = webhook(f"Webhook: {titulo}", path, y)
    h = http(f"Worker: {titulo}", rota, y)
    r = responder(f"Responder: {titulo}", y)
    liga(w, h)
    liga(h, r)

# Lote: vários CNS de uma vez (o grande ganho de tempo frente ao processo manual)
y = len(simples) * 200
w = webhook("Webhook: Lote de pacientes", "lme-lote", y)
s = code("Separar CNS", """const b = $input.first().json.body;
const lista = Array.isArray(b.cns) ? b.cns : String(b.cns).split(/[\\s,;]+/);
return lista.filter(c => c).map(c => ({ json: { usuario: b.usuario, token: b.token, cns: c } }));""", y, 220)
h = http("Worker: Consultar cada CNS", "/consultar", y, x=440,
         corpo="={{ JSON.stringify({ usuario: $json.usuario, token: $json.token, cns: $json.cns }) }}")
a = code("Resumo do lote", """const itens = $input.all().map(i => i.json);
const linhas = itens.map(r => {
  if (r.permitido === false || r.detail) return { erro: (r.detail && r.detail.erro) || r.erro || r.detail };
  const vig = (r.analise || []).filter(a => a.status === 'Em Dispensação');
  return {
    paciente: r.paciente ? r.paciente.nome : null,
    encontrado: r.encontrado_no_sistema,
    tempo_robo_s: r.tempo_robo_s,
    lmes: vig.map(a => ({ apac: a.apac, medicamento: a.medicamento, mes: a.mes_atual,
                          saldo: a.saldo_mes_atual, pode_dispensar: a.pode_dispensar, motivo: a.motivo,
                          renovar: a.precisa_renovar })),
  };
});
const tempo = itens.reduce((s, r) => s + (r.tempo_robo_s || 0), 0);
return [{ json: { total: itens.length, tempo_total_robo_s: Math.round(tempo * 100) / 100, pacientes: linhas } }];""",
         y, 660)
r = responder("Responder: Lote", y, x=880)
liga(w, s)
liga(s, h)
liga(h, a)
liga(a, r)

wf = {"id": "lmeAutomacao0001", "name": "LME - Automação (projeto IA + Segurança)", "nodes": nodes,
      "connections": conns, "active": False, "settings": {"executionOrder": "v1"}, "pinData": {}}
saida = pathlib.Path(__file__).resolve().parents[1] / "n8n" / "lme_workflow.json"
saida.write_text(json.dumps(wf, ensure_ascii=False, indent=2), encoding="utf-8")
print("gerado", saida)

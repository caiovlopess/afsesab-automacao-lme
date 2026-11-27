"""
Compara 4 configurações na tarefa de extração (texto da tela/recibo da LME -> JSON):

  1. modelo base
  2. modelo base + RAG
  3. modelo ajustado (LoRA)
  4. modelo ajustado + RAG

RAG aqui = recuperar, por similaridade TF-IDF, os 2 trechos mais parecidos do guia de
extração (ia/base_conhecimento/guia_extracao_lme.md) e o exemplo de treino mais
parecido, e colocar isso no prompt.

  python -m ia.finetune.avaliar --n 30
Gera evidencias/finetune_comparacao.md e .json
"""
import argparse
import json
import pathlib
import re
import time

import torch
from peft import PeftModel
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from transformers import AutoModelForCausalLM, AutoTokenizer

from ia.finetune.gerar_dados import INSTRUCAO
from ia.finetune.treinar_lora import BASE, MODELO_BASE
from worker import config

CAMPOS = ["apac", "vig_inicio", "vig_fim", "status", "medicamento", "autorizado_mes", "dispensado_mes"]
GUIA = pathlib.Path(__file__).resolve().parents[1] / "base_conhecimento" / "guia_extracao_lme.md"


class Recuperador:
    """TF-IDF sobre as seções do guia e sobre os exemplos de treino."""

    def __init__(self, treino: list[dict]):
        secoes = re.split(r"\n(?=## )", GUIA.read_text(encoding="utf-8"))
        self.secoes = [s.strip() for s in secoes if s.startswith("## ")]
        self.treino = treino
        self.vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
        self.vec.fit([*self.secoes, *(t["texto"] for t in treino)])
        self.m_secoes = self.vec.transform(self.secoes)
        self.m_treino = self.vec.transform([t["texto"] for t in treino])

    def contexto(self, texto: str) -> str:
        q = self.vec.transform([texto])
        top = cosine_similarity(q, self.m_secoes)[0].argsort()[::-1][:2]
        ex = self.treino[int(cosine_similarity(q, self.m_treino)[0].argmax())]
        return ("GUIA (trechos recuperados):\n" + "\n\n".join(self.secoes[i] for i in top)
                + "\n\nEXEMPLO PARECIDO:\nTexto:\n" + ex["texto"] + "\nJSON:\n"
                + json.dumps(ex["saida"], ensure_ascii=False))


def prompt(tok, texto: str, ctx: str | None) -> str:
    sistema = INSTRUCAO + ("\n\n" + ctx if ctx else "")
    msgs = [{"role": "system", "content": sistema}, {"role": "user", "content": texto}]
    return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)


def extrair_json(txt: str):
    m = re.search(r"\{.*\}", txt, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def normal(v):
    return v.strip().upper() if isinstance(v, str) else v


def avaliar(modelo, tok, dados, disp, nome, rec: Recuperador | None):
    acertos_campo = {c: 0 for c in CAMPOS}
    json_ok = exato = 0
    lat, tin, tout, exemplos = [], [], [], []
    for i, d in enumerate(dados, 1):
        p = prompt(tok, d["texto"], rec.contexto(d["texto"]) if rec else None)
        ids = tok(p, return_tensors="pt").to(disp)
        t0 = time.perf_counter()
        with torch.no_grad():
            out = modelo.generate(**ids, max_new_tokens=220, do_sample=False, pad_token_id=tok.eos_token_id)
        lat.append(time.perf_counter() - t0)
        n_in, n_out = ids["input_ids"].shape[1], out.shape[1] - ids["input_ids"].shape[1]
        tin.append(n_in)
        tout.append(n_out)
        txt = tok.decode(out[0][n_in:], skip_special_tokens=True)
        j = extrair_json(txt)
        ac = {}
        if isinstance(j, dict):
            json_ok += 1
            for c in CAMPOS:
                ac[c] = normal(j.get(c)) == normal(d["saida"][c])
                acertos_campo[c] += ac[c]
            exato += all(ac.values())
        if len(exemplos) < 2:
            exemplos.append({"esperado": d["saida"], "obtido": txt[:500]})
        print(f"[{nome}] {i}/{len(dados)} json={'ok' if j else 'inválido'} acertos={sum(ac.values()) if ac else 0}/7 "
              f"{lat[-1]:.1f}s", flush=True)
    n = len(dados)
    return {"config": nome, "n": n,
            "json_valido_pct": round(100 * json_ok / n, 1),
            "registro_correto_pct": round(100 * exato / n, 1),
            "acerto_campos_pct": round(100 * sum(acertos_campo.values()) / (n * len(CAMPOS)), 1),
            "acerto_por_campo_pct": {c: round(100 * v / n, 1) for c, v in acertos_campo.items()},
            "latencia_media_s": round(sum(lat) / n, 2),
            "tokens_entrada_medio": round(sum(tin) / n), "tokens_saida_medio": round(sum(tout) / n),
            "horas_maquina_por_1000": round(1000 * sum(lat) / n / 3600, 2),
            "exemplos": exemplos}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--modelo", default=MODELO_BASE)
    a = ap.parse_args()
    torch.manual_seed(0)
    disp = "cuda" if torch.cuda.is_available() else "cpu"
    treino = [json.loads(l) for l in open(BASE / "dados" / "treino.jsonl", encoding="utf-8")]
    dados = [json.loads(l) for l in open(BASE / "dados" / "teste.jsonl", encoding="utf-8")][: a.n]
    rec = Recuperador(treino)
    tok = AutoTokenizer.from_pretrained(a.modelo)
    base = AutoModelForCausalLM.from_pretrained(a.modelo, torch_dtype=torch.float32).to(disp).eval()
    r = [avaliar(base, tok, dados, disp, "base", None),
         avaliar(base, tok, dados, disp, "base + RAG", rec)]
    ft = PeftModel.from_pretrained(base, BASE / "saida" / "adapter").to(disp).eval()
    r += [avaliar(ft, tok, dados, disp, "ajustado (LoRA)", None),
          avaliar(ft, tok, dados, disp, "ajustado + RAG", rec)]
    info = json.loads((BASE / "saida" / "treino_info.json").read_text(encoding="utf-8"))

    out = config.EVIDENCIAS
    out.mkdir(parents=True, exist_ok=True)
    (out / "finetune_comparacao.json").write_text(json.dumps({"treino": info, "resultados": r, "dispositivo": disp},
                                                             ensure_ascii=False, indent=2), encoding="utf-8")
    md = ["# Fine-tuning: base x base+RAG x ajustado x ajustado+RAG", "",
          f"Modelo base: `{info['modelo_base']}` | LoRA r=16 | treino: {info['exemplos']} exemplos, {info['epocas']} época(s), "
          f"{info['tempo_treino_s']} s em {info['dispositivo']} | perda {info['perda_inicial']} -> {info['perda_final']}",
          f"Teste: {a.n} exemplos que o modelo não viu | custo de API: R$ 0,00 em todas (modelo local)", "",
          "| Configuração | JSON válido | Registro 100% certo | Acerto por campo | Latência média | Tokens entrada / saída | Horas de máquina por 1.000 |",
          "|---|---:|---:|---:|---:|---:|---:|"]
    for x in r:
        md.append(f"| {x['config']} | {x['json_valido_pct']}% | {x['registro_correto_pct']}% | {x['acerto_campos_pct']}% | "
                  f"{x['latencia_media_s']} s | {x['tokens_entrada_medio']} / {x['tokens_saida_medio']} | "
                  f"{x['horas_maquina_por_1000']} h |")
    md += ["", "Acerto por campo:", "", "| Campo | " + " | ".join(x["config"] for x in r) + " |",
           "|---|" + "---:|" * len(r)]
    for c in CAMPOS:
        md.append(f"| {c} | " + " | ".join(f"{x['acerto_por_campo_pct'][c]}%" for x in r) + " |")
    (out / "finetune_comparacao.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()

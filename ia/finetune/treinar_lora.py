"""
Fine-tuning com LoRA de um modelo pequeno (Qwen2.5-0.5B-Instruct) para a extração de LME.
Roda em CPU (lento, ~20-40 min com 400 exemplos) ou GPU/Colab (poucos minutos).

  pip install -r ia/finetune/requirements.txt
  python -m ia.finetune.gerar_dados
  python -m ia.finetune.treinar_lora --epocas 1
  python -m ia.finetune.avaliar
"""
import argparse
import csv
import json
import pathlib
import random
import time

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

from ia.finetune.gerar_dados import INSTRUCAO

BASE = pathlib.Path(__file__).parent
MODELO_BASE = "Qwen/Qwen2.5-0.5B-Instruct"


def montar(tok, texto: str, saida: dict | None):
    msgs = [{"role": "system", "content": INSTRUCAO}, {"role": "user", "content": texto}]
    prompt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    if saida is None:
        return prompt
    return prompt, json.dumps(saida, ensure_ascii=False) + tok.eos_token


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelo", default=MODELO_BASE)
    ap.add_argument("--epocas", type=int, default=1)
    ap.add_argument("--max-exemplos", type=int, default=400)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--acumular", type=int, default=4)
    a = ap.parse_args()

    torch.manual_seed(0)
    disp = "cuda" if torch.cuda.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(a.modelo)
    modelo = AutoModelForCausalLM.from_pretrained(a.modelo, torch_dtype=torch.float32).to(disp)
    modelo = get_peft_model(modelo, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM",
                                               target_modules=["q_proj", "k_proj", "v_proj", "o_proj"]))
    modelo.print_trainable_parameters()

    dados = [json.loads(l) for l in open(BASE / "dados" / "treino.jsonl", encoding="utf-8")][: a.max_exemplos]
    exemplos = []
    for d in dados:
        prompt, resposta = montar(tok, d["texto"], d["saida"])
        p_ids = tok(prompt, add_special_tokens=False)["input_ids"]
        r_ids = tok(resposta, add_special_tokens=False)["input_ids"]
        ids = (p_ids + r_ids)[:768]
        labels = ([-100] * len(p_ids) + r_ids)[:768]   # só a resposta conta na perda
        exemplos.append((torch.tensor([ids]), torch.tensor([labels])))

    opt = torch.optim.AdamW([p for p in modelo.parameters() if p.requires_grad], lr=a.lr)
    modelo.train()
    log, passo, t0 = [], 0, time.time()
    total = len(exemplos) * a.epocas
    for ep in range(a.epocas):
        random.Random(ep).shuffle(exemplos)
        for i, (ids, labels) in enumerate(exemplos):
            perda = modelo(input_ids=ids.to(disp), labels=labels.to(disp)).loss / a.acumular
            perda.backward()
            if (i + 1) % a.acumular == 0 or i == len(exemplos) - 1:
                opt.step()
                opt.zero_grad()
            passo += 1
            log.append({"passo": passo, "epoca": ep + 1, "perda": round(perda.item() * a.acumular, 4)})
            if passo % 20 == 0:
                media = sum(x["perda"] for x in log[-20:]) / 20
                print(f"passo {passo}/{total}  perda média {media:.4f}  ({time.time() - t0:.0f}s)")
    saida = BASE / "saida" / "adapter"
    modelo.save_pretrained(saida)
    tok.save_pretrained(saida)
    with open(BASE / "saida" / "perda_treino.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["passo", "epoca", "perda"])
        w.writeheader()
        w.writerows(log)
    info = {"modelo_base": a.modelo, "exemplos": len(exemplos), "epocas": a.epocas, "lr": a.lr,
            "lora": {"r": 16, "alpha": 32, "alvos": ["q_proj", "k_proj", "v_proj", "o_proj"]},
            "dispositivo": disp, "tempo_treino_s": round(time.time() - t0),
            "perda_inicial": round(sum(x["perda"] for x in log[:20]) / min(20, len(log)), 4),
            "perda_final": round(sum(x["perda"] for x in log[-20:]) / min(20, len(log)), 4)}
    (BASE / "saida" / "treino_info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()

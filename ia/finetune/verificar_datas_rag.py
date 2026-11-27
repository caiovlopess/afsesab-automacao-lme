"""Confere, nos 12 primeiros exemplos de teste, de onde vieram as datas erradas do modelo ajustado + RAG.
  python -m ia.finetune.verificar_datas_rag
"""
import json, torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer
from ia.finetune.avaliar import Recuperador, prompt, extrair_json, BASE, MODELO_BASE
treino=[json.loads(l) for l in open(BASE/"dados"/"treino.jsonl")]
teste=[json.loads(l) for l in open(BASE/"dados"/"teste.jsonl")][:12]
rec=Recuperador(treino)
tok=AutoTokenizer.from_pretrained(MODELO_BASE)
m=PeftModel.from_pretrained(AutoModelForCausalLM.from_pretrained(MODELO_BASE,torch_dtype=torch.float32),BASE/"saida"/"adapter").eval()
from sklearn.metrics.pairwise import cosine_similarity
for d in teste:
    ctx=rec.contexto(d["texto"])
    q=rec.vec.transform([d["texto"]]); ex=treino[int(cosine_similarity(q,rec.m_treino)[0].argmax())]
    ids=tok(prompt(tok,d["texto"],ctx),return_tensors="pt")
    with torch.no_grad(): out=m.generate(**ids,max_new_tokens=220,do_sample=False,pad_token_id=tok.eos_token_id)
    j=extrair_json(tok.decode(out[0][ids["input_ids"].shape[1]:],skip_special_tokens=True)) or {}
    for c in ("vig_inicio","vig_fim"):
        if j.get(c)!=d["saida"][c]:
            print(c,"esperado",d["saida"][c],"obtido",j.get(c),"exemplo_recuperado",ex["saida"][c], "COPIOU" if j.get(c)==ex["saida"][c] else "")
print("fim")

"""Cliente do Ollama (LLM local: nenhum dado sai da máquina, custo de API = R$ 0)."""
import time

import requests

from worker import config


class LLMIndisponivel(RuntimeError):
    pass


def chat(mensagens: list[dict], modelo: str | None = None, temperatura: float = 0.1) -> dict:
    t0 = time.perf_counter()
    try:
        r = requests.post(f"{config.OLLAMA_URL}/api/chat", timeout=300, json={
            "model": modelo or config.LLM_MODELO, "messages": mensagens, "stream": False,
            "options": {"temperature": temperatura, "num_ctx": 4096}})
        r.raise_for_status()
    except requests.RequestException as e:
        raise LLMIndisponivel(f"Ollama indisponível em {config.OLLAMA_URL}: {e}") from e
    j = r.json()
    return {
        "texto": j["message"]["content"].strip(),
        "modelo": j.get("model"),
        "latencia_ms": round((time.perf_counter() - t0) * 1000),
        "tokens_entrada": j.get("prompt_eval_count"),
        "tokens_saida": j.get("eval_count"),
        "tokens_por_s": round(j["eval_count"] / (j["eval_duration"] / 1e9), 1) if j.get("eval_duration") else None,
    }


def embed(texto: str) -> list[float]:
    try:
        r = requests.post(f"{config.OLLAMA_URL}/api/embed", timeout=120,
                          json={"model": config.EMBED_MODELO, "input": texto})
        if r.status_code == 404:  # versões antigas do Ollama
            r = requests.post(f"{config.OLLAMA_URL}/api/embeddings", timeout=120,
                              json={"model": config.EMBED_MODELO, "prompt": texto})
            r.raise_for_status()
            return r.json()["embedding"]
        r.raise_for_status()
        return r.json()["embeddings"][0]
    except requests.RequestException as e:
        raise LLMIndisponivel(f"Embeddings indisponíveis: {e}") from e

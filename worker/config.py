"""Configuração lida do ambiente / arquivo .env (o .env NUNCA vai para o git)."""
import os
import pathlib

RAIZ = pathlib.Path(__file__).resolve().parents[1]


def carregar_env(caminho: pathlib.Path | None = None) -> None:
    """Carrega KEY=VALUE do .env sem sobrescrever variáveis já definidas."""
    arq = caminho or RAIZ / ".env"
    if not arq.exists():
        return
    for linha in arq.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        k, v = linha.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


carregar_env()


def env(nome: str, padrao: str | None = None) -> str:
    v = os.environ.get(nome, padrao)
    if v is None:
        raise RuntimeError(f"Variável de ambiente {nome} não definida (veja .env.example)")
    return v


DB_HOST = env("DB_HOST", "localhost")
DB_PORT = int(env("DB_PORT", "5432"))
DB_NAME = env("DB_NAME", "farmacia")

OLLAMA_URL = env("OLLAMA_URL", "http://localhost:11434")
LLM_MODELO = env("LLM_MODELO", "qwen2.5:3b")
EMBED_MODELO = env("EMBED_MODELO", "nomic-embed-text")
PROMPT_VERSAO = env("PROMPT_VERSAO", "v3")

SIM_URL = env("SIM_URL", "http://localhost:8080")
ROBO_HEADLESS = env("ROBO_HEADLESS", "1") == "1"
ROBO_GRAVAR_VIDEO = env("ROBO_GRAVAR_VIDEO", "0") == "1"
ROBO_SLOW_MO = int(env("ROBO_SLOW_MO", "0"))
EVIDENCIAS = pathlib.Path(env("EVIDENCIAS_DIR", str(RAIZ / "evidencias")))

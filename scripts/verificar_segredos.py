"""
Confere se algum segredo foi parar no repositório ou no fluxo exportado do n8n.

  python scripts/verificar_segredos.py     -> evidencias/segredos.md

Procura: (1) os valores reais do .env e do tokens.local.json em qualquer arquivo;
(2) padrões comuns de chave (Google, OpenAI, GitHub, AWS, chave privada);
(3) no JSON do n8n, campos de credencial, senha, apiKey ou token preenchidos.
"""
import json
import pathlib
import re
import subprocess
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from worker import config  # noqa: E402

PADROES = {
    "chave Google": r"AIza[0-9A-Za-z_\-]{30,}",
    "chave OpenAI": r"sk-[A-Za-z0-9]{20,}",
    "token GitHub": r"gh[pousr]_[A-Za-z0-9]{30,}",
    "chave AWS": r"AKIA[0-9A-Z]{16}",
    "chave privada": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
}
IGNORAR = {".env", "tokens.local.json", ".env.example"}


def arquivos_versionados():
    try:
        saida = subprocess.run(["git", "ls-files"], cwd=RAIZ, capture_output=True, text=True, check=True).stdout
        return [RAIZ / l for l in saida.splitlines() if l]
    except Exception:
        return [p for p in RAIZ.rglob("*") if p.is_file() and ".git" not in p.parts and ".venv" not in p.parts]


def valores_secretos():
    vals = {}
    env = RAIZ / ".env"
    if env.exists():
        for linha in env.read_text(encoding="utf-8").splitlines():
            if "=" in linha and not linha.strip().startswith("#"):
                k, v = linha.split("=", 1)
                if any(s in k for s in ("PASSWORD", "SENHA", "TOKEN", "KEY")) and len(v.strip()) >= 6:
                    vals[k.strip()] = v.strip()
    tok = RAIZ / "tokens.local.json"
    if tok.exists():
        vals.update({f"token {u}": t for u, t in json.loads(tok.read_text(encoding="utf-8")).items()})
    return vals


def checar_n8n():
    achados = []
    for wf in (RAIZ / "n8n").glob("*.json"):
        dados = json.loads(wf.read_text(encoding="utf-8"))
        for no in dados.get("nodes", []):
            if no.get("credentials"):
                achados.append(f"{wf.name}: nó '{no['name']}' tem credenciais vinculadas")
            texto = json.dumps(no.get("parameters", {}), ensure_ascii=False)
            for chave in ("password", "apiKey", "senha", "authorization", "bearer"):
                if re.search(rf'"{chave}"\s*:\s*"[^"$={{]', texto, re.I):
                    achados.append(f"{wf.name}: nó '{no['name']}' tem '{chave}' preenchido")
    return achados


def main():
    segredos = valores_secretos()
    problemas = []
    arquivos = [a for a in arquivos_versionados() if a.name not in IGNORAR and a.exists()]
    for arq in arquivos:
        try:
            texto = arq.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for nome, valor in segredos.items():
            if valor in texto:
                problemas.append(f"{arq.relative_to(RAIZ)}: contém o valor de {nome}")
        for nome, padrao in PADROES.items():
            if re.search(padrao, texto):
                problemas.append(f"{arq.relative_to(RAIZ)}: parece conter {nome}")
    n8n = checar_n8n()
    linhas = ["# Verificação de segredos", "",
              f"Arquivos verificados: {len(arquivos)} | valores secretos conhecidos procurados: {len(segredos)} "
              f"(senhas do .env e tokens) | padrões de chave: {len(PADROES)}", "",
              "## Fluxo do n8n (`n8n/lme_workflow.json`)", "",
              "- Nenhuma credencial, senha, apiKey ou token preenchido." if not n8n else "",
              *[f"- {a}" for a in n8n], "",
              "## Repositório", "",
              "- Nenhum segredo encontrado." if not problemas else "", *[f"- {p}" for p in problemas]]
    config.EVIDENCIAS.mkdir(parents=True, exist_ok=True)
    (config.EVIDENCIAS / "segredos.md").write_text("\n".join(l for l in linhas if l is not None), encoding="utf-8")
    print("\n".join(linhas))
    sys.exit(1 if (problemas or n8n) else 0)


if __name__ == "__main__":
    main()

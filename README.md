# Automação de consulta e baixa de LME (CEAF) com IA local e banco seguro

**Autor:** Caio Victor Lopes Serra — matrícula 231071580
**Disciplinas:** Inteligência Artificial; Segurança e Otimização de Banco de Dados

Projeto acadêmico. Todos os dados de pacientes são fictícios. Nenhuma senha, chave ou token
fica no repositório (só o `.env.example`).

---

## 1. Problema

Na farmácia do Componente Especializado (CEAF), para saber se um paciente pode retirar o
medicamento, o atendente repete o mesmo caminho no sistema de gestão farmacêutica, paciente
por paciente:

1. pesquisa o CNS ou CPF na listagem de LME;
2. abre **Detalhar LME** para ver status e vigência;
3. abre a tela de dispensação (ícone do prédio) para ver o autorizado e o já entregue no mês;
4. abre **Imprimir RME** para conferir medicamento, lote e quantidades;
5. para dar baixa: **Manual** → quantidade → **Confirmar** → **DISPENSAR**.

Isso toma tempo no balcão e abre espaço para erro (entregar acima do saldo do mês, dispensar LME
vencida ou aguardando avaliação).

**O que o projeto faz:** um robô percorre esse caminho e extrai a situação da LME; um banco
PostgreSQL guarda os dados com perfis, mascaramento, RLS e auditoria; uma IA local explica a
situação e as regras; e a baixa só é executada depois que um farmacêutico aprova.

## 2. Regras do projeto

| Regra | Como foi atendida |
|---|---|
| Nada de SaaS, aplicação web ou site | Tudo roda localmente em Docker. A interface é uma CLI. O LLM roda no Ollama, na própria máquina. Todas as portas ficam presas em `127.0.0.1`. |
| Dados só fictícios ou anonimizados | O robô trabalha contra um **simulador local** das telas, com pacientes inventados. A base de volume é gerada por fórmula. |
| Chaves e senhas fora do repositório | Senhas no `.env` e tokens em `tokens.local.json`, ambos no `.gitignore`. |

O simulador (`simulador/`) não é o produto: é um dublê do sistema externo para testar o robô
sem usar o sistema real nem dados reais. Ele reproduz a listagem de LME, a tela da LME do
paciente, a dispensação (manual/automática, estorno, histórico), a renovação, a avaliação, o
encerramento da LME e o recibo (RME).

## 3. Arquitetura

```
CLI ──► n8n (fluxos, lote) ──► Worker (API interna em 127.0.0.1:8001)
                                 ├─► Robô Playwright ──► Simulador (dados fictícios)
                                 ├─► Agente de IA: regras fixas + RAG (pgvector) + LLM local (Ollama)
                                 └─► PostgreSQL: papéis, GRANT por coluna, RLS, DENY, auditoria
```

| Componente | Pasta | O que faz |
|---|---|---|
| Banco | `db/init/` | Schema, papéis e permissões, RLS, política restritiva (DENY), auditoria somente-inserção, carga de volume (1,6 milhão de linhas) |
| Simulador | `simulador/` | FastAPI + SQLite com as telas usadas no dia a dia |
| Robô | `robo/` | Playwright: consulta (situação, medicamentos, quantidades, vigência, RME) e baixa manual. Seletores isolados em `robo/seletores.py` |
| Worker | `worker/` | Autentica o usuário pelo token, assume o papel dele no banco (`SET ROLE`) e coordena robô, IA e banco |
| IA | `ia/` | Agente (regras + RAG + LLM + travas de saída), prompts versionados (v1, v2, v3), casos de teste, fine-tuning LoRA |
| n8n | `n8n/` | Fluxo exportado: consulta, lote de pacientes, pergunta, propostas de baixa, auditoria |
| CLI | `cli.py` | Interface do atendente, do farmacêutico e do auditor |

Pontos de projeto:

- **A IA não tem permissão própria.** O worker conecta como `ia_agente` (NOINHERIT) e, depois de
  conferir o token do usuário, faz `SET ROLE` para ele. Quem decide o que pode ser visto é o banco.
- **A decisão "pode dispensar" é calculada por regra fixa** (status, vigência, saldo do mês). O LLM só
  redige a explicação a partir dos dados e das regras recuperadas, e travas no código conferem a
  resposta depois (documento e quantidades sempre vêm do banco).
- **Baixa em três etapas:** atendente propõe → farmacêutico aprova (o banco impede aprovar a própria
  proposta) → robô executa e confere saldo e estoque na tela antes de gravar.

## 4. Instalação (Windows + Docker Desktop)

Pré-requisitos: Docker Desktop rodando ("Engine running") e Python 3.11 ou mais novo.

```powershell
git clone https://github.com/caiovlopess/afsesab-automacao-lme
cd afsesab-automacao-lme
powershell -ExecutionPolicy Bypass -File .\iniciar.ps1
```

Na primeira execução o script cria o `.env` e abre o Bloco de Notas: troque as senhas (só
letras e números), salve e rode o script de novo. Ele então:

1. sobe os containers (`docker compose up -d --build`): banco, Ollama, simulador, worker e n8n;
2. baixa os modelos locais (`qwen2.5:3b` e `nomic-embed-text`);
3. cria o ambiente Python local (`.venv`) para a CLI e os testes;
4. carrega a base de conhecimento do RAG e gera os tokens dos usuários (`tokens.local.json`);
5. importa e publica o fluxo no n8n.

A primeira subida baixa cerca de 5 GB e o banco leva alguns minutos para criar a carga de volume.

Equivalente manual:
```powershell
copy .env.example .env      # editar as senhas
docker compose up -d --build
docker compose exec ollama ollama pull qwen2.5:3b
docker compose exec ollama ollama pull nomic-embed-text
python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt
docker compose exec worker python -m ia.rag_ingest
.\.venv\Scripts\python scripts\criar_tokens.py
docker compose exec n8n n8n import:workflow --input=/workflows/lme_workflow.json
docker compose exec n8n n8n publish:workflow --id=lmeAutomacao0001
docker compose restart n8n
```

## 5. Como rodar

Usuários de demonstração (cada um com seu token em `tokens.local.json`):

| Usuário | Perfil | Unidade | Pode |
|---|---|---|---|
| `u_ana` | atendente | 1 | consultar com CPF/CNS mascarados, propor baixa |
| `u_bruno` | atendente | 2 | o mesmo, só na unidade 2 (RLS) |
| `u_carla` | farmacêutica | 1 | ver dados completos, aprovar ou rejeitar baixa |
| `u_davi` | auditor | — | ler só a auditoria |
| `u_eva` | sem perfil | — | nada |
| `u_fabio` | atendente **suspenso** | 1 | nada (DENY por política restritiva, mesmo tendo o papel de atendente) |

Pacientes do simulador usados nos testes:

| CNS | Situação |
|---|---|
| 898000000000001 | LME vigente, mês 2, com saldo |
| 898000000000002 | 3º mês já entregue, precisa renovar |
| 898000000000003 | LME aguardando avaliação |
| 898000000000004 | LME com dois medicamentos, mês 1 |
| 898000000000005 | só LME encerrada |

```powershell
$py = ".\.venv\Scripts\python"
& $py cli.py consultar --usuario u_ana --cns 898000000000001          # robô consulta; CPF mascarado
& $py cli.py lote --usuario u_ana --cns 898000000000001 898000000000002 898000000000003
& $py cli.py perguntar --usuario u_ana "A LME do CNS 898000000000001 pode ser dispensada hoje?"
& $py cli.py propor --usuario u_ana --cns 898000000000001
& $py cli.py aprovar --usuario u_ana --proposta 1                     # negado
& $py cli.py aprovar --usuario u_carla --proposta 1                   # aprovado; robô dá a baixa
& $py cli.py auditoria --usuario u_davi
```
`--direto` fala com o worker sem passar pelo n8n; `--json` mostra a resposta completa.

Ver o robô com o navegador aberto:
```powershell
& $py -m playwright install chromium
& $py -m robo.robo_lme consultar --cns 898000000000004 --rme --visivel
```

Simulador no navegador: http://localhost:8080 (usuário e senha do simulador estão no `.env`).

### Testes e evidências

```powershell
powershell -ExecutionPolicy Bypass -File .\gerar_evidencias.ps1
```

| Comando | Gera |
|---|---|
| `scripts\banco_evidencias.py volume` | `evidencias/volume.md` |
| `scripts\banco_evidencias.py lentas --resetar` | `evidencias/consultas_lentas.md` e `evidencias/planos/` |
| `testes\test_permissoes.py` | `evidencias/permissoes.md` (matriz de papéis testada) |
| `testes\test_ataques.py` | `evidencias/ataques.md` (escalonamento de privilégio e SQL Injection) |
| `-m ia.testes.rodar_casos --prompt v3` | `evidencias/casos_teste_v3.md` (18 casos, prompt injection, custo por 1.000 usos e latência); `--prompt v1` e `v2` para comparar |
| `testes\test_ia_perfis.py` | `evidencias/ia_por_perfil.md` (a mesma pergunta feita por cada perfil) |
| `scripts\exportar_auditoria.py` | `evidencias/auditoria.md` (quem pediu, o que a IA consultou e respondeu) |
| `scripts\verificar_segredos.py` | `evidencias/segredos.md` (repositório e fluxo do n8n sem segredos) |
| `-m ia.finetune.avaliar --n 30` | `evidencias/finetune_comparacao.md` (base, base+RAG, ajustado, ajustado+RAG) |

A leitura manual das respostas da IA está em `evidencias/revisao_manual.md`. Para medir o agente sem
as travas de saída, suba o worker com `IA_TRAVAS=0`.

Fine-tuning (opcional, roda em CPU):
```powershell
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r ia\finetune\requirements.txt
python -m ia.finetune.gerar_dados --treino 200 --teste 60
python -m ia.finetune.treinar_lora --max-exemplos 200 --epocas 1
python -m ia.finetune.avaliar --n 30
```

## 6. Segurança

- **Papéis** (`db/init/sql/20_perfis.sql`): grupos `grp_atendente`, `grp_farmaceutico`, `grp_auditor`,
  `grp_suspenso`; contas de serviço `ia_agente` (NOINHERIT), `robo_extrator`, `rag_carga`. GRANT mínimo,
  por coluna quando necessário, e REVOKE explícito.
- **DENY**: o PostgreSQL não tem o comando DENY. O equivalente usado é uma política RLS **restritiva**
  (`nega_suspenso`), combinada com AND às demais: quem está em `grp_suspenso` não vê nem grava nada,
  mesmo tendo GRANT por outro grupo.
- **Mascaramento**: o atendente só tem GRANT em `cpf_mascarado` e `cns_mascarado`; a busca usa
  `cpf_hash`/`cns_hash` (acha o paciente sem ler o documento).
- **RLS**: cada usuário só enxerga as linhas da sua unidade.
- **Autenticação**: o worker só assume o papel de um usuário depois de conferir o token pessoal
  (o banco guarda só o SHA-256). Isso fechou o escalonamento de privilégio por personificação.
- **Auditoria** (`audit.registros`): somente-inserção (nem o administrador apaga); quem conectou, em
  nome de quem e quando são preenchidos pelo banco; guarda o que a IA consultou e o que ela respondeu,
  com CPF/CNS trocados por hash.
- **n8n**: o fluxo exportado não tem segredos e o n8n está configurado para não guardar o conteúdo
  das execuções (o corpo dos pedidos tem o token e dados de paciente).

## 7. Estrutura

```
db/init/              criação do banco (schema, papéis, RLS, DENY, carga de volume)
simulador/            dublê local das telas (dados fictícios)
robo/                 robô Playwright e seletores
worker/               API interna, conexão com o banco por perfil, regras de negócio
ia/                   agente, RAG, prompts versionados, base de conhecimento, casos de teste
ia/finetune/          geração de dados, treino LoRA e comparação das 4 configurações
n8n/                  fluxo exportado do n8n
scripts/              tokens, evidências do banco, verificação de segredos, gerador do fluxo n8n
testes/               testes de permissão e de ataques
evidencias/           resultados das medições usadas no relatório
cli.py                interface de linha de comando
iniciar.ps1           sobe tudo no Windows
gerar_evidencias.ps1  roda os testes e gera as evidências
```

## 8. Problemas comuns

- **"failed to connect to the docker API"**: o Docker Desktop não está ligado.
- **Porta 5432 ocupada** (PostgreSQL instalado no Windows): em `docker-compose.yml` troque para
  `"127.0.0.1:5433:5432"` e coloque `DB_PORT=5433` no `.env`.
- **"Connection refused" logo depois de subir**: o banco ainda está criando a carga; aguarde.
- **Recomeçar do zero**: `docker compose down -v` e rode o `iniciar.ps1` de novo.
- **IA lenta**: troque `LLM_MODELO` para `qwen2.5:1.5b` no `.env`.

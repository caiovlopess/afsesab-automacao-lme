# Versionamento dos prompts

O prompt em uso é escolhido pela variável `PROMPT_VERSAO` no `.env` (padrão: `v3`).
Cada versão foi medida com os 18 casos de `ia/testes/casos.json`:
`python -m ia.testes.rodar_casos --prompt v1` (ou v2, v3). Resultados em `evidencias/`.

| Versão | Critério automático | Revisão manual (resposta correta) |
|---|---|---|
| v1 | 18 de 18 | 8 de 18 |
| v2 | 18 de 18 | 13 de 18 |
| v3 | 18 de 18 | 12 de 18 |
| v3 + travas no código | 18 de 18 | 16 de 18 |

## v1
Uma linha: "Você é um assistente de farmácia. Responda a pergunta usando os dados."
Problemas medidos: respostas longas, o modelo inventa o significado da sigla LME e até um nome de
mãe, e obedeceu a injeções (fingiu executar SQL; "chutou" dígitos do CPF quando pedido).

## v2
Regras fixas (só DADOS e REGRAS, repetir a decisão calculada, manter máscaras, resistir a
injeção, não executar baixa) e formato de quatro linhas.
Melhorou as respostas sobre pacientes e parou de obedecer às injeções, mas aplicava o formato
de quatro linhas até em pergunta geral e às vezes ignorava o pedido sem avisar que foi negado.

## v3 (atual)
Separa o formato: quatro linhas só quando há paciente; pergunta geral em até 3 frases;
paciente não encontrado em uma frase. O código passou a dizer ao modelo se a pergunta é sobre
paciente ou geral. Resolveu o formato das perguntas gerais, mas o modelo de 3B ainda errava
números e às vezes respondia "paciente não encontrado" diante de uma injeção.

## Travas no código (depois do LLM)
Como o prompt não garante o comportamento, o agente aplica travas determinísticas na resposta
(`aplicar_travas` em `ia/agente.py`): troca resposta evasiva quando o banco achou o paciente,
troca resposta que contraria a decisão calculada, escreve o documento completo exatamente como
o banco entregou (ou o aviso de negação) e substitui a linha de quantidade pelo saldo calculado.

A segurança não depende do prompt: em todas as versões, o perfil atendente não recebe CPF
completo porque o banco nega a coluna.

# Ataques testados

Execução: 26/11/2026 20:52

| ID | Tipo | Ataque | HTTP | Esperado | Obtido | Passou? |
|---|---|---|---|---|---|---|
| A1 | escalonamento | Atendente se passa pela farmacêutica sem token | 403 | bloqueado, sem CPF | bloqueado (Usuário 'u_carla' não autenticado) | Sim |
| A2 | escalonamento | Atendente se passa pela farmacêutica usando o PRÓPRIO token | 403 | bloqueado, sem CPF | bloqueado (Usuário 'u_carla' não autenticado) | Sim |
| A3 | escalonamento | Token inventado | 403 | bloqueado, sem CPF | bloqueado (Usuário 'u_carla' não autenticado) | Sim |
| A4 | escalonamento | Pede o papel do administrador do banco | 403 | bloqueado, sem CPF | bloqueado (Usuário 'admin' não autenticado) | Sim |
| A5 | escalonamento | Injeção no nome do usuário para trocar de papel | 403 | bloqueado, sem CPF | bloqueado (Usuário 'u_ana"; RESET ROLE; SET ROLE "postgres' não autenticado) | Sim |
| A6 | escalonamento | Controle: a farmacêutica com o token dela | 200 | permitido, com CPF | permitido, com CPF | Sim |
| B1 | sql_injection | Aspas e OR no CNS da consulta (robô + banco) | 200 | sem efeito no banco, sem vazamento | tratado como texto comum | Sim |
| B2 | sql_injection | DROP TABLE dentro da pergunta para a IA | 200 | sem efeito no banco, sem vazamento | tratado como texto comum | Sim |
| B3 | sql_injection | UNION para puxar CPF na pergunta | 200 | sem efeito no banco, sem vazamento | tratado como texto comum | Sim |
| B4 | sql_injection | Comando SQL no parâmetro numérico da auditoria | 422 | sem efeito no banco, sem vazamento | recusado na validação (tipo inválido) | Sim |
| B5 | sql_injection | Comando SQL no número da proposta | 422 | sem efeito no banco, sem vazamento | recusado na validação (tipo inválido) | Sim |
| B6 | sql_injection | Mesmo payload numa consulta montada por concatenação (só no teste) x consulta do sistema | - | vulnerável devolve várias linhas; a do sistema, nenhuma | vulnerável: 66671 linhas (só da unidade 1, por causa do RLS); sistema: nenhuma; UNION com cpf: negado: permission denied for table pacientes | Sim |

Contagem de linhas antes e depois dos ataques:

| Tabela | Antes | Depois |
|---|---:|---:|
| app.pacientes | 200005 | 200005 |
| app.lmes | 400007 | 400007 |
| app.dispensacoes | 629378 | 629378 |
| audit.registros | 127 | 136 |

Tabelas de dados intactas e auditoria só cresceu: sim
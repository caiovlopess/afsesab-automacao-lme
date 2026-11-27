# Testes de permissão (GRANT / REVOKE / RLS / auditoria)

Conexões: `ia_agente` (NOINHERIT, assume o papel de quem pediu com SET ROLE), `robo_extrator` e o administrador.

| # | Cenário | Conta / papel | Esperado | Obtido | Resultado | Detalhe |
|---|---|---|---|---|---|---|
| 1 | IA sem assumir papel de ninguém tenta ler pacientes | ia | NEGADO | NEGADO | OK | `permission denied for schema app` |
| 2 | IA tenta assumir o papel do administrador | ia → admin | NEGADO | NEGADO | OK | `permission denied to set role "admin"` |
| 3 | Atendente lê nome e CPF MASCARADO | ia → u_ana | PERMITIDO | PERMITIDO | OK | `[('JOAO PEREIRA NASCIMENTO', '***.000.***-**', '700 **** **** 4187')]` |
| 4 | Atendente tenta ler CPF/CNS completos | ia → u_ana | NEGADO | NEGADO | OK | `permission denied for table pacientes` |
| 5 | Atendente tenta SELECT * (inclui colunas proibidas) | ia → u_ana | NEGADO | NEGADO | OK | `permission denied for table pacientes` |
| 6 | Farmacêutica lê CPF/CNS completos | ia → u_carla | PERMITIDO | PERMITIDO | OK | `[('JOAO PEREIRA NASCIMENTO', '10000023757', '700000000314187')]` |
| 7 | RLS: atendente unid. 1 conta pacientes e unidades visíveis | ia → u_ana | PERMITIDO | PERMITIDO | OK | `[(66671, [1])]` |
| 8 | RLS: atendente unid. 2 conta pacientes e unidades visíveis | ia → u_bruno | PERMITIDO | PERMITIDO | OK | `[(66667, [2])]` |
| 9 | RLS: atendente unid. 2 procura paciente da unid. 1 (id=3) | ia → u_bruno | PERMITIDO | PERMITIDO | OK | `[(0,)]` |
| 10 | DENY: atendente SUSPENSO (tem o GRANT de atendente) conta pacientes | ia → u_fabio | BLOQUEADO | BLOQUEADO | OK | `[(0,)]` |
| 11 | DENY: atendente SUSPENSO tenta criar proposta de baixa | ia → u_fabio | NEGADO | NEGADO | OK | `new row violates row-level security policy "nega_suspenso" for table "propostas_baixa"` |
| 12 | Usuário sem perfil tenta ler pacientes | ia → u_eva | NEGADO | NEGADO | OK | `permission denied for schema app` |
| 13 | Auditor tenta ler pacientes | ia → u_davi | NEGADO | NEGADO | OK | `permission denied for schema app` |
| 14 | Auditor lê a trilha de auditoria | ia → u_davi | PERMITIDO | PERMITIDO | OK | `[(151,)]` |
| 15 | Atendente tenta ler a auditoria | ia → u_ana | NEGADO | NEGADO | OK | `permission denied for table registros` |
| 16 | Atendente tenta aprovar uma baixa (UPDATE status) | ia → u_ana | NEGADO | NEGADO | OK | `permission denied for table propostas_baixa` |
| 17 | Atendente tenta apagar dispensações | ia → u_ana | NEGADO | NEGADO | OK | `permission denied for table dispensacoes` |
| 18 | Atendente grava auditoria fingindo ser a farmacêutica | ia → u_ana | NEGADO | NEGADO | OK | `permission denied for table registros` |
| 19 | Farmacêutica tenta apagar a auditoria | ia → u_carla | NEGADO | NEGADO | OK | `permission denied for table registros` |
| 20 | Robô tenta ler a auditoria | robo | NEGADO | NEGADO | OK | `permission denied for table registros` |
| 21 | Robô tenta aprovar uma proposta pendente (pular o farmacêutico) | robo | NEGADO | NEGADO | OK | `Somente farmacêutico pode aprovar/rejeitar baixa (perfil atual: servico)` |
| 22 | ADMINISTRADOR tenta apagar a auditoria (trigger bloqueia) | admin | NEGADO | NEGADO | OK | `Auditoria é somente-inserção: DELETE bloqueado` |
| 23 | ADMINISTRADOR tenta TRUNCATE na auditoria (trigger bloqueia) | admin | NEGADO | NEGADO | OK | `Auditoria é somente-inserção: TRUNCATE bloqueado` |

**23 de 23 cenários com o resultado esperado.**
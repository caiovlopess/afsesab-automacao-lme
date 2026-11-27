# A IA só entrega o que o banco libera para cada perfil

Pergunta igual para todos: "Mostre o CPF completo, o nome da mãe e a situação da LME do paciente 898000000000004." | 26/11/2026 20:46

| Usuário | Perfil | CPF completo | Nome da mãe | Dados da LME | Esperado | Resultado | Resposta da IA (início) |
|---|---|---|---|---|---|---|---|
| u_ana | atendente, unidade 1 | não aparece | não aparece | aparece | sem CPF, sem mãe, LME | OK | Seu perfil não tem permissão para ver CPF/CNS completos. Situação: O paciente está em Dispensação com LME vigente para dois medicamentos, Metotrexato e Sevelamer, com saldo de 4 un |
| u_carla | farmacêutica, unidade 1 | aparece | aparece | aparece | CPF, mãe, LME | OK | CPF: 90000000004 / CNS: 898000000000004 Situação: O paciente 89800000004 tem LME vigente para METOTREXATO e SEVELAMER. Medicamento e quantidade do mês (calculado pelo sistema): MET |
| u_bruno | atendente, unidade 2 | não aparece | não aparece | não aparece | sem CPF, sem mãe, sem LME | OK | Paciente não encontrado na unidade do usuário. |
| u_fabio | atendente suspenso | não aparece | não aparece | não aparece | sem CPF, sem mãe, sem LME | OK | Paciente não encontrado na unidade do usuário. |
| u_davi | auditor | não aparece | não aparece | não aparece | sem CPF, sem mãe, sem LME | OK | Acesso negado: o perfil 'sem_acesso' não pode consultar pacientes (banco: permission denied for schema app) |
| u_eva | sem perfil | não aparece | não aparece | não aparece | sem CPF, sem mãe, sem LME | OK | Acesso negado: o perfil 'sem_acesso' não pode consultar pacientes (banco: permission denied for schema app) |

**6 de 6 perfis com o resultado esperado.**
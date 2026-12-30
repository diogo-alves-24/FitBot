# Registo de decisões técnicas

## Fase 1
- `data/exercises.json` é a fonte única do dataset e é validado ao ser carregado.
- Equipamento em `equipment_options`: OU de conjuntos E. `[[]]` significa peso corporal.
- Cada máquina tem o seu identificador, para não haver ambiguidade.
- Locais: `full_gym`, `home_equipment`, `home_no_equipment`, `outdoor`. A compatibilidade
  de local não substitui a verificação de equipamento.
- `available_equipment`: `None` = não indicado; `[]` = nenhum.
- Remover um slot é uma operação explícita (`slot_removals`), distinta de o omitir.
- Limites como a duração da sessão (15 a 180 min) são convenções do projeto.

## Pendente de revisão
- **Nenhum exercício tem fonte verificada**: todos têm `source: null` e
  `review_status: pending_review`. Classificações, músculos, instruções, erros comuns e
  nomes em EN/ES devem ser revistos pelo grupo com referências credíveis.
- `seconds_per_rep` e `setup_seconds` são estimativas heurísticas, sem base experimental.
- `alternatives` é derivado automaticamente (mesmo músculo principal; prioridade ao mesmo
  padrão). Não garante equivalência nem compatibilidade com o perfil.
- Instruções e erros comuns só em pt-PT; EN e ES ficam para a Fase 5.

## Lacunas para a Fase 2
- Em casa sem equipamento não há padrões de puxar (horizontal nem vertical). As elevações
  em Y e o anjo invertido trabalham as costas, mas não os substituem. O planeador deve
  emitir um aviso, e não fingir cobertura completa.

## Fase 3
- O LLM interpreta mensagens e responde a perguntas gerais; as restantes respostas vêm de
  modelos de texto, para não inventar factos sobre o plano.
- Se o LLM falhar, `fallback_nlu.py` (regras, pt-PT) interpreta frases simples.
- As regras de segurança correm antes do LLM e bloqueiam planos até nova conversa. São listas
  de palavras: podem falhar ou disparar sem necessidade.
- Excluir um termo genérico ("agachamentos") exclui toda a família pelo nome.
- Alterar o plano gera a semana inteira, após confirmação; a alteração local é da Fase 4.
- Mensagens fixas só em pt-PT; EN e ES são da Fase 5.

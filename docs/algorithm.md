# Algoritmo de geração de planos

## Entrada e dados
`UserProfile` completo (identificadores em inglês, independentes do idioma), dataset
`data/exercises.json`, regras `data/training_rules.json` e pesos `data/scoring_weights.json`.

## Restrições obrigatórias
Antes de pontuar: exercício excluído, local incompatível, equipamento em falta, dificuldade
acima do nível. Durante a construção: sem repetições na sessão, duração máxima, máximo de
séries diretas por músculo/semana e nenhum músculo principal em dias consecutivos
(exceto abdominais, oblíquos, gémeos, antebraços e cardio).

## Pontuação (restrições suaves)
    total = 0,25·objetivo + 0,20·cobertura + 0,15·experiência + 0,15·preferências
          + 0,10·variedade + 0,10·tempo + 0,05·equipamento

Componentes em [0,1] e pesos a somar 1, logo o total está em [0,1].

| Componente | Cálculo |
|---|---|
| objetivo | tabela `affinity`; × `unloaded_factor` sem carga externa |
| cobertura | 0,7·défice do músculo principal + 0,3·défice médio dos secundários; défice = 1 − séries/máximo; ×0,7 se houver prioridades e o músculo não o for |
| experiência | 1 − 0,15 por nível abaixo do utilizador |
| preferências | 1 preferido; 0,6 músculo prioritário; 0,3 neutro |
| variedade | 1 / (1 + 2·usos na semana) |
| tempo | tempo do candidato mais rápido / tempo deste |
| equipamento | carga externa 1; bandas 0,6; peso corporal 0,4 |

Desempate: SHA-256 de `seed:id`. **Os pesos e fatores são heurísticas do projeto**, escolhidos
por inspeção de planos de exemplo, sem validação científica. A Fase 6 deve avaliá-los.

## Dias e divisão semanal
Com dias indicados, escolhe-se o subconjunto que maximiza o intervalo mínimo entre sessões.
Sem dias, usa-se uma distribuição predefinida. Cada divisão candidata tem pontuação
`0,6·nível + 0,4·objetivo − 0,5·conflitos + 1 (se pedida)`. Gera-se um plano por candidata;
entre os válidos ganha `pontuação + 0,5·cobertura` (meta: 2 sessões por grupo principal).
A preferência de divisão é suave: se não for viável, é usada outra.

## Heurística gulosa e reparação
    para cada candidata (ordenada):
        para cada dia:
            para cada tentativa (normal; séries mínimas; séries e descanso mínimos):
                para cada lugar do template:
                    filtrar elegíveis (padrão, músculo, recuperação, volume)
                    pontuar com o estado da semana
                    escolher o melhor que ainda caiba na duração
            ficar com a melhor tentativa
        validar; guardar se válido
    devolver o melhor válido, ou explicar a falha

A reparação é limitada a 3 tentativas por sessão e não há retrocesso entre dias, por isso
uma falha pode ser da heurística. `InfeasiblePlanError.proven` só é verdadeiro quando há
menos exercícios elegíveis que o mínimo ou quando os mais curtos já excedem a duração.

## Duração
    exercício = preparação + séries·trabalho + (séries − 1)·descanso
    sessão    = aquecimento (300 s) + 45 s·(n − 1) + Σ exercícios
Trabalho = máximo de repetições × s/rep (ou duração); unilateral conta a dobrar.

## Validação final
`plan_validator.py` volta a verificar o plano. Erros: restrições, contagens, duração, divisão,
volume, recuperação, referências. Avisos: padrões ou músculos sem trabalho direto, frequência
inferior a 2, sessão muito curta, preferências não satisfeitas.

## Complexidade
Com C divisões (≤3), D dias (≤6), T=3 tentativas, S lugares (≤9) e E exercícios:
O(C·D·T·S·E·log E).

## Fontes e pressupostos
- ACSM (2009), *Med Sci Sports Exerc* 41(3):687-708, doi:10.1249/MSS.0b013e3181915670.
- ACSM (2026), *Med Sci Sports Exerc* 58(4):851-872, doi:10.1249/MSS.0000000000003897.

| Parâmetro | Base |
|---|---|
| Iniciante 8-12 repetições; hipertrofia na zona 6-12 com 1-2 min | ACSM 2009 |
| Força com poucas repetições (1-6) e descansos longos (≥3 min) | ACSM 2009 |
| Resistência: >15 repetições, descanso <90 s | ACSM 2009 |
| ≥2 séries; ≥2 sessões semanais por grupo muscular | ACSM 2026 |
| Máximos semanais 12/18/20 | Heurística, informada pelos retornos decrescentes acima de ~18-20 séries (ACSM 2026); não é um limite da ACSM |
| Condição geral e emagrecimento; aquecimento, transições, cardio, isometrias, recuperação | Convenção do projeto |

As referências foram confirmadas por pesquisa (resumos e excertos), não por leitura integral:
o grupo deve confirmar os valores no texto completo. O plano não é uma prescrição médica.

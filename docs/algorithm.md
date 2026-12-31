# Algoritmo de geração de planos

## Entrada e dados
`UserProfile` completo (identificadores em inglês, independentes do idioma), dataset
`data/exercises.json`, regras `data/training_rules.json` e pesos `data/scoring_weights.json`.

## Restrições obrigatórias

Cada posição obrigatória do modelo de sessão precisa de um exercício distinto.
Se o catálogo não tiver nenhuma opção elegível para o perfil, a semana pode
ser apresentada com um aviso específico. Se existir uma opção e a posição ficar
vazia, o gerador volta a tentar com menos séries e rejeita a semana se a falha persistir.

O validador mantém os limites de volume e recuperação sobre o músculo principal.
Também sinaliza sobreposição em dias consecutivos e excesso de volume com
trabalho secundário. Cada série indireta vale 0,5 na estimativa ponderada.
Em sessões de pelo menos 75 minutos, para intermédios e avançados, o gerador
tenta acrescentar uma série por exercício de força até quatro séries, enquanto
a sessão estiver abaixo de 85% do tempo e houver margem de volume e de tempo.
Estas escolhas são heurísticas configuráveis em data/training_rules.json.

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
| preferências | 1 preferido, 0,9 estilo pedido, 0,8 músculo prioritário, 0,3 neutro |
| variedade | 1 / (1 + 2·usos na semana) |
| tempo | tempo do candidato mais rápido / tempo deste |
| equipamento | carga externa 1; bandas 0,6; peso corporal 0,4 |

Desempate: SHA-256 de `seed:id`. **Os pesos e fatores são heurísticas do projeto**, escolhidos
por inspeção de planos de exemplo, sem validação científica. A Fase 6 deve avaliá-los.

## Dias e divisão semanal
Com dias indicados, escolhe-se o subconjunto que maximiza o intervalo mínimo entre sessões.
Sem dias, usa-se uma distribuição predefinida. Cada divisão candidata tem pontuação
`0,6·nível + 0,4·objetivo − 0,5·conflitos + 1 (se pedida)`. Gera-se um plano por candidata;
entre os válidos ganha `pontuação + 0,5·cobertura + 0,015·Q` (meta de até duas sessões por grupo principal).
A preferência de divisão é suave: se não for viável, é usada outra.

## Construção gulosa com reparação e pesquisa local
    para cada candidata (ordenada):
        para cada dia:
            para cada tentativa (normal; séries mínimas; séries e descanso mínimos):
                para cada lugar do template:
                    filtrar elegíveis (padrão, músculo, recuperação, volume)
                    pontuar com o estado da semana
                    escolher o melhor que ainda caiba na duração
            ficar com a melhor tentativa
        se a semana for válida:
            repetir até cinco vezes:
                avaliar inserções e substituições de um exercício
                parar se nenhum vizinho válido melhorar Q
                aceitar a maior melhoria e registar a mudança
            guardar o resultado
    devolver o melhor válido, ou explicar a falha

A reparação é limitada a 3 tentativas por sessão e não há retrocesso entre dias, por isso
uma falha pode ser da heurística. `InfeasiblePlanError.proven` só é verdadeiro quando há
menos exercícios elegíveis que o mínimo ou quando os mais curtos já excedem a duração.

## Função objetivo semanal Q

Cada grupo diretamente trabalhado vale 1 ponto e cada padrão de movimento sem
cardio vale 2. Cada grupo principal recebe mais 3 na primeira sessão e 1 na
segunda. Cada prioridade recebe 6 por sessão até duas sessões e 0,25 por série
até oito séries. Cada exercício preferido distinto vale 5. Cada ocorrência
com pontuação de preferência de estilo de 0,9 vale 0,6. Cada repetição do mesmo
exercício na semana perde 0,2. Para uma alternativa, cada exercício distinto
ausente do original vale mais 0,5. Rejeita-se uma proposta com os mesmos pares
de dia e exercício do plano atual.

São coeficientes experimentais. O desempate entre melhorias usa a pontuação
individual do novo exercício. A pesquisa mantém os dias, a divisão e os blocos
de cardio. Restringe trocas nos padrões obrigatórios ao mesmo padrão. Pode parar
num ótimo local ou pelo limite de iterações. Uma prioridade sem exercício
compatível origina um aviso. Não há garantia de ótimo global.

## Duração
    exercício = preparação + séries·trabalho + (séries − 1)·descanso
    sessão    = aquecimento (300 s) + 45 s·(n − 1) + Σ exercícios
Trabalho = máximo de repetições × s/rep (ou duração); unilateral conta a dobrar.

O aquecimento reparte o tempo existente entre mobilidade e o ensaio de até
três padrões de força da própria sessão. O cardio pedido é reservado antes
dos restantes exercícios e apresentado no fim. Sem duração explícita usa a
prescrição do objetivo ou os intervalos do catálogo.

## Validação final
`plan_validator.py` volta a verificar o plano. Erros: restrições, contagens, duração, divisão,
volume, recuperação, referências. Avisos: padrões ou músculos sem trabalho direto, frequência
inferior a 2, sessão muito curta, preferências não satisfeitas.

## Complexidade
Com C divisões (≤3), D dias (≤6), T=3 tentativas, S lugares (≤9) e E exercícios:
A construção gulosa custa O(C·D·T·S·E·log E).
A pesquisa acrescenta até 5·C·D·(S+1)·E vizinhos. Cada avaliação percorre
a semana e pode ainda executar o validador completo.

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

# FitBot

Chatbot académico de planeamento de treino recreativo para adultos saudáveis
(Inteligência Artificial, Mestrado em IA, Universidade do Minho).
Não substitui aconselhamento médico nem profissional.

**Estado:** Fases 1 e 2 concluídas (modelos, dataset, restrições, pontuações, geração e
validação de planos, sem LLM). Ainda não existe diálogo, persistência nem interface.

Exemplo de plano: `python -m src.planner.plan_generator` · Algoritmo: [docs/algorithm.md](docs/algorithm.md).

## Instalação
    conda env create -f environment.yml
    conda activate chatbot

Se o ambiente já existir: `pip install -r requirements.txt`.

## Verificação
    pytest
    python -m src.services.exercise_service   # valida o dataset e mostra a cobertura

Configuração: copiar `.env.example` para `.env`.
Decisões técnicas e pendências: [docs/decisions.md](docs/decisions.md).

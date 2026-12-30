# FitBot

Chatbot académico de planeamento de treino recreativo para adultos saudáveis
(Inteligência Artificial, Mestrado em IA, Universidade do Minho).
Não substitui aconselhamento médico nem profissional.

**Estado:** Fases 1 a 3 concluídas (dataset, planeador, diálogo e integração com LLM).
Ainda não existe persistência, alteração local de planos nem interface.

## Conversar no terminal
    python -m src.dialogue.cli

Com `LLM_PROVIDER=mock` usa um interpretador por regras, limitado a frases simples em pt-PT.
Com Ollama: `ollama pull qwen3.5:4b` e, no `.env`, `LLM_PROVIDER=ollama` e `LLM_MODEL=qwen3.5:4b`.
A integração com um modelo real **ainda não foi verificada**.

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

## Requisitos externos
| O quê | Para quê | Como obter |
|---|---|---|
| Conda (Miniconda ou Anaconda) | ambiente Python | instalador oficial |
| Ollama, em execução | LLM local (opcional) | ollama.com |
| Modelo `qwen3.5:4b` (4 GB) | interpretar mensagens | `ollama pull qwen3.5:4b` |

Os pacotes Python são instalados pelo `environment.yml`.
Para confirmar a ligação ao LLM: `python -m src.llm.check`.

# FitBot

Chatbot académico de planeamento de treino recreativo para adultos saudáveis
(Inteligência Artificial, Mestrado em IA, Universidade do Minho).
Não substitui aconselhamento médico nem profissional.

**Estado:** Fase 1 concluída (estrutura, configuração, modelos, dataset e validação).
Ainda não existe interface, planeador nem integração com LLM.

## Instalação
    conda env create -f environment.yml
    conda activate chatbot

Se o ambiente já existir: `pip install -r requirements.txt`.

## Verificação
    pytest
    python -m src.services.exercise_service   # valida o dataset e mostra a cobertura

Configuração: copiar `.env.example` para `.env`.
Decisões técnicas e pendências: [docs/decisions.md](docs/decisions.md).

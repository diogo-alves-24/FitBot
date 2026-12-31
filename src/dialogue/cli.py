"""Conversa no terminal: python -m src.dialogue.cli [--debug]"""
import sys

from src.dialogue.dialogue_manager import DialogueManager
from src.llm.factory import create_provider
from src.models.conversation import ConversationState
from src.utils.config import load_settings


def main():
    settings = load_settings()
    manager, state = DialogueManager(create_provider(settings)), ConversationState()
    print(f"FitBot (fornecedor: {settings.llm_provider}). Escreve 'sair' para terminar.")
    while True:
        try:
            message = input("\nTu: ")
        except (EOFError, KeyboardInterrupt):
            break
        if message.strip().lower() == "sair":
            break
        if message.strip():
            print("FitBot:", manager.handle(state, message))
            if "--debug" in sys.argv and manager.last_nlu:
                print("  NLU:", manager.last_nlu.model_dump_json(exclude_defaults=True))
            if manager.nlu_source == "llm":
                print("  [interpretado pelo LLM]")
            elif manager.nlu_source == "confirmação local" and "--debug" in sys.argv:
                print("  [confirmação local]")
            elif manager.nlu_source == "regras":
                print(f"  [recurso a regras após falha do LLM — {manager.nlu_error}]")


if __name__ == "__main__":
    main()

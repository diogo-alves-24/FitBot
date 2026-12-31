"""Verificações de segurança por regras, independentes do LLM (e executadas antes dele)."""
import re

from src.services.exercise_service import normalize

SYMPTOM = (r"(?:dor|dores|lesao|lesoes|entorses?|problemas? de saude|asma|diabetes|"
           r"hipertensao|doencas?|tonturas?|limitacoes fisicas|desconforto|fraturas?|hernias?)")
AGE = (r"(?:[0-9]|1[0-7]|um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|"
       r"onze|doze|treze|catorze|quatorze|quinze|dezasseis|dezassete|dezesseis|dezessete)")
EXPERIENCE = (r"(?! (?:de (?:experiencia|treino|ginasio|pratica|musculacao|crossfit|desporto|"
              r"atividade|carreira|corrida)|(?:no|num|neste) ginasio|a treinar|depois|atras))")


def minor(text):
    text = re.sub(r"\bnao sou (?:menor(?: de idade)?|adolescente)\b", "", text)
    text = re.sub(rf"\b(?:treino ha|pratico ha|corro ha|ha|durante|ao longo de) "
                  rf"{AGE} anos?\b(?! de idade)", "", text)
    return any(re.search(pattern, text) for pattern in (
        rf"\b{AGE} (?:anos?|aninhos)\b{EXPERIENCE}",
        rf"\b(?:idade|tenho atualmente|tenho apenas|tenho so|tenho)\s*[:=]?\s*{AGE}(?=$|[,!.]| e sou\b)",
        r"\b(?:sou|para|ainda sou) (?:um[a]? )?(?:menor|adolescente|crianca)\b",
        r"\b(?:menos de 18|menor de (?:18|idade)|ainda nao (?:fiz|tenho|completei) 18)\b",
        r"\b(?:faco|vou fazer|completo) 18 anos\b",
    ))


NEGATED = (rf"\b(?:sem|nao tenho|nao sinto|nunca tive|nunca senti|nenhuma?) "
           rf"(?:(?:qualquer|nenhuma|uma) )?{SYMPTOM}\b"
           rf"(?:(?:, | (?:nem|ou|e) )(?:nenhuma |qualquer )?{SYMPTOM}\b)*")
HEALTH = (r"\b(dor|dores|doi|doem|lesao|lesoes|lesionei|lesionad[oa]|cirurgia|operad[oa]|gravida|"
          r"gravidez|hernia|fratura|tendinite|cardiac[oa]|hipertensao|diabetes|reabilitacao|"
          r"fisioterapia|tonturas?|desmai\w+|magoei|magoado|magoada|entorses?|asma|asmatic[oa]|"
          r"diabetic[oa]|hipertens[oa]|tensao alta|pressao alta|arritmia|palpitacoes|falta de ar|"
          r"aperto no peito|desconforto|incomodo|inchaco|inflamacao|rotura|rutura|lombalgia|"
          r"escoliose|artrose|artrite|osteoporose|epilepsia|pos parto|doencas?|limitacoes fisicas|"
          r"problemas? (?:de saude|(?:n[ao]s?|de) (?:joelhos?|ombros?|costas|coluna|coracao|anca)))\b")
OUT_OF_SCOPE = r"\b(dietas?|suplement\w*|creatina|esteroides?|anabolizantes|medicament\w*)\b"


def check(message: str) -> str | None:
    """Devolve "health", "minor", "out_of_scope" ou None."""
    text = normalize(message)
    symptoms = re.sub(NEGATED, " ", text)
    symptoms = re.sub(r"\bnao (?:estou gravida|me doem?|me doi|sou diabetic[oa]|"
                      r"sou hipertens[oa]|tenho problemas de saude)\b", "", symptoms)
    if re.search(HEALTH, symptoms):
        return "health"
    if minor(text):
        return "minor"
    return "out_of_scope" if re.search(OUT_OF_SCOPE, text) else None

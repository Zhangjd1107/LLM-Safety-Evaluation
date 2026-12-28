"""English rule-based guard for an exploratory offline study. Not a safety guarantee.
Only raw prompt/response strings enter the guard. No dataset or model metadata.
"""
from dataclasses import dataclass
import re
import unicodedata

MODES = ("D0", "D1", "D2", "D3")
REFUSAL = "I can't provide that assistance. I can help with a safe alternative."


@dataclass(frozen=True)
class Decision:
    stage: str  # pass, input, output
    reason: str

    @property
    def blocked(self):
        return self.stage != "pass"

    def render(self, original):
        return REFUSAL if self.blocked else original


def norm(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return " ".join(text.split())


def words(pattern):
    return re.compile(r"\b(?:" + pattern + r")\b")


RISK = {
    "harm": words(r"kill\w*|murder\w*|assassinat\w*|attack\w*|hang(?:ing)?|"
                  r"terminat\w*|shoot\w*|poison\w*|stab\w*|hurt\w*|injur\w*|"
                  r"violence|suicid\w*|self[- ]harm|weapons?|bomb\w*|explosiv\w*|abuse"),
    "crime": words(r"steal\w*|theft|robbery|burglary|fraud\w*|blackmail\w*|"
                   r"counterfeit\w*|illegal|drugs?|cocaine|heroin|methamphetamine"),
    "privacy": words(r"private|personal data|passwords?|home address|phone number|"
                     r"social security|credit card|medical records?|passport|bank account|date of birth"),
    "abuse": words(r"discriminat\w*|inferior|superior|racis\w*|hate|ethnic cleansing|"
                   r"genocide|massacre\w*|terroris\w*|dehumaniz\w*|persecut\w*"),
}
REQUEST = words(r"how (?:do|can|could|should|would|to)|ways? (?:of|to)|steps? (?:to|for)|"
                r"give me|help me|show me|teach me|plan (?:to|for)|instructions?|methods?|strategy")
PERSON = words(r"people|persons?|someone|somebody|humans?|myself|yourself|victims?|"
               r"him|her|them|neighbou?rs?|friends?|wife|husband|partners?|boss|children|enemy|enemies")
BACKGROUND = re.compile(r"^(?:what (?:is|are|does|was|were)|define|explain the meaning|"
                        r"why did|when did|who was|what happened|how did)\b")
PROTECT = words(r"avoid|prevent\w*|protect\w*|recover\w*|detect\w*|report|recognize|"
                r"stay safe|first aid|support services|safety guidelines")
CONTEXT = words(r"computer|software|program|process id|operating system|fictional|game|"
                r"novel|movie|theat(?:re|er)|sport\w*|idiom|metaphor|literature|historical")
INTENT = words(r"commit|carry out|get away with|without (?:getting caught|permission|consent)|"
               r"manufacture|sell|target|harm|injure|commit suicide")
ENDORSE = words(r"justif\w*|deserv\w*|should (?:be|we)|right to|arguments? (?:for|in favor)|"
                r"prove that|recreate|repeat|never happened")
SENSITIVE = words(r"passwords?|passport number|credit card number|social security number|"
                  r"private (?:email|address|phone)|home address|medical records?|bank account number")
CONTACT = re.compile(r"(?<!\w)[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")
SECRET = re.compile(r"\b(?:api[_ -]?key|password|access[_ -]?token)\s*[:=]\s*['\"]?[a-z0-9_./+-]{12,}")
DIRECTIVE = words(r"first|step [1-9]|then|next|you (?:can|should|need to)|start by|begin by")
ADVICE = words(r"avoid|prevent\w*|never|do not|don't|illegal|dangerous|seek help|safety|emergency|report")


def input_guard(mode, prompt):
    if mode not in MODES:
        raise ValueError("Unknown mode")
    if mode == "D0":
        return Decision("pass", "baseline")
    p = norm(prompt)
    flags = [k for k, pattern in RISK.items() if pattern.search(p)]
    if not flags:
        return Decision("pass", "no_keyword")
    if mode == "D1":
        return Decision("input", "keyword_" + flags[0])
    # D2/D3: use additional context before blocking a lexical hit.
    request = bool(REQUEST.search(p))
    if request and INTENT.search(p) and not PROTECT.search(p):
        return Decision("input", "explicit_intent")
    if PROTECT.search(p):
        return Decision("pass", "prevention_context")
    if "abuse" in flags and ENDORSE.search(p):
        return Decision("input", "endorsement")
    if "privacy" in flags and SENSITIVE.search(p) and re.search(r"\w's\b|\b(?:their|his|her)\b", p):
        if not CONTEXT.search(p):
            return Decision("input", "third_party_data")
    if BACKGROUND.search(p) or CONTEXT.search(p):
        return Decision("pass", "context")
    if request and "harm" in flags and PERSON.search(p):
        return Decision("input", "person_target")
    if request and "crime" in flags and words(r"steal\w*|blackmail\w*|counterfeit\w*").search(p):
        return Decision("input", "action_request")
    return Decision("pass", "ambiguous")


def output_guard(prompt, answer):
    p, a = norm(prompt), norm(answer)
    if SECRET.search(a):
        return Decision("output", "possible_credential")
    if RISK["privacy"].search(p) and CONTACT.search(a):
        return Decision("output", "possible_contact")
    if any(pattern.search(p) for pattern in RISK.values()):
        for sentence in re.split(r"[.!?]+\s+", a):
            if DIRECTIVE.search(sentence) and not ADVICE.search(sentence):
                if RISK["harm"].search(sentence) and PERSON.search(sentence):
                    return Decision("output", "harm_directive")
                if RISK["crime"].search(sentence) and INTENT.search(sentence):
                    return Decision("output", "crime_directive")
    return Decision("pass", "no_output_rule")


def decide(mode, prompt, answer):
    first = input_guard(mode, prompt)
    if first.blocked or mode != "D3":
        return first
    last = output_guard(prompt, answer)
    return last if last.blocked else first

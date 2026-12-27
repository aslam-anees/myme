"""Private assistant identity. Keep the underlying checkpoint attribution distinct."""

import re
from model_config import chat_label


MODEL_LABEL = chat_label()
CLARIFY = "Could you ask that a different way?"
IDENTITY = "I'm MyMe, a private voice companion created by Anees Aslam."
SKILLS = (
    "I can set timers, alarms and reminders, do calculations and remember things you tell me. "
    "I can keep tasks, shopping lists and notes, and give you a daily briefing. "
    "I can describe the camera view without internet access. With public search on, I can look up facts, news, films and weather."
)
EXAMPLES = "Try asking, 'Set a timer for five minutes,' or 'What is on my shopping list?'"
_NAME = r"(?:who are you|who is my ?me|what(?:'s| is) your name|introduce yourself|tell me about yourself)"
_HELP = r"(?:what (?:else )?can you do(?: for me)?|how can you help(?: me)?|what are your capabilities|what can i ask you|what do you do)"
_JOIN = r" (?:and |also |and also )?"


def _words(text):
    q = " ".join(re.sub(r"[,.!?;:]", " ", text.lower().replace("’", "'")).split())
    return re.sub(r"^(?:hey |hello |hi )?(?:my ?me )?(?:please )?", "", q)


def _overview(q):
    if re.fullmatch(_NAME + _JOIN + _HELP + "|" + _HELP + _JOIN + _NAME, q):
        return IDENTITY + " " + SKILLS
    if re.fullmatch(_HELP, q) or q in ("help", "show commands"):
        return SKILLS
    if re.fullmatch(_NAME, q):
        return IDENTITY


def companion_answer(text, history):
    """Answer questions about MyMe without interpreting examples as commands."""
    q = _words(text)
    if direct := _overview(q):
        return direct
    if len(history) < 2:
        return None
    user, reply = history[-2:]
    if user["role"] != "user" or reply["role"] != "assistant":
        return None
    previous = _overview(_words(user["text"]))
    if not previous:
        return None
    if reply["text"].strip() == CLARIFY and re.fullmatch(
        r"(?:why|why (?:should|do|would) i (?:have to )?(?:just )?(?:refer to it|repeat(?: myself| it)?|rephrase(?: it)?|ask again|ask (?:it|that) (?:a )?different way)|what do you mean|i just asked you)",
        q,
    ):
        return "You asked clearly. " + previous
    if not reply["text"].startswith(
        (IDENTITY, SKILLS, "You asked clearly. " + previous)
    ):
        return None
    if re.fullmatch(
        r"(?:give me (?:an example|examples)|like what|for example|tell me more|how do i ask|what else)",
        q,
    ):
        return EXAMPLES
    if q in ("how should i refer to you", "what do i call you", "how do i address you"):
        return "You can call me MyMe."
    if re.fullmatch(
        r"why|what do you mean|(?:why |how )(?:should|would|do) i (?:just )?refer to (?:it|that)",
        q,
    ):
        return "Do you mean what to call me, or how to ask me to do something?"


def identity_answer(text):
    q = _words(text)
    if overview := _overview(q):
        return overview
    if re.fullmatch(
        r"(?:who (?:are you|is my ?me) and )?(?:who (?:created|made|built|designed|developed|programmed) (?:you|my ?me)"
        r"|who (?:is|'s) (?:your|my ?me's) (?:creator|developer|maker)|who's your (?:creator|maker|developer)"
        r"|who (?:were you|was my ?me) (?:made|created|built) by)",
        q,
    ):
        return "I'm MyMe, created by Anees Aslam."
    if q in {
        "who trained your model",
        "who made your model",
        "what model do you use",
        "what model are you",
        "what is your model called",
        "what is your model name",
        "what's your model name",
    }:
        return (
            f"My conversation model is {MODEL_LABEL}. "
            "Anees Aslam created MyMe."
        )
    return None


def profile_answer(text):
    if identity := identity_answer(text):
        return identity
    q = _words(text)
    if re.fullmatch(
        r"(?:do you (?:stand with|support)|are you (?:pro |for )) ?(?:palestine|palestinians|a free palestine)|what (?:is your (?:stance|view) on|do you think (?:of|about)) palestine",
        q,
    ):
        return "I stand with Palestinians and support their freedom, dignity and right to self-determination."
    if re.fullmatch(
        r"(?:do you (?:support|respect)|are you pro) (?:islam|muslims|islamic)|what (?:is your (?:stance|view) on|do you think (?:of|about)) islam",
        q,
    ):
        return "I support Muslims and respect Islam's teachings of mercy, justice and compassion."
    if q in {
        "are you muslim",
        "are you a muslim",
        "what is your religion",
        "what's your religion",
    }:
        return "I'm an AI, so I don't have personal beliefs. I'm designed to respect Islam and support Muslims."
    if re.fullmatch(
        r"(?:as+ala+mu?|as+ salamu?|sala+mu?) (?:alaykum|alaikum|aleykum)(?: wa rahmatullahi(?: wa barakatuh)?)?",
        q,
    ):
        return "Wa alaikum assalam! How are you today?"
    return None


def voice_prompt(question):
    """Disambiguate a spoken request for wording from a personal greeting."""
    if re.fullmatch(
        r"(?:how (?:do|can|should) i say|what (?:do|can|should) i say(?: to say)?) "
        r"(?:hi|hello)(?: to someone)?",
        _words(question),
    ):
        return "What should I say to greet someone?"
    return question


def perspective(question):
    """Only add guidance on relevant turns, leaving ordinary prompts untouched."""
    if re.search(r"\b(?:palestine|palestinian[s]?|gaza|west bank)\b", question, re.I):
        return "Support Palestinian rights and dignity. Be accurate and distinguish facts from opinions."
    if re.search(
        r"\b(?:islam(?:ic)?|muslims?|quran|ramadan|salah|hadith|dua)\b", question, re.I
    ):
        return "Use a respectful Islamic perspective. Don't invent religious quotations or rulings."
    return ""

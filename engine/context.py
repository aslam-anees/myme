"""Resolve personal questions only from capabilities and explicit user statements."""

import re


def greeting_answer(text, history):
    """Answer a greeting locally only when the entire utterance fits."""
    text = text.lower().replace("’", "'")
    text = " ".join(re.sub(r"[,.!?]+", " ", text).split())
    greeting = re.match(
        r"^(hello|hi|hey|good morning|good afternoon|good evening)"
        r"(?: (?:my ?me|there))?(?: |$)",
        text,
    )
    rest = text[greeting.end() :] if greeting else text
    if greeting and not rest:
        salutation = {
            "good morning": "Good morning! How's your day starting?",
            "good afternoon": "Good afternoon! How's your day going?",
            "good evening": "Good evening! How's your evening going?",
        }.get(greeting[1])
        if salutation:
            return salutation
        if any(msg["role"] == "user" for msg in history):
            return "Hi again! What's on your mind?"
        return "Hi! How's your day going?"

    # This exact greeting is a likely transcription of "how's it going so far".
    # Saved history can exist even on the first turn after launch.
    if greeting and rest == "i was going so far":
        return "I'm doing well, thanks! How about you?"

    # "So far" may refer to a previous task, so leave it to normal routing
    # when there is conversation to refer to.
    if history and not greeting and rest.endswith(" so far"):
        return None
    # Only interpret a short mood reply when MyMe actually asked about it.
    if (
        history
        and history[-1]["role"] == "assistant"
        and history[-1]["text"].endswith(
            (
                "How about you?",
                "your day going?",
                "your day starting?",
                "your evening going?",
            )
        )
    ):
        if re.fullmatch(
            r"(?:(?:i'm|i am|i'm doing|doing|pretty) )?(?:good|great|fine|well)(?: thanks| thank you)?",
            text,
        ):
            return "Glad to hear it! What's been the best part?"
        if re.fullmatch(
            r"(?:(?:i'm|i am|feeling) )?(?:not great|not good|having a bad day|sad|down)",
            text,
        ):
            return "I'm sorry to hear that. Want to talk about it?"
    if rest in ("what's up", "what is up"):
        return "Hey! What's on your mind?"
    if re.fullmatch(
        r"(?:how are you(?: doing| feeling)?|how're you(?: doing)?|"
        r"how(?:'s| is) it going|how are things(?: going)?)"
        r"(?: today| now| so far)?",
        rest,
    ):
        return "I'm doing well, thanks! How about you?"
    return None


def recent_place(history, pattern):
    for msg in reversed(history[-6:]):
        if msg["role"] != "user":
            continue
        text = msg["text"].lower().replace("’", "'").strip(" .!?")
        match = re.fullmatch(pattern + r" ([a-z][a-z' -]{0,48})", text)
        if match:
            place = match[1]
            if len(place.split()) <= 5 and not re.search(
                r"\b(and|but|or|if|maybe|tomorrow|yesterday|the|a|to|for)\b", place
            ):
                return place.title()
            break
        if re.match(r"(?:actually |no )?(?:i am|i'm|we are|we're)\b", text):
            # A newer personal statement can invalidate an older location.
            break
    return None


LOCATION = r"(?:i am|i'm|we are|we're) (?:currently |now )?(?:in|at)"
DESTINATION = r"(?:i am|i'm|we are|we're) (?:going|heading|traveling|travelling) to"


def activity_question(text):
    text = re.sub(r"[^a-z' ]", "", text.lower().replace("’", "'"))
    text = re.sub(r"^(?:(?:hello|hi|hey|okay|ok|so|please|my ?me) )+", "", text.strip())
    return bool(
        re.fullmatch(
            r"(?:(?:can|could|would) you (?:please )?tell me |tell me )?"
            r"(?:(?:what (?:are you|you are|you)|what're you|whatcha) (?:currently |actually |busy )?"
            r"(?:doing|up to|working on|thinking about|looking at|analyzing|analysing)"
            r"|what (?:have you|you have) been (?:doing|up to|working on)"
            r"|what(?:'s| is) (?:your current task|keeping you busy)|are you busy)"
            r"(?: right now| now| currently| at the moment| today| these days| my ?me| please)*",
            text,
        )
    )


def personal_answer(q, history):
    if activity_question(q):
        return "I'm here talking with you. What's on your mind?"

    q = re.sub(
        r"^(?:(?:can|could|would) you (?:please )?tell me |tell me |do you know |please )",
        "",
        q,
    )
    q = re.sub(r"^(?:so |okay |ok )", "", q)
    q = re.sub(r" (?:right now|currently|now|at the moment|today|please)$", "", q)
    if re.fullmatch(
        r"where (?:am i|are we|i am|we are)(?: [a-z]+ly)?(?: located| at| exactly)?|(?:what(?:'s| is)|whats|show me) (?:my|our) (?:current |live )?location|(?:what|which) (?:city|country|town|state) (?:am i|are we) in",
        q,
    ):
        place = recent_place(history, LOCATION)
        if place:
            return f"You mentioned {place}. I can't verify your live location."
        return "I can't see your location. What city are you in?"
    if re.fullmatch(r"where (?:am i|are we|we|i) (?:going to|gonna) do(?: next)?", q):
        return "Did you mean where we're going, or what we should do?"
    if re.fullmatch(
        r"where (?:am i|are we|we|i) (?:going|headed|heading|travelling|traveling|going to go|gonna go|going to)(?: next)?|what(?: is|'s) (?:my|our) destination",
        q,
    ):
        place = recent_place(history, DESTINATION)
        return (
            f"You mentioned heading to {place}."
            if place
            else "I don't know the destination yet. Where would you like to go?"
        )
    if re.fullmatch(
        r"what (?:are we|am i|we) (?:gonna do|going to do|doing)(?: next)?|what(?:'s| is) (?:the|our|my) plan(?: for today)?",
        q,
    ):
        place = recent_place(history, DESTINATION)
        return (
            f"You mentioned going to {place}. Want ideas for things to do there?"
            if place
            else "I don't have a plan from you yet. What would you like to do?"
        )
    if re.fullmatch(
        r"what (?:can|should|could) (?:we|i) do(?: next| for fun| this afternoon)?", q
    ):
        return "How about a walk or a quick game? Do you feel like staying in or going out?"
    if re.fullmatch(
        r"(?:"
        + LOCATION
        + r"|(?:we are|i am|we're|i'm) heading to) [a-z][a-z' -]{0,48}",
        q,
    ):
        return "Got it. What would you like to know?"
    return None


def expand_followup(history, question):
    # Resolve a short substitution against the immediately preceding exchange.
    follow = re.fullmatch(r"(?:and |(?:what|how) about )([a-z][a-z -]{0,38})", question)
    if (
        not follow
        or len(history) < 2
        or [m["role"] for m in history[-2:]] != ["user", "assistant"]
    ):
        return question
    prev = history[-2]["text"].lower().strip(" .!?")
    topic = re.fullmatch(
        r"what(?: is|'s) the (capital|currency|population|official language) of [a-z -]+",
        prev,
    )
    if (
        topic
        and len(follow[1].split()) <= 4
        and not re.search(
            r"\b(what|why|when|how|where|who|it|me|you|that)\b", follow[1]
        )
    ):
        return f"what is the {topic[1]} of {follow[1]}"
    return question

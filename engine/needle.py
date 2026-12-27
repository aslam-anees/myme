"""Needle proposes actions. Only the host can execute a validated proposal."""

import os
import re
from functools import lru_cache
from threading import Lock
from paths import cactus_cache

cactus_cache(setup=__name__ == "__main__")
os.environ["CACTUS_TELEMETRY"] = "0"
_lock = Lock()

# Plain schemas avoid registering executable callbacks with the model.
TOOLS = {
    "image_lookup": ("Find a matching image of one exact public encyclopedia title.", "title"),
    "movie_lookup": ("Find a film's release date, director, cast or runtime.", "title"),
    "web_search": ("Search for current public information or recent events.", "query"),
    "news": ("Search recent news headlines about a topic.", "query"),
    "weather": ("Get current weather in a city.", "city"),
    "forecast": ("Get tomorrow's weather forecast in a city.", "city"),
    "wikipedia": ("Look up an encyclopedia subject.", "query"),
    "calculate": ("Evaluate spoken arithmetic.", "expression"),
    "remember": ("Remember a personal preference locally.", "text"),
    "search_memory": ("Recall a previously saved personal fact.", "query"),
    "add_task": ("Add a task to the user's to-do list.", "task"),
    "complete_task": ("Check off a named task.", "task"),
    "list_tasks": ("Read the user's open tasks.", None),
    "next_task": ("Read the first open task.", None),
    "add_shopping": ("Add groceries to the shopping list.", "item"),
    "remove_shopping": ("Remove a named shopping item.", "item"),
    "list_shopping": ("Read the user's shopping list.", None),
    "save_note": ("Save a dictated note locally.", "text"),
    "find_notes": ("Search saved notes for spoken words.", "query"),
    "list_notes": ("Read the user's latest notes.", None),
    "delete_note": ("Delete one note by exact text.", "text"),
    "daily_briefing": ("Summarize the date, tasks and shopping list.", None),
    "set_reminder": ("Remind the user about a task at a particular time.", "request"),
    "set_alarm": ("Set a wake-up alarm for a time or duration.", "time"),
    "list_reminders": ("Read scheduled reminders.", None),
    "list_alarms": ("Read scheduled alarms.", None),
    "cancel_reminder": ("Cancel one numbered reminder.", "number"),
    "cancel_alarm": ("Cancel one numbered alarm.", "number"),
    "timer": ("Start a countdown for a stated duration.", "duration"),
}


@lru_cache(maxsize=1)
def engine():
    import cactus

    schemas = []
    for name, (description, key) in TOOLS.items():
        fields = {key: {"type": "string"}} if key else {}
        if name == "movie_lookup":
            fields["subject"] = {
                "type": "string",
                "enum": ["release date", "director", "cast", "runtime"],
            }
        schemas.append(
            dict(
                name=name,
                description=description,
                parameters={
                    "type": "object",
                    "properties": fields,
                    "required": list(fields),
                },
            )
        )
    return cactus.Cactus(generation=3, tools=schemas, stateless=True)


def with_subject(text, topic):
    """Resolve terse public references for inference only, never authorize a tool."""
    q = text.lower().strip(" .!?")
    if re.fullmatch(
        r"(?:the )?(?:release date|director|cast|plot|price|population|height|capital|history|age|reviews|specifications)",
        q,
    ):
        return f"Look up the {q.removeprefix('the ')} of {topic}."
    return re.sub(
        r"\b(?:it|that movie|that film|that subject)\b",
        lambda _: topic,
        text,
        flags=re.I,
    )


def planning_text(text, session, title=None):
    """Resolve references locally. Only user-provided live slots reach the planner."""
    if title:
        return f"When does {title} release?"
    q = text.lower().strip(" .!?")
    active, title, _ = getattr(session, "film_focus", (False, None, None))
    if active and title:
        for pattern, subject in (
            (r"who directed (?:it|that movie)", "director"),
            (r"who stars in (?:it|that movie)", "cast"),
            (r"when (?:does|did) (?:it|that movie) come out", "release date"),
            (r"how long is (?:it|that movie)", "runtime"),
        ):
            if re.fullmatch(pattern, q):
                return f"Look up the {subject} of the movie {title}."
    weather = getattr(session, "weather_turn", None)
    if (
        weather
        and weather[1]
        and q
        in (
            "tomorrow",
            "what about tomorrow",
            "how about tomorrow",
            "and tomorrow",
            "will it rain",
            "will it rain tomorrow",
        )
    ):
        return f"What is the weather in {weather[1]} tomorrow?"
    return text


def plan(text, session=None):
    if os.getenv("MYME_NEEDLE") == "0":
        return None
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    from movie import viewing_release

    title = viewing_release(text)
    text = planning_text(text, session, title)
    try:
        with _lock:
            result = engine().complete(text[:600], max_new_tokens=128)
        calls = result.get("function_calls", [])
        # Never silently select the first action of a compound request.
        if not isinstance(calls, list) or len(calls) != 1:
            return None
        for call in calls:
            name, args = call.get("name"), call.get("arguments")
            if (
                name in TOOLS
                and isinstance(args, dict)
                and (
                    (result.get("confidence") or 0) >= 0.45
                    or (title and name == "movie_lookup")
                )
            ):
                key = TOOLS[name][1]
                if key is None:
                    return (name, "") if not args else None
                if (
                    set(args)
                    - {key}
                    - ({"subject"} if name == "movie_lookup" else set())
                ):
                    return None
                value = args.get(key)
                if (
                    isinstance(value, str)
                    and value.isprintable()
                    and 0 < len(value.strip()) <= 100
                ):
                    return name, value.strip()
    except Exception:
        # Older installations still have the deterministic voice routes.
        return None


def search_plan(approved, initial):
    """Constrain public inference to the screened request, even after a bad route."""
    from public_query import Plan, clean

    allowed = {"web_search", "wikipedia", "news", "movie_lookup", "weather", "forecast"}
    choice = initial
    if not choice or choice[0] not in allowed:
        choice = plan("Search the web for " + approved.query)
    if choice and choice[0] in allowed and clean(choice[1]) == clean(approved.topic):
        if (
            approved.kind == "research"
            and choice[0] == "news"
            and re.search(r"\b(?:latest|news|updates?)\b", approved.query)
        ):
            return Plan("news", approved.topic, approved.topic)
        if (
            approved.kind == "research"
            and choice[0] == "wikipedia"
            and approved.query.lower().startswith(("define ", "explain ", "describe "))
        ):
            return Plan("fact", "what is " + approved.topic, approved.topic)
    return approved


def image_subject(tag):
    """Only the exact title selected by the evidence adapter can be illustrated."""
    if not isinstance(tag, dict) or tag.get("kind") not in ("portrait", "illustration"):
        return None
    title = tag.get("query", "")
    if not re.fullmatch(r"[\w :'-]{2,80}", title):
        return None
    proposal = plan(f"Find a matching image of {title}")
    if (
        proposal
        and proposal[0] in ("image_lookup","wikipedia", "web_search")
        and proposal[1].casefold() == title.casefold()
    ):
        return proposal[1]
    # A free-form model answer cannot expand or replace the verified subject.
    return title


def proposal(call, question):
    """Only offer previewable actions with words spoken on this turn."""
    if not call or re.search(
        r"\b(no|not|never|cancel|stop|don't|dont|forget|remember|my|private)\b",
        question.replace("’", "'"),
        re.I,
    ):
        return None
    name, value = call
    if not re.search(
        r"(?<!\w)" + re.escape(value) + r"(?!\w)", question, re.I
    ) or not re.fullmatch(r"[\w '.,-]+", value):
        return None
    kind = {"web_search": "web", "wikipedia": "search", "movie_lookup": "web"}.get(
        name, name
    )
    if name == "movie_lookup":
        # Keep the requested fact when Needle only extracted the film title.
        if re.search(r"\b(releas\w*|comes? out|coming out)\b", question, re.I):
            value += " movie release date"
        elif re.search(r"\bdirect\w*\b", question, re.I):
            value += " movie director"
    if kind in (
        "web",
        "news",
        "search",
        "weather",
        "forecast",
        "maps",
        "youtube",
        "images",
    ):
        return kind, value


if __name__ == "__main__":
    import cactus

    engine().complete("Search for lunar eclipses")
    cactus.Mirage()

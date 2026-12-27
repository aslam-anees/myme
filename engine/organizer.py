"""Local voice organizer. Only the current utterance supplies edits."""

import re
import region

from memory import MAX_LENGTH, MAX_MEMORIES, _SENSITIVE

_TASKS = r"(?:(?:my|the) )?(?:tasks|to[ -]?do list|task list)"
_SHOPPING = r"(?:(?:my|the) )?(?:shopping|grocery|groceries) list"
_NOTES = r"(?:(?:my|the) )?(?:latest |recent )?notes"
_READ = r"(?:show(?: me)?|read(?: me)?|list|what(?:'s| is) on|what are)"
_PATTERNS = (
    ("add_task", rf"(?:add|put) (.+) (?:to|on) {_TASKS}"),
    (
        "add_task",
        r"(?:add|create|make) (?:a |new |a new )?(?:task|to[ -]?do)[: ,]+(?:to )?(.+)",
    ),
    ("complete_task", rf"(?:remove|delete) (.+) from {_TASKS}"),
    ("complete_task", r"(?:complete|finish|check off) (?:the |my )?task[: ,]+(.+)"),
    (
        "complete_task",
        r"mark (?:the task |task )?(.+?) (?:as )?(?:done|complete|completed)",
    ),
    ("list_tasks", rf"{_READ} {_TASKS}|what do i (?:have|need) to do(?: today)?"),
    (
        "next_task",
        r"(?:(?:what(?:'s| is)|read|show me) )?my next task|what(?:'s| is) next on my list",
    ),
    ("add_shopping", rf"(?:add|put) (.+) (?:to|on) {_SHOPPING}"),
    ("remove_shopping", rf"(?:remove|delete|take|check) (.+) (?:from|off) {_SHOPPING}"),
    ("list_shopping", rf"{_READ} {_SHOPPING}|what do i need to buy"),
    (
        "save_note",
        r"(?:(?:take|make|save|write) (?:a |a new )?note|note down|note)[: ,]+(?:that )?(.+)",
    ),
    (
        "find_notes",
        r"(?:search|find|show(?: me)?|read) (?:my )?notes (?:about|for|on|containing) (.+)",
    ),
    ("delete_note", r"(?:delete|remove) (?:the |my )?note[: ,]+(?:that says )?(.+)"),
    ("list_notes", rf"{_READ} {_NOTES}"),
    (
        "daily_briefing",
        r"(?:(?:give me|read(?: me)?|show me) )?(?:(?:my|a|today's) )?(?:daily |morning )?briefing|brief me(?: for today)?",
    ),
)
_LISTS = {"tasks": _TASKS, "shopping": _SHOPPING, "notes": _NOTES}


_PAGES = (
    "one two three four five six seven eight nine ten eleven twelve thirteen".split()
)


def command(raw, proposal):
    text = " ".join(raw.replace("’", "'").split()).strip(" .!?,")
    text = re.sub(
        r"^(?:(?:hey )?my ?me[, ]+)?(?:(?:can|could|would) you )?(?:please[, ]+)?",
        "",
        text,
        flags=re.I,
    )
    page = re.search(r"[, ]+page (\d{1,2}|" + "|".join(_PAGES) + ")$", text, re.I)
    if page:
        for key, pattern in _LISTS.items():
            if re.fullmatch(rf"{_READ} {pattern}", text[: page.start()], re.I):
                word = page[1].lower()
                return "list_" + key, int(word) if word.isdigit() else _PAGES.index(
                    word
                ) + 1
    for name, pattern in _PATTERNS:
        if match := re.fullmatch(pattern, text, re.I):
            return name, match[1].strip(" ,:") if match.groups() else ""
    # Allow Needle to recognize extra ways of asking for a private list.
    # A proposed edit, inferred item or standalone topic is never sufficient.
    if proposal:
        if (
            proposal[0] == "find_notes"
            and (
                m := re.fullmatch(
                    r"(?:what (?:did i write|do my notes say)|look (?:in|through) my notes|check my notes) (?:about|for|on) (.+)",
                    text,
                    re.I,
                )
            )
            and m[1].casefold() == proposal[1].casefold()
        ):
            return "find_notes", m[1]
        request = r"(?:tell me(?: what(?:'s| is) (?:in|on))?|go over|walk me through|recite|read out)"
        for key, pattern in _LISTS.items():
            if proposal[0] == "list_" + key and re.fullmatch(
                rf"{request} (?=my ){pattern}", text, re.I
            ):
                return proposal[0], ""


def _summary(items, label, page=1):
    if not items:
        return f"Your {label} is empty."
    start = (page - 1) * 5
    if start < 0 or start >= len(items):
        return f"There's no page {page} in your {label}."
    parts = [
        f"Your {label} has {len(items)} " + ("item." if len(items) == 1 else "items.")
    ]
    parts.extend(item + "." for item in items[start : start + 5])
    if len(items) > start + 5:
        parts.append(f"And {len(items) - start - 5} more.")
    return " ".join(parts)


def run(command, state):
    """Return a spoken reply and an optional atomic vault replacement."""
    name, value = command
    if state is None:
        return "Please update the MyMe engine to use lists and notes.", None
    if name == "daily_briefing":
        today = region.local().date()
        return " ".join(
            (
                f"Today is {today:%A, %B} {today.day}.",
                _summary(state["tasks"], "task list"),
                _summary(state["shopping"], "shopping list"),
            )
        ), None
    if name == "next_task":
        tasks = state["tasks"]
        return (
            f"Your next task is {tasks[0]}." if tasks else "Your task list is empty."
        ), None
    key = {
        "task": "tasks",
        "tasks": "tasks",
        "shopping": "shopping",
        "note": "notes",
        "notes": "notes",
    }[name.split("_")[-1]]
    label = {"tasks": "task list", "shopping": "shopping list", "notes": "notebook"}[
        key
    ]
    items = state[key]
    if name == "find_notes":
        words = set(re.findall(r"\w+", value.casefold()))
        hits = [
            s
            for s in reversed(items)
            if value.casefold() in s.casefold()
            or (len(words) > 1 and words <= set(re.findall(r"\w+", s.casefold())))
        ]
        hits.sort(key=lambda s: value.casefold() not in s.casefold())
        return (_summary(hits, "selection") if hits else "No matching notes."), None
    if name.startswith("list_"):
        return _summary(
            items[::-1] if key == "notes" else items, label, 1 if value == "" else value
        ), None
    if not value or len(value) > MAX_LENGTH or _SENSITIVE.search(value):
        return "Please use a short item without sensitive information.", None
    existing = {item.casefold(): item for item in items}
    updated = items.copy()
    if name in ("complete_task", "remove_shopping", "delete_note"):
        target = existing.get(value.casefold())
        if not target:
            return f"I couldn't find that exact item in your {label}.", None
        updated.remove(target)
        reply = f"Removed {target} from your {label}."
    else:
        additions = (
            re.split(r",\s*(?:and )?|\s+and\s+", value, flags=re.I)
            if key == "shopping"
            else [value]
        )
        for item in additions:
            item = item.strip()
            if item and item.casefold() not in existing:
                existing[item.casefold()] = item
                updated.append(item)
        if updated == items:
            return f"Already in your {label}.", None
        if len(updated) > MAX_MEMORIES:
            return (
                f"There's not enough room in your {label}. Remove an item first.",
                None,
            )
        reply = f"Added {', '.join(updated[len(items) :])} to your {label}."
    return reply, {**state, key: updated}

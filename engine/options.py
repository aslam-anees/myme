"""Private device preferences, search and explicit speaker enrollment."""

import region
from vocabulary import Vocabulary
from speakers import Profiles, enroll, MODEL


def initialize(archive):
    archive.vocabulary = Vocabulary(archive)
    archive.profiles = Profiles(archive)
    region.select(archive.setting("region", "Device"))


def respond(archive, request, stop, notify):
    profiles = archive.profiles
    op = request["action"]
    result = {}
    if op == "search":
        return archive.search(
            request.get("query", "")[:160],
            request.get("chat", []),
            request.get("source", "All"),
            request.get("offset", 0),
        )
    if op == "region":
        region.select(request["zone"])
        archive.set_setting("region", region.selected)
        result["message"] = "Region saved"
    elif op == "enroll":
        if not MODEL.is_file():
            raise ValueError("Run Setup to install the speaker model.")
        vector = enroll(stop, notify)
        if stop.is_set():
            raise InterruptedError
        profiles.set_owner(vector)
        result["message"] = "Your voice is enrolled as Me."
    elif op == "rename":
        person = profiles.people.get(request["key"], {})
        before = person.get("name")
        if before == f"Other {request['key']}":
            before = None
        profiles.rename(request["key"], request["name"])
        result["message"] = "Speaker updated across history."
        if before:
            try:
                archive.vocabulary.change(before, person["name"], rename=True)
                result["message"] += " Pronunciation saved in Words."
            except ValueError as exc:
                result["message"] += f" Spelling not saved. {exc}"
    elif op in ("correct", "remove"):
        archive.vocabulary.change(
            request["heard"], request["spelling"] if op == "correct" else None
        )
        result["message"] = (
            "Pronunciation saved" if op == "correct" else "Correction removed"
        )
    elif op == "forget":
        profiles.people.clear()
        profiles.pending = None
        profiles.save()
        result["message"] = "Voice profiles removed. Transcripts remain."
    elif op != "show":
        raise ValueError("Unknown setting.")
    return dict(
        **result,
        persistent=archive.persistent,
        region=region.selected,
        clock=region.display(region.local().timestamp()),
        regions=region.regions(),
        enrolled=profiles.enabled,
        corrections=list(reversed(list(archive.vocabulary.words.items()))),
        speakers=[
            dict(key=key, name=person["name"], inferred=person.get("inferred", False))
            for key, person in profiles.people.items()
            if key != "me"
        ],
    )

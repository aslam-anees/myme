"""Local console for configuring the Pi without exposing the archive on UART."""

import json
import subprocess


def request(process, action, **fields):
    body = json.dumps(dict(action=action, **fields))
    print(
        json.dumps(dict(id=0, event="options", text=body)),
        file=process.stdin,
        flush=True,
    )
    for line in process.stdout:
        event = json.loads(line)
        if event["event"] != "options":
            continue
        result = json.loads(event["text"])
        if "progress" in result:
            print(result["progress"], flush=True)
            continue
        if "error" in result:
            print(result["error"])
        return result
    raise RuntimeError("Check the local voice runtime installation.")


def main():
    with subprocess.Popen(
        ["bin/pi5/myme-engine", "--local-options"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as process:
        try:
            while True:
                status = request(process, "show")
                print(
                    status["region"],
                    status["clock"],
                    "·",
                    "Enrolled" if status["enrolled"] else "Not enrolled",
                )
                if not status["persistent"]:
                    print("Session only. Check the key file before configuring.")
                choice = input(
                    "[s] Search  [r] Region  [e] Enroll me  [n] Names  [w] Words  [f] Forget voices  [q] Quit > "
                )
                if choice == "q":
                    break
                if choice == "s":
                    query = input("Words, name or date > ")
                    offset = 0
                    while True:
                        result = request(process, "search", query=query, offset=offset)
                        for row in result.get("rows", []):
                            print(row["when"], row["source"], row["who"], row["text"])
                        if not result.get("more") or input("More? [y/N] ") != "y":
                            break
                        offset += 40
                elif choice == "r":
                    query = input("Filter by city or region > ").casefold()
                    print(
                        "  ".join(
                            z
                            for z in status["regions"]
                            if query in z.casefold().replace("_", " ")
                        )
                    )
                    if zone := input("Zone or Device > "):
                        request(process, "region", zone=zone)
                elif choice == "e":
                    request(process, "enroll")
                elif choice == "w":
                    for heard, spelling in status["corrections"]:
                        print(heard, "→", spelling)
                    if heard := input("Heard > "):
                        spelling = input("Correct spelling (blank removes) > ")
                        request(
                            process,
                            "correct" if spelling else "remove",
                            heard=heard,
                            spelling=spelling,
                        )
                elif choice == "n":
                    for person in status["speakers"]:
                        print(
                            person["key"],
                            person["name"],
                            "?" if person["inferred"] else "",
                        )
                    if key := input("Speaker number to edit > "):
                        request(process, "rename", key=key, name=input("Name > "))
                elif choice == "f" and input("Delete all profiles? [y/N] ") == "y":
                    request(process, "forget")
        finally:
            process.stdin.close()


if __name__ == "__main__":
    main()

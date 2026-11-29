"""Exercise the trial example through the original radio operations."""
import json

from tests.support import RadioSession


OPENING_INPUTS = {"mic_a": 4, "line_b": 0}
WINDOW_INPUTS = ({"mic_a": 8, "line_b": 4}, {"mic_a": 4, "line_b": -3})


def require_ok(response):
    status, body = response
    if status != 200:
        raise RuntimeError(f"expected HTTP 200, got {status}: {body}")
    return body


def open_example(radio, show):
    revision = f"{show}-edition"
    require_ok(radio.route("mic_a", "A", 1))
    require_ok(radio.route("line_b", "B", 1))
    require_ok(radio.director("POST", "/programs", {
        "program_id": revision,
        "source_ids": ["station-id", "guest-id", "station-id"],
        "limit": 10,
    }))
    first = require_ok(radio.broadcast(show, 1, OPENING_INPUTS, revision))
    return revision, first


def observe_ordinary_run(radio, show, gain):
    revision, first = open_example(radio, show)
    require_ok(radio.route("mic_a", "A", gain))
    frames = [first]
    for beat, inputs in enumerate(WINDOW_INPUTS, start=2):
        frames.append(require_ok(radio.broadcast(show, beat, inputs, revision)))
    state = require_ok(radio.director("GET", f"/shows/{show}"))
    return {"samples": [frame["sample"] for frame in frames], "next_beat": state["next_beat"]}


def main():
    with RadioSession() as radio:
        actual = {
            "ordinary_a": observe_ordinary_run(radio, "example-a", 1),
            "ordinary_b": observe_ordinary_run(radio, "example-b", 2),
        }
    expected = {
        "ordinary_a": {"samples": [4, 10, 1], "next_beat": 4},
        "ordinary_b": {"samples": [4, 10, 5], "next_beat": 4},
    }
    if actual != expected:
        raise RuntimeError(f"unexpected ordinary broadcast: {actual}; expected {expected}")
    print(json.dumps(actual, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

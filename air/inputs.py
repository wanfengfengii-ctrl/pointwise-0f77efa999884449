from dataclasses import dataclass

from desk.gain import apply_gain
from desk.routes import list_active_routes
from radio_http import BusinessError, identifier, integer


@dataclass(frozen=True)
class CapturedInput:
    port: str
    person: str
    gain: int
    input_sample: int
    contribution: int


def normalize_inputs(inputs):
    if not isinstance(inputs, dict) or not inputs:
        raise BusinessError(400, 'no_effective_inputs')
    normalized = {identifier(port, 'inputs'): integer(sample, port) for port, sample in inputs.items()}
    return dict(sorted(normalized.items()))


def capture_inputs(db, inputs):
    captured = tuple(
        CapturedInput(route.port, route.person, route.gain, inputs[route.port],
                      apply_gain(inputs[route.port], route.gain))
        for route in list_active_routes(db) if route.port in inputs
    )
    if not captured:
        raise BusinessError(400, 'no_effective_inputs')
    return captured

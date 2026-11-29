from dataclasses import dataclass

from air.inputs import CapturedInput, capture_inputs, normalize_inputs
from air.mix import mix_contributions
from program.lookup import get_beat_slot, get_revision


@dataclass(frozen=True)
class PreviewResult:
    revision: str
    beat: int
    source_id: str
    sample: int
    routes: tuple[CapturedInput, ...]


def preview_frame(db, revision, beat, inputs):
    program = get_revision(db, revision)
    slot = get_beat_slot(db, program.revision, beat)
    routes = capture_inputs(db, normalize_inputs(inputs))
    sample = mix_contributions((route.contribution for route in routes), program.limit)
    return PreviewResult(program.revision, slot.beat, slot.source_id, sample, routes)

from dataclasses import dataclass

from program.sources import find_source
from radio_http import BusinessError, identifier, positive_integer


@dataclass(frozen=True)
class BeatSlot:
    beat: int
    source_id: str


@dataclass(frozen=True)
class RundownDraft:
    program_id: str
    limit: int
    beats: tuple[BeatSlot, ...]


def build_rundown(db, program_id, source_ids, limit):
    program_id = identifier(program_id, 'program_id')
    limit = positive_integer(limit, 'limit')
    if not isinstance(source_ids, list) or not source_ids:
        raise BusinessError(400, 'empty_or_invalid_rundown')
    beats = []
    for beat, source_id in enumerate(source_ids, 1):
        source_id = identifier(source_id, 'source_ids')
        source = find_source(db, source_id)
        if source is None:
            raise BusinessError(404, 'unknown_source', source_id=source_id, beat=beat)
        beats.append(BeatSlot(beat, source.source_id))
    return RundownDraft(program_id, limit, tuple(beats))

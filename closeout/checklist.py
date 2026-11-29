from dataclasses import dataclass

from program.lookup import FrozenRevision


@dataclass(frozen=True)
class RequiredDelivery:
    beat: int
    seat: str


@dataclass(frozen=True)
class ShowChecklist:
    program: FrozenRevision
    deliveries: tuple[RequiredDelivery, ...]


def build_checklist(program, seats):
    deliveries = tuple(RequiredDelivery(slot.beat, seat) for slot in program.beats for seat in seats)
    return ShowChecklist(program, deliveries)

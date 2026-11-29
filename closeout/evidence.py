from dataclasses import dataclass
import sqlite3

from air.frames import AirFrame, list_show_frames
from air.shows import find_show
from monitor.receipts import ClaimReceipt, list_show_receipts
from monitor.seats import list_ordinary_seats
from monitor.store import monitor_read_snapshot
from program.lookup import FrozenRevision, get_revision
from radio_http import BusinessError


@dataclass(frozen=True)
class ShowEvidence:
    show: str
    program: FrozenRevision
    frames: tuple[AirFrame, ...]
    seats: tuple[str, ...]
    claims: tuple[ClaimReceipt, ...]


def read_show_evidence(db, monitor_database, show):
    state = find_show(db, show)
    if state is None:
        raise BusinessError(404, 'unknown_show', show=show)
    program = get_revision(db, state.revision)
    frames = list_show_frames(db, show)
    try:
        with monitor_read_snapshot(monitor_database) as monitor:
            seats = list_ordinary_seats(monitor)
            claims = list_show_receipts(monitor, show)
    except sqlite3.OperationalError as error:
        raise BusinessError(503, 'monitor_evidence_unavailable') from error
    return ShowEvidence(show, program, frames, seats, claims)

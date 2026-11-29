from dataclasses import dataclass

from monitor.intake import find_received_frame
from monitor.receipts import find_receipt, record_first_delivery
from monitor.seats import require_ordinary_seat
from radio_http import BusinessError, identifier, positive_integer


@dataclass(frozen=True)
class ClaimRequest:
    request_id: str
    seat: str
    show: str
    beat: int

    @classmethod
    def from_payload(cls, body):
        return cls(identifier(body.get('request_id'), 'request_id'),
                   identifier(body.get('seat'), 'seat'), identifier(body.get('show'), 'show'),
                   positive_integer(body.get('beat'), 'beat'))


def claim_public_frame(db, request):
    prior = find_receipt(db, request.request_id)
    if prior is not None:
        if (request.seat, request.show, request.beat) != (prior.seat, prior.show, prior.beat):
            raise BusinessError(409, 'claim_request_conflict', request_id=request.request_id)
        return prior
    require_ordinary_seat(db, request.seat)
    frame = find_received_frame(db, request.show, request.beat)
    if frame is None:
        return None
    return record_first_delivery(db, request.request_id, request.seat, frame)

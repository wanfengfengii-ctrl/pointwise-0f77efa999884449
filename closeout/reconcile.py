from dataclasses import asdict, dataclass

from air.transfer import public_transfer_payload
from closeout.checklist import RequiredDelivery, ShowChecklist
from closeout.evidence import ShowEvidence
from monitor.receipts import ClaimReceipt


@dataclass(frozen=True)
class Reconciliation:
    unbroadcast: tuple[int, ...]
    unclaimed: tuple[RequiredDelivery, ...]
    frames: tuple[dict, ...]
    claims: tuple[ClaimReceipt, ...]


def reconcile_show(checklist: ShowChecklist, evidence: ShowEvidence):
    expected = {slot.beat: slot.source_id for slot in checklist.program.beats}
    by_beat = {
        frame.receipt.beat: public_transfer_payload(frame)
        for frame in evidence.frames
        if frame.receipt.show == evidence.show
        and frame.receipt.revision == checklist.program.revision
        and expected.get(frame.receipt.beat) == frame.receipt.source_id
    }
    first = {}
    for claim in evidence.claims:
        public = by_beat.get(claim.beat)
        if (public is not None and claim.show == evidence.show
                and claim.origin == public['origin'] and claim.sample == public['sample']
                and claim.public_receipt == public['receipt']):
            first.setdefault(RequiredDelivery(claim.beat, claim.seat), claim)

    unbroadcast = tuple(beat for beat in expected if beat not in by_beat)
    unclaimed = []
    claims = []
    for required in checklist.deliveries:
        if required.beat not in by_beat:
            continue
        claim = first.get(required)
        if claim is None:
            unclaimed.append(required)
        else:
            claims.append(claim)
    return Reconciliation(unbroadcast, tuple(unclaimed),
                          tuple(by_beat[beat] for beat in expected if beat in by_beat), tuple(claims))

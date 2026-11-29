from dataclasses import asdict
import json

from closeout.checklist import build_checklist
from closeout.evidence import read_show_evidence
from closeout.history import find_report
from closeout.reconcile import reconcile_show
from radio_http import BusinessError


def create_report_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS sealed_reports (
        report_id TEXT PRIMARY KEY,
        show_id TEXT NOT NULL REFERENCES shows(show_id),
        contents TEXT NOT NULL
    )''')


def seal_report(db, monitor_database, report_id, show):
    prior = find_report(db, report_id)
    if prior is not None:
        if prior.show != show:
            raise BusinessError(409, 'report_show_conflict', report_id=report_id)
        return prior.contents

    evidence = read_show_evidence(db, monitor_database, show)
    checklist = build_checklist(evidence.program, evidence.seats)
    result = reconcile_show(checklist, evidence)
    if result.unbroadcast or result.unclaimed:
        return {
            'status': 'unsettled', 'report_id': report_id, 'show': show,
            'unbroadcast': list(result.unbroadcast),
            'unclaimed': [asdict(required) for required in result.unclaimed],
        }

    report = {
        'status': 'sealed', 'report_id': report_id, 'show': show,
        'program': asdict(checklist.program), 'frames': list(result.frames),
        'claims': [asdict(claim) for claim in result.claims],
    }
    db.execute('INSERT INTO sealed_reports VALUES (?, ?, ?)', (report_id, show, json.dumps(report)))
    return report

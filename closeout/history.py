from dataclasses import dataclass
import json


@dataclass(frozen=True)
class SealedReport:
    report_id: str
    show: str
    contents: dict


def find_report(db, report_id):
    row = db.execute('SELECT show_id, contents FROM sealed_reports WHERE report_id = ?',
                     (report_id,)).fetchone()
    if row is None:
        return None
    return SealedReport(report_id, row['show_id'], json.loads(row['contents']))

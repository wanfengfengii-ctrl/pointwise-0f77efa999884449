from program.revisions import find_revision_id, freeze_revision
from program.rundown import build_rundown
from program.sources import find_source, register_source


def seed_program_examples(db, examples):
    for source in examples['sources']:
        if find_source(db, source['source_id']) is None:
            register_source(db, source['source_id'], source['samples'])
    program = examples['program']
    if find_revision_id(db, program['program_id']) is None:
        draft = build_rundown(db, program['program_id'], program['source_ids'], program['limit'])
        freeze_revision(db, draft)

from fastapi import APIRouter, Body

from src.controllers.dependencies import Db, Writer
from src.services.range_workflow import resume_run_ranges

router = APIRouter()


def _resume(payload: dict, session, actor):
    run_id = int(payload.get('run_id') or payload.get('runId') or payload.get('id'))
    return resume_run_ranges(
        session, run_id, actor.id,
        only_unresolved=bool(payload.get('only_unresolved', True)),
        max_boxes=payload.get('max_boxes'),
        max_depth=payload.get('max_depth'),
        crash_after=payload.get('crash_after'),
        part_id=payload.get('part_id'),
        part_ids=payload.get('part_ids'),
    )


@router.post('/resume')
def resume_root(session: Db, actor: Writer, payload: dict = Body(...)):
    return _resume(payload, session, actor)


@router.post('/ranges/resume')
def resume_ranges_root(session: Db, actor: Writer, payload: dict = Body(...)):
    return _resume(payload, session, actor)


@router.post('/range-checks/resume')
def resume_range_checks(session: Db, actor: Writer, payload: dict = Body(...)):
    return _resume(payload, session, actor)


@router.post('/range-investigations/resume')
def resume_range_investigations(session: Db, actor: Writer, payload: dict = Body(...)):
    return _resume(payload, session, actor)


@router.post('/handovers/{handover_id}/resume')
def resume_handover(handover_id: int, session: Db, actor: Writer, payload: dict | None = Body(default=None)):
    from src.models.handover_order import HandoverOrder
    order = session.get(HandoverOrder, handover_id)
    run_id = order.run_id if order else handover_id
    options = payload or {}
    return resume_run_ranges(session, run_id, actor.id,
                             only_unresolved=bool(options.get('only_unresolved', True)),
                             max_boxes=options.get('max_boxes'),
                             max_depth=options.get('max_depth'))

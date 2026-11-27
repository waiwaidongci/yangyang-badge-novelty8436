from fastapi import APIRouter, Body

from src.controllers.dependencies import Actor, Admin, Db, Writer
from src.controllers.report import report_csv, report_detail
from src.models.range_finding import RangeFinding
from src.schemas.reviews import ReviewCreate, ReviewInfo
from src.schemas.runs import RunCreate, RunInfo
from sqlalchemy import select
from src.services import reviews, runs
from src.services.handovers import (
    finding_info, handover_detail, physical_destination, post_sign_basis,
    record_judgment, signed_disposition,
)
from src.services.range_workflow import resume_run_ranges

router = APIRouter(prefix='/runs')


@router.get('', response_model=list[RunInfo])
def list_all(session: Db, actor: Actor):
    return runs.list_runs(session, actor)


@router.post('', response_model=RunInfo, status_code=202)
def create(payload: RunCreate, session: Db, actor: Writer):
    return runs.create_run(session, payload, actor)


@router.get('/{run_id}')
def detail(run_id: int, session: Db, actor: Actor):
    return report_detail(session, run_id, actor)


@router.post('/{run_id}/review', response_model=ReviewInfo, status_code=201)
def review(run_id: int, payload: ReviewCreate, session: Db, actor: Admin):
    return reviews.submit(session, run_id, payload, actor)


@router.post('/{run_id}/handover/sign', response_model=ReviewInfo, status_code=201)
def sign_handover(run_id: int, payload: ReviewCreate, session: Db, actor: Admin):
    return reviews.submit(session, run_id, payload, actor)


@router.get('/{run_id}/handover')
def get_handover(run_id: int, session: Db, actor: Actor):
    run, review = runs.get_run(session, run_id, actor)
    return handover_detail(session, run, review)


@router.get('/{run_id}/handovers')
def get_handovers_alias(run_id: int, session: Db, actor: Actor):
    return get_handover(run_id, session, actor)


@router.post('/{run_id}/range-findings', status_code=201)
@router.post('/{run_id}/range-judgments', status_code=201)
@router.post('/{run_id}/judgments', status_code=201)
def submit_range_judgment(run_id: int, payload: dict, session: Db, actor: Writer):
    runs.get_run(session, run_id, actor)
    part_id = payload.get('part_id') or payload.get('partId')
    if part_id is None:
        raise ValueError('缺少 part_id')
    verdict = payload.get('verdict') if isinstance(payload.get('verdict'), dict) else payload
    finding = record_judgment(session, run_id, str(part_id), verdict,
                              payload.get('item') if isinstance(payload.get('item'), dict) else payload,
                              actor_id=actor.id, commit=True)
    return finding_info(finding)


@router.get('/{run_id}/range-findings')
def range_findings(run_id: int, session: Db, actor: Actor):
    runs.get_run(session, run_id, actor)
    rows = session.scalars(select(RangeFinding).where(RangeFinding.run_id == run_id).order_by(RangeFinding.id)).all()
    return [{'part_id': f.part_id, 'status': f.status, 'verdict': f.verdict,
             'action': f.action, 'section': f.section, 'reason': f.reason,
             'settled_at': f.settled_at, 'basis_only': f.basis_only,
             'included_in_signed_order': f.included_in_signed_order} for f in rows]


@router.get('/{run_id}/post-sign-basis')
def get_post_sign_basis(run_id: int, session: Db, actor: Actor):
    runs.get_run(session, run_id, actor)
    return post_sign_basis(session, run_id)


@router.get('/{run_id}/disposition')
def get_disposition(run_id: int, session: Db, actor: Actor):
    runs.get_run(session, run_id, actor)
    return {'run_id': run_id, 'physical_disposition': signed_disposition(session, run_id)}


@router.get('/{run_id}/disposition/{part_id}')
def get_part_disposition(run_id: int, part_id: str, session: Db, actor: Actor):
    runs.get_run(session, run_id, actor)
    return {'run_id': run_id, 'part_id': part_id,
            'physical_destination': physical_destination(session, run_id, part_id)}


@router.post('/{run_id}/resume')
def resume_ranges(run_id: int, session: Db, actor: Writer, payload: dict | None = Body(default=None)):
    options = payload or {}
    return resume_run_ranges(
        session, run_id, actor.id,
        only_unresolved=bool(options.get('only_unresolved', True)),
        max_boxes=options.get('max_boxes'),
        max_depth=options.get('max_depth'),
        crash_after=options.get('crash_after'),
        part_id=options.get('part_id'),
        part_ids=options.get('part_ids'),
    )


@router.post('/{run_id}/ranges/resume')
def resume_ranges_alias(run_id: int, session: Db, actor: Writer, payload: dict | None = Body(default=None)):
    return resume_ranges(run_id, session, actor, payload)


@router.get('/{run_id}/export/{key}')
def export(run_id: int, key: str, session: Db, actor: Actor):
    return report_csv(session, run_id, key, actor)

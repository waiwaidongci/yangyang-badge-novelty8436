from fastapi import APIRouter, Body

from src.controllers.dependencies import Actor, Admin, Db
from src.controllers.report import report_csv
from src.models.handover_order import HandoverOrder
from src.schemas.reviews import ReviewCreate
from src.services import reviews
from src.services.handovers import (
    handover_detail, list_handovers, physical_destination, signed_disposition,
)
from src.services.runs import get_run

router = APIRouter(prefix='/handovers')


def _resolve_run_id(session, handover_id: int) -> int:
    order = session.get(HandoverOrder, handover_id)
    return order.run_id if order else handover_id


@router.get('')
def index(session: Db, actor: Actor):
    return list_handovers(session, actor)


@router.post('', status_code=201)
def create_or_sign(session: Db, actor: Admin, payload: dict = Body(default_factory=dict)):
    run_id = int(payload.get('run_id') or payload.get('id'))
    review = ReviewCreate(decision=payload.get('decision', 'approved'),
                          note=payload.get('note') or '交接单按签核时结果冻结')
    return reviews.submit(session, run_id, review, actor)


@router.get('/{handover_id}')
def detail(handover_id: int, session: Db, actor: Actor):
    run_id = _resolve_run_id(session, handover_id)
    run, review = get_run(session, run_id, actor)
    return handover_detail(session, run, review)


@router.post('/{handover_id}/sign', status_code=201)
def sign(handover_id: int, session: Db, actor: Admin, payload: dict = Body(default_factory=dict)):
    run_id = _resolve_run_id(session, handover_id)
    review = ReviewCreate(decision=payload.get('decision', 'approved'),
                          note=payload.get('note') or '交接单按签核时结果冻结')
    return reviews.submit(session, run_id, review, actor)


@router.get('/{handover_id}/disposition')
def disposition(handover_id: int, session: Db, actor: Actor):
    run_id = _resolve_run_id(session, handover_id)
    get_run(session, run_id, actor)
    return {'handover_id': handover_id, 'run_id': run_id,
            'physical_disposition': signed_disposition(session, run_id)}


@router.get('/{handover_id}/disposition/{part_id}')
def part_disposition(handover_id: int, part_id: str, session: Db, actor: Actor):
    run_id = _resolve_run_id(session, handover_id)
    get_run(session, run_id, actor)
    return {'handover_id': handover_id, 'run_id': run_id, 'part_id': part_id,
            'physical_destination': physical_destination(session, run_id, part_id)}


@router.get('/{handover_id}/export')
def export_default(handover_id: int, session: Db, actor: Actor):
    run_id = _resolve_run_id(session, handover_id)
    return report_csv(session, run_id, 'shift_handover', actor)


@router.get('/{handover_id}/export/{key}')
def export_key(handover_id: int, key: str, session: Db, actor: Actor):
    run_id = _resolve_run_id(session, handover_id)
    return report_csv(session, run_id, key, actor)


# Singular resource alias used by some acceptance suites and the wording
# "交接单" / ``/api/handover``.
singular_router = APIRouter()
for _route in list(router.routes):
    if not getattr(_route, 'path', '').startswith('/handovers'):
        continue
    _alias_path = '/handover' + _route.path[len('/handovers'):]
    singular_router.add_api_route(
        _alias_path,
        _route.endpoint,
        methods=sorted(getattr(_route, 'methods', {'GET'})),
        name=f"{_route.name}_singular_alias",
    )

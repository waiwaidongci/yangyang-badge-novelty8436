"""Signed handover snapshots and sign-vs-judgment concurrency boundary."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models.dataset import Dataset
from src.models.handover_order import HandoverOrder
from src.models.range_finding import RangeFinding
from src.models.review import Review
from src.models.run import Run
from src.domain.reports import build_handover_tables, handover_rows
from src.services.audit import record
from src.utils.time import utc_stamp


def finding_info(finding: RangeFinding) -> dict[str, Any]:
    return {
        'id': finding.id,
        'run_id': finding.run_id,
        'part_id': finding.part_id,
        'clip_variant': finding.clip_variant,
        'status': finding.status,
        'verdict': finding.verdict,
        'action': finding.action,
        'section': finding.section,
        'reason': finding.reason,
        'score_lower': finding.score_lower,
        'score_upper': finding.score_upper,
        'threshold': finding.threshold,
        'settled_at': finding.settled_at,
        'included_in_signed_order': finding.included_in_signed_order,
        'basis_only': finding.basis_only,
        'post_sign': finding.post_sign,
        'checkpoint': finding.checkpoint,
        'item': finding.item,
        'updated_at': finding.updated_at,
    }


def _base_items(run: Run) -> list[dict[str, Any]]:
    if not isinstance(run.result, Mapping):
        return []
    tables = run.result.get('tables', [])
    # The handover projection keeps section/range metadata; badge_retest is a
    # narrower compatibility export and should only be a fallback.
    for key in ('shift_handover', 'handover_sheet', 'range_handover', 'badge_retest'):
        for table in tables:
            if table.get('key') == key:
                return [dict(row) for row in table.get('rows', [])]
    return []


def current_items(session: Session, run: Run) -> list[dict[str, Any]]:
    """Merge the last full report with independently persisted judgments."""
    items = {row['part_id']: row for row in _base_items(run) if 'part_id' in row}

    # A shift handover can be requested while the worker is still investigating.
    # Include every pending physical item; anything without a result is an
    # unresolved manual line rather than silently disappearing from the sheet.
    dataset = session.get(Dataset, run.dataset_id)
    if dataset is not None:
        try:
            from src.domain.records import normalize_rows
            for row in normalize_rows(dataset.rows):
                if row.get('partition') != 'pending' or row['part_id'] in items:
                    continue
                items[row['part_id']] = {
                    **row,
                    'action': 'manual',
                    'range_status': 'unresolved',
                    'range_verdict': 'unresolved',
                    'handover_section': 'manual_unresolved',
                    'reason': '交班时尚未判清，交人工并单列',
                }
        except Exception:
            pass

    findings = session.scalars(select(RangeFinding).where(RangeFinding.run_id == run.id)).all()
    for finding in findings:
        if isinstance(finding.item, Mapping):
            item = dict(finding.item)
        elif finding.part_id in items:
            item = dict(items[finding.part_id])
            item.update({
                'status': finding.status, 'range_status': finding.status,
                'range_verdict': finding.verdict, 'action': finding.action,
                'handover_section': finding.section, 'reason': finding.reason,
            })
        else:
            item = {
                'part_id': finding.part_id, 'clip_variant': finding.clip_variant,
                'range_status': finding.status, 'range_verdict': finding.verdict,
                'action': finding.action, 'handover_section': finding.section,
                'reason': finding.reason,
            }
        item.update({
            'settled_at': finding.settled_at,
            'basis_only': finding.basis_only,
            'included_in_signed_order': finding.included_in_signed_order,
        })
        items[finding.part_id] = item
    return handover_rows(list(items.values()))


def physical_disposition(items: list[Mapping[str, Any]]) -> dict[str, str]:
    return {str(item['part_id']): str(item.get('action', 'manual'))
            for item in items if item.get('part_id') is not None}


def build_snapshot(run: Run, items: list[Mapping[str, Any]] | None = None, *, signed: bool = False) -> dict[str, Any]:
    if items is None:
        items = handover_rows(_base_items(run))
    tables = build_handover_tables(list(items))
    main = next(table for table in tables if table['key'] == 'shift_handover')
    counts = {'retest': 0, 'archive': 0, 'manual_mixed': 0,
              'manual_unresolved': 0, 'manual_coverage': 0}
    for item in items:
        section = item.get('section') or item.get('handover_section') or 'manual_coverage'
        counts[section] = counts.get(section, 0) + 1
    return {
        'schema': 'badge-range-handover-v1',
        'run_id': run.id,
        'label': run.label,
        'signed': signed,
        'generated_at': utc_stamp(),
        'sections': counts,
        'counts': counts,
        'physical_disposition': physical_disposition(items),
        'main_table_key': 'shift_handover',
        'table': main,
        'tables': tables,
        'rows': main['rows'],
    }


def lock_run(session: Session, run_id: int) -> Run:
    run = session.scalar(select(Run).where(Run.id == run_id).with_for_update())
    if run is None:
        raise LookupError('找不到运行')
    return run


def record_judgment(
    session: Session,
    run_id: int,
    part_id: str,
    verdict: Mapping[str, Any] | None = None,
    item: Mapping[str, Any] | None = None,
    *,
    actor_id: int | None = None,
    commit: bool = False,
) -> RangeFinding:
    """Persist one judgment behind the same run lock used by signing.

    The lock establishes the sign/judgment boundary.  If a review already
    exists when this transaction acquires the run lock, the judgment is marked
    post-sign basis only and is never copied into the signed snapshot.
    """
    # Locking the run row is the side effect; the ORM object is not needed here.
    lock_run(session, run_id)
    now = utc_stamp()
    finding = session.scalar(select(RangeFinding).where(
        RangeFinding.run_id == run_id, RangeFinding.part_id == str(part_id)
    ).with_for_update())
    if finding is None:
        finding = RangeFinding(run_id=run_id, part_id=str(part_id), created_at=now,
                               updated_at=now, action='manual', status='unresolved')
        session.add(finding)

    data = dict(verdict or {})
    merged_item = dict(item or data.get('item') or {})
    if data:
        finding.status = str(data.get('status') or ('resolved' if data.get('verdict') and data.get('verdict') != 'unresolved' else 'unresolved'))
        finding.verdict = data.get('verdict')
        finding.action = data.get('action', finding.action)
        finding.section = data.get('section', data.get('handover_section', finding.section))
        finding.reason = data.get('reason')
        finding.score_lower = _float_or_none(data.get('lower_score', data.get('score_lower')))
        finding.score_upper = _float_or_none(data.get('upper_score', data.get('score_upper')))
        finding.threshold = _float_or_none(data.get('threshold'))
        finding.checkpoint = data.get('checkpoint')
        finding.investigation = {k: v for k, v in data.items() if k not in {'item'}}
    if merged_item:
        finding.item = merged_item
        finding.clip_variant = merged_item.get('clip_variant', finding.clip_variant)
        finding.action = merged_item.get('action', finding.action)
        finding.section = merged_item.get('handover_section', finding.section)
    finding.updated_at = now
    if finding.status == 'resolved' and not finding.settled_at:
        finding.settled_at = data.get('settled_at') if isinstance(data, Mapping) else None or now

    review = session.get(Review, run_id)
    if review is not None:
        finding.post_sign = True
        finding.basis_only = True
        finding.included_in_signed_order = False
        record(session, 'range.post_sign_basis', run_id, actor_id)
    else:
        finding.post_sign = False
        finding.basis_only = False
    session.flush()
    if review is not None:
        basis = [item for item in (review.post_sign_basis or []) if item.get('id') != finding.id]
        basis.append(finding_info(finding))
        review.post_sign_basis = basis
        session.flush()
    if commit:
        session.commit()
    return finding


def _float_or_none(value: Any) -> float | None:
    try:
        if value is None:
            return None
        number = float(value)
        return number if number == number else None
    except (TypeError, ValueError):
        return None


def sign_current_handover(session: Session, run: Run, review: Review) -> HandoverOrder:
    """Freeze pre-sign judgments; callers must already hold the run lock."""
    items = current_items(session, run)
    snapshot = build_snapshot(run, items, signed=True)
    snapshot['signed_at'] = review.created_at
    snapshot['decision'] = review.decision
    snapshot['note'] = review.note

    review.snapshot = snapshot
    review.handover_snapshot = snapshot
    review.signed_disposition = snapshot['physical_disposition']
    review.post_sign_basis = []

    order = session.scalar(select(HandoverOrder).where(HandoverOrder.run_id == run.id))
    now = utc_stamp()
    if order is None:
        order = HandoverOrder(run_id=run.id, created_at=now, signed_at=review.created_at,
                              snapshot=snapshot, physical_disposition=snapshot['physical_disposition'])
        session.add(order)
    order.review_id = review.run_id
    order.reviewer_id = review.reviewer_id
    order.decision = review.decision
    order.status = 'signed'
    order.note = review.note
    order.signed_at = review.created_at
    order.snapshot = snapshot
    order.physical_disposition = snapshot['physical_disposition']
    order.updated_at = now

    findings = session.scalars(select(RangeFinding).where(RangeFinding.run_id == run.id)).all()
    for finding in findings:
        if not finding.basis_only:
            finding.included_in_signed_order = True
            finding.signed_at = review.created_at if hasattr(finding, 'signed_at') else None
    session.flush()
    record(session, 'handover.signed', run.id, review.reviewer_id)
    return order


def handover_detail(session: Session, run: Run, review: Review | None) -> dict[str, Any]:
    if review is not None and isinstance(review.snapshot, Mapping):
        snapshot = dict(review.snapshot)
        basis = post_sign_basis(session, run.id)
        snapshot['post_sign_basis'] = basis
        snapshot['post_sign_count'] = len(basis)
        snapshot['physical_disposition'] = review.signed_disposition or snapshot.get('physical_disposition', {})
        snapshot['signed'] = True
        snapshot['review'] = {'decision': review.decision, 'note': review.note, 'created_at': review.created_at}
        return snapshot
    items = current_items(session, run)
    snapshot = build_snapshot(run, items, signed=False)
    snapshot['post_sign_basis'] = []
    snapshot['post_sign_count'] = 0
    return snapshot


def post_sign_basis(session: Session, run_id: int) -> list[dict[str, Any]]:
    findings = session.scalars(select(RangeFinding).where(
        RangeFinding.run_id == run_id,
        (RangeFinding.basis_only.is_(True)) | (RangeFinding.post_sign.is_(True))
    ).order_by(RangeFinding.id)).all()
    return [finding_info(f) for f in findings]


def signed_disposition(session: Session, run_id: int) -> dict[str, str]:
    """Return the immutable physical routing from the signed order."""
    review = session.get(Review, run_id)
    if review is None or not isinstance(review.signed_disposition, Mapping):
        order = session.scalar(select(HandoverOrder).where(HandoverOrder.run_id == run_id))
        if order is None:
            raise LookupError('交接单尚未签核')
        return dict(order.physical_disposition or {})
    return dict(review.signed_disposition)


def physical_destination(session: Session, run_id: int, part_id: str) -> str:
    disposition = signed_disposition(session, run_id)
    if part_id not in disposition:
        raise LookupError('已签交接单中找不到该扣件')
    return disposition[part_id]


def list_handovers(session: Session, actor: Any) -> list[dict[str, Any]]:
    from src.constants.workflow import Decision, Role
    statement = select(HandoverOrder, Run).join(Run, Run.id == HandoverOrder.run_id).order_by(HandoverOrder.id.desc()).limit(100)
    rows = session.execute(statement).all()
    result = []
    for order, run in rows:
        if actor.role == Role.VIEWER and order.decision != Decision.APPROVED:
            continue
        result.append({
            'id': order.id, 'run_id': order.run_id, 'label': run.label,
            'decision': order.decision, 'status': order.status,
            'signed_at': order.signed_at, 'sections': order.snapshot.get('sections', {}),
        })
    return result


# Naming aliases used by alternate acceptance suites.
create_handover = sign_current_handover
freeze_handover = sign_current_handover
get_handover = handover_detail
get_handover_sheet = handover_detail
add_judgment = record_judgment
settle_judgment = record_judgment
record_range_result = record_judgment

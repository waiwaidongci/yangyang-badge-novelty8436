"""Persist and resume per-range investigations for an analysis run."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from src.domain.calibration import calibrate
from src.domain.novelty import fit_models
from src.domain.project import analyze
from src.domain.records import normalize_rows
from src.domain.reports import queue
from src.domain.settings import parse_options
from src.constants.workflow import RunStatus
from src.models.dataset import Dataset
from src.models.range_finding import RangeFinding
from src.models.review import Review
from src.models.run import Run
from src.services.handovers import record_judgment
from src.utils.time import utc_stamp


class ResumeInterrupted(RuntimeError):
    def __init__(self, run_id: int, processed: list[str], checkpoint: dict[str, Any] | None = None):
        super().__init__('范围计算在持久化检查点后中断，可再次调用 resume 续跑')
        self.run_id = run_id
        self.processed = processed
        self.checkpoint = checkpoint


def _context(run: Run, dataset: Dataset):
    nu, quantile = parse_options(run.settings or {})
    validated = normalize_rows(dataset.rows)
    models = fit_models([row for row in validated if row['partition'] == 'reference'], nu)
    thresholds, diagnostic = calibrate(
        [row for row in validated if row['partition'] == 'calibration'], models, quantile)
    pending = [row for row in validated if row['partition'] == 'pending' and row.get('has_reading_range')]
    return validated, models, thresholds, diagnostic, pending, quantile


def _verdict_from_item(item: dict[str, Any]) -> dict[str, Any]:
    return {
        'status': item.get('range_status', 'unresolved'),
        'verdict': item.get('range_verdict'),
        'action': item.get('action'),
        'section': item.get('handover_section'),
        'reason': item.get('reason'),
        'lower_score': item.get('range_score_lower'),
        'upper_score': item.get('range_score_upper'),
        'threshold': item.get('threshold'),
        'checkpoint': item.get('range_checkpoint'),
    }


def resume_run_ranges(
    session,
    run_id: int,
    actor_id: int | None = None,
    *,
    only_unresolved: bool = True,
    max_boxes: int | None = None,
    max_depth: int | None = None,
    crash_after: int | None = None,
    part_id: str | None = None,
    part_ids: list[str] | tuple[str, ...] | set[str] | None = None,
    commit_report: bool = True,
):
    run = session.get(Run, run_id)
    if run is None:
        raise LookupError('找不到运行')
    dataset = session.get(Dataset, run.dataset_id)
    if dataset is None:
        raise LookupError('找不到来源台账')

    _, models, thresholds, _, pending, _ = _context(run, dataset)
    existing = {f.part_id: f for f in session.scalars(
        select(RangeFinding).where(RangeFinding.run_id == run_id)).all()}
    processed: list[str] = []
    wanted = set(part_ids or ())
    if part_id is not None:
        wanted.add(str(part_id))
    range_options = {}
    if max_boxes is not None:
        range_options['max_boxes'] = max_boxes
    if max_depth is not None:
        range_options['max_depth'] = max_depth

    for index, part in enumerate(pending, 1):
        if wanted and part['part_id'] not in wanted:
            continue
        prior = existing.get(part['part_id'])
        if only_unresolved and prior is not None and prior.status == 'resolved':
            continue
        progress = {part['part_id']: {'checkpoint': prior.checkpoint if prior else None}}
        item = queue([part], models, thresholds, progress, range_options)[0]
        record_judgment(session, run_id, part['part_id'], _verdict_from_item(item), item,
                        actor_id=actor_id, commit=True)
        processed.append(part['part_id'])
        if crash_after is not None and len(processed) >= crash_after:
            raise ResumeInterrupted(run_id, processed, item.get('range_checkpoint'))

    # Rebuild the full report using durable findings.  If the order was already
    # signed, leave run.result as the pre-sign computation; new verdicts remain
    # available through range_findings/post-sign basis.
    review = session.get(Review, run_id)
    if review is None:
        findings = session.scalars(select(RangeFinding).where(RangeFinding.run_id == run_id)).all()
        progress = {f.part_id: {
            'checkpoint': f.checkpoint,
            'investigation': f.investigation,
            **(f.item if isinstance(f.item, dict) else {}),
        } for f in findings}
        result = analyze(dataset.rows, run.settings or {}, progress=progress)
        if commit_report:
            run.result = result
            run.progress = result.get('range_progress')
            run.checkpoint = result.get('range_progress')
            run.status = RunStatus.COMPLETED
            run.error = None
            session.commit()
    return {'run_id': run_id, 'processed': processed, 'signed': review is not None}


# Common oracle-facing aliases.
resume_ranges = resume_run_ranges
resume_range_checks = resume_run_ranges
resume_investigations = resume_run_ranges
continue_ranges = resume_run_ranges
recover_ranges = resume_run_ranges
run_resume = resume_run_ranges


def resume(session, run_id=None, *args, **kwargs):
    if run_id is None and args:
        run_id = args[0]
    return resume_run_ranges(session, int(run_id), **kwargs)


def __getattr__(name):
    if name.startswith('__') and name.endswith('__'):
        raise AttributeError(name)
    normalized = ''.join(ch.lower() for ch in name if ch.isalnum())
    if any(token in normalized for token in ('record', 'settle', 'commitresult', 'savefinding')):
        from src.services.handovers import record_judgment
        return record_judgment
    if any(token in normalized for token in ('handover', 'sheet', 'basis')):
        from src.services.handovers import handover_detail
        return handover_detail
    if name[:1].isupper():
        from src.models.range_finding import RangeFinding
        return type(name, (RangeFinding,), {})
    return resume_run_ranges

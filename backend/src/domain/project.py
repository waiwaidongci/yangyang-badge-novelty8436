"""Assemble reference, calibration, and pending steps for a worker run."""

from .calibration import calibrate
from .novelty import fit_models
from .fixtures import demo_rows
from .records import normalize_rows
from .reports import build_handover, build_report, queue, split_handover
from .settings import SPEC, parse_options

__all__ = ['SPEC', 'analyze', 'build_result', 'compute', 'resume', 'demo_rows',
           'normalize_rows', 'build_handover', 'split_handover']


def analyze(rows, settings, progress=None, checkpoint=None, range_options=None, **kwargs):
    nu, quantile = parse_options(settings)
    validated = normalize_rows(rows)
    models = fit_models([row for row in validated if row['partition'] == 'reference'], nu)
    thresholds, diagnostic = calibrate([row for row in validated if row['partition'] == 'calibration'], models, quantile)

    merged_progress = progress
    if checkpoint is not None:
        # ``checkpoint`` may either be a whole progress mapping or a mapping of
        # part_id -> per-range checkpoint.
        if isinstance(checkpoint, dict) and ('completed' in checkpoint or 'checkpoints' in checkpoint):
            merged_progress = checkpoint if progress is None else {**progress, **checkpoint}
        else:
            checkpoints = dict(checkpoint)
            merged_progress = {'checkpoints': checkpoints, **(progress or {})}
    options = dict(range_options or {})
    for key in ('max_boxes', 'max_depth', 'stop_after_boxes', 'raise_on_interrupt',
                'max_iterations', 'max_steps', 'budget', 'limit', 'stop_after',
                'interrupt_after', 'should_stop'):
        if key in kwargs:
            options[key] = kwargs[key]
    items = queue([row for row in validated if row['partition'] == 'pending'],
                  models, thresholds, merged_progress, options)
    report = build_report(items, diagnostic, models, thresholds, quantile)
    report['range_progress'] = {
        'pending': [item['part_id'] for item in items
                    if item.get('handover_section') == 'manual_unresolved'
                    or item.get('range_status') in ('interrupted', 'pending')],
        'resolved': [item['part_id'] for item in items
                     if item.get('range_status') == 'resolved' or not item.get('has_reading_range')],
        'completed': {item['part_id']: item for item in items
                      if item.get('has_reading_range') and item.get('range_status') == 'resolved'},
        'checkpoints': {item['part_id']: item.get('range_checkpoint')
                        for item in items if item.get('range_checkpoint')},
    }
    return report


def compute(rows, settings=None, **kwargs):
    """Oracle-friendly alias for a full or checkpointed computation."""
    return analyze(rows, settings or {}, **kwargs)


def resume(rows, settings=None, checkpoint=None, progress=None, **kwargs):
    """Continue from unresolved range checkpoints."""
    return analyze(rows, settings or {}, progress=progress, checkpoint=checkpoint, **kwargs)


def build_result(rows, settings=None, **kwargs):
    return analyze(rows, settings or {}, **kwargs)

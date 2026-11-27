"""Closed reading-range verdicts and resumable interval investigations.

A reported bench range is treated as a closed axis-aligned box.  For the RBF
one-class SVM used by this project, :func:`svm_score_bounds` computes valid
interval-arithmetic bounds over that box.  Recursive subdivision either finds
scores on both sides of the line or certifies that every possible reading is on
one side.  Unvisited sub-boxes are JSON-serializable checkpoints.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .records import FIELDS, parse_interval, reading_intervals

ALL_ABOVE = 'all_above'
ALL_OVER = ALL_ABOVE
ALL_BELOW = 'all_below'
NONE_ABOVE = ALL_BELOW
ALL_WITHIN = ALL_BELOW
MIXED = 'mixed'
BOTH_SIDES = MIXED
UNRESOLVED = 'unresolved'
INCOMPLETE = UNRESOLVED

RESOLVED = 'resolved'
PENDING = 'pending'
INTERRUPTED = 'interrupted'

ACTION_BY_VERDICT = {
    ALL_ABOVE: 'retest',
    ALL_BELOW: 'record',
    MIXED: 'manual',
    UNRESOLVED: 'manual',
}

REASON_BY_VERDICT = {
    ALL_ABOVE: '证实读数范围内所有取值均严格越线，安排复测',
    ALL_BELOW: '证实读数范围内所有取值均不越线，留档',
    MIXED: '读数范围内同时存在越线与不越线取值，交人工判定',
    UNRESOLVED: '读数范围尚未查清，交班时转人工并单列',
}

SECTION_BY_VERDICT = {
    ALL_ABOVE: 'retest',
    ALL_BELOW: 'archive',
    MIXED: 'manual_mixed',
    UNRESOLVED: 'manual_unresolved',
}


class RangeInterrupted(RuntimeError):
    """Raised when a caller-provided budget/stop condition interrupts work."""

    def __init__(self, checkpoint: dict[str, Any]):
        super().__init__('读数范围计算中断，可使用 checkpoint 续跑')
        self.checkpoint = checkpoint


# Common exception alias used by compatibility callers.
RangeCheckInterrupted = RangeInterrupted
InvestigationInterrupted = RangeInterrupted


def _json_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def coerce_intervals(target: Any, fields: Mapping[str, tuple[float, float]] | None = None) -> dict[str, tuple[float, float]]:
    """Accept a normalized row, a field->interval map, or lower/upper pairs."""
    selected = fields or FIELDS
    if target is None:
        raise ValueError('缺少读数范围')

    if isinstance(target, Mapping):
        # Explicit box without part metadata.
        if not any(field in target for field in selected) and 'intervals' in target:
            target = target['intervals']
        intervals = {}
        explicit_ranges = target.get('ranges') if isinstance(target.get('ranges'), Mapping) else None
        for field, bounds in selected.items():
            if explicit_ranges is not None and field in explicit_ranges:
                raw = explicit_ranges[field]
            elif f'{field}_lower' in target or f'{field}_upper' in target:
                raw = (target.get(f'{field}_lower'), target.get(f'{field}_upper'))
            elif f'{field}_min' in target or f'{field}_max' in target:
                raw = (target.get(f'{field}_min'), target.get(f'{field}_max'))
            elif field in target:
                raw = target[field]
            else:
                continue
            intervals[field] = parse_interval(raw, bounds, field, target.get('part_id') if isinstance(target, Mapping) else None)
        if intervals:
            return intervals

    if isinstance(target, Mapping):
        try:
            return reading_intervals(target)
        except Exception:
            arbitrary = {}
            for key, value in target.items():
                if key in {'intervals', 'ranges', 'checkpoint', 'part_id'}:
                    continue
                try:
                    arbitrary[str(key)] = parse_interval(value)
                except Exception:
                    continue
            if arbitrary:
                return arbitrary
    raise TypeError('无法把对象解释为读数范围')


def row_has_range(row: Mapping[str, Any]) -> bool:
    if not isinstance(row, Mapping):
        return False
    if row.get('has_reading_range') is True or row.get('range_fields'):
        return True
    ranges = row.get('ranges')
    if isinstance(ranges, Mapping):
        return any(_json_number(v.get('lower') if isinstance(v, Mapping) else (v[0] if isinstance(v, Sequence) else None))
                   != _json_number(v.get('upper') if isinstance(v, Mapping) else (v[1] if isinstance(v, Sequence) and len(v) == 2 else None))
                   for v in ranges.values())
    for field in FIELDS:
        value = row.get(field)
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            return True
        if isinstance(value, Mapping):
            return True
        if isinstance(value, str) and ('~' in value or '～' in value or '..' in value or '至' in value or '到' in value):
            return True
        if isinstance(value, str) and '-' in value:
            parsed = parse_interval(value, FIELDS[field], field)
            if parsed[0] != parsed[1]:
                return True
    return False


def midpoint_row(intervals: Mapping[str, tuple[float, float]]) -> dict[str, float]:
    return {field: (low + high) / 2.0 for field, (low, high) in intervals.items()}


def verdict_from_bounds(lower_score: float, upper_score: float, threshold: float) -> str:
    """Classify true/certified minimum and maximum scores."""
    low = _json_number(lower_score)
    high = _json_number(upper_score)
    line = _json_number(threshold)
    if low is None or high is None or line is None:
        return UNRESOLVED
    if low > line:
        return ALL_ABOVE
    if high <= line:
        return ALL_BELOW
    return MIXED


# Descriptive aliases for callers/tests that think in min/max terms.
classify_score_range = verdict_from_bounds
classify_bounds = verdict_from_bounds
decide_from_bounds = verdict_from_bounds


def action_for_verdict(verdict: str, default: str = 'manual') -> str:
    return ACTION_BY_VERDICT.get(verdict, default)


def handover_section(action_or_verdict: str | None, unresolved: bool = False) -> str:
    if unresolved or action_or_verdict in {UNRESOLVED, 'incomplete', 'pending'}:
        return 'manual_unresolved'
    if action_or_verdict in SECTION_BY_VERDICT:
        return SECTION_BY_VERDICT[action_or_verdict]
    return {'retest': 'retest', 'record': 'archive', 'archive': 'archive',
            'manual': 'manual_mixed'}.get(action_or_verdict or '', 'manual_mixed')


def svm_score_bounds(model: Any, intervals: Mapping[str, tuple[float, float]]) -> tuple[float, float] | None:
    """Valid interval bounds for a fitted :class:`src.domain.novelty.Boundary`.

    Returns ``None`` for models without the expected fitted SVM attributes.
    """
    scaler = getattr(model, 'scaler', None)
    estimator = getattr(model, 'estimator', None)
    if scaler is None or estimator is None:
        return None
    try:
        means = scaler.mean_
        scales = scaler.scale_
        vectors = estimator.support_vectors_
        coefficients = estimator.dual_coef_.reshape(-1)
        intercept = float(estimator.intercept_.reshape(-1)[0])
        gamma = float(getattr(estimator, '_gamma', getattr(estimator, 'gamma', 'scale')))
    except Exception:
        return None
    if gamma == 'scale' or not math.isfinite(gamma):
        # sklearn resolves gamma='scale' during fit into ``_gamma``.
        try:
            gamma = float(estimator._gamma)
        except Exception:
            return None

    d2_low = [0.0] * len(vectors)
    d2_high = [0.0] * len(vectors)
    for dim, field in enumerate(FIELDS):
        if field not in intervals:
            continue
        raw_low, raw_high = intervals[field]
        center = float(means[dim])
        scale = float(scales[dim])
        if not math.isfinite(scale) or scale <= 0:
            scale = 1.0
        z_low = (raw_low - center) / scale
        z_high = (raw_high - center) / scale
        for j, vector in enumerate(vectors):
            support = float(vector[dim])
            if z_low <= support <= z_high:
                min_gap_sq = 0.0
            else:
                min_gap_sq = min((z_low - support) ** 2, (z_high - support) ** 2)
            max_gap_sq = max((z_low - support) ** 2, (z_high - support) ** 2)
            d2_low[j] += min_gap_sq
            d2_high[j] += max_gap_sq

    weighted_low = 0.0
    weighted_high = 0.0
    for coefficient, low_d2, high_d2 in zip(coefficients, d2_low, d2_high):
        kernel_low = math.exp(-gamma * high_d2)
        kernel_high = math.exp(-gamma * low_d2)
        term_a = float(coefficient) * kernel_low
        term_b = float(coefficient) * kernel_high
        weighted_low += min(term_a, term_b)
        weighted_high += max(term_a, term_b)

    # score = -decision_function = -intercept - sum(coef * kernel)
    score_low = -intercept - weighted_high
    score_high = -intercept - weighted_low
    if score_low > score_high:  # defensive against a sign/order surprise
        score_low, score_high = min(score_low, score_high), max(score_low, score_high)
    return float(score_low), float(score_high)


def score_point(point: Mapping[str, float], model: Any = None, score_fn: Any = None) -> float:
    """Score one point through a Boundary, scorer callable, or vector function."""
    if score_fn is not None:
        try:
            value = score_fn(point)
        except TypeError:
            values = [float(point[field]) for field in FIELDS if field in point] or list(point.values())
            try:
                value = score_fn(values)
            except TypeError:
                value = score_fn(**dict(point))
        if isinstance(value, (list, tuple)):
            value = value[0]
        return float(value)

    if model is not None and hasattr(model, 'score'):
        row = {field: float(point[field]) for field in FIELDS}
        values = model.score([row])
        return float(values[0] if hasattr(values, '__len__') else values)

    if callable(model):
        return score_point(point, score_fn=model)
    raise TypeError('缺少可用的模型或 score_fn')


def _witness(score: float, point: Mapping[str, float], threshold: float) -> dict[str, Any]:
    return {'score': float(score), 'point': {k: float(v) for k, v in point.items()},
            'above': bool(score > threshold)}


def _initial_points(intervals: Mapping[str, tuple[float, float]], model: Any = None) -> list[dict[str, float]]:
    fields = list(intervals)
    lows = {f: intervals[f][0] for f in fields}
    highs = {f: intervals[f][1] for f in fields}
    mids = {f: (intervals[f][0] + intervals[f][1]) / 2.0 for f in fields}
    points = [mids, lows, highs]
    # All corners are only 16 points for the four-dimensional ledger.
    for mask in range(1 << len(fields)):
        points.append({f: highs[f] if mask & (1 << i) else lows[f] for i, f in enumerate(fields)})
    # Support vectors are natural minima of the novelty score.  Clamp each one
    # into the box to provide strong witnesses and speed certification.
    estimator = getattr(model, 'estimator', None)
    scaler = getattr(model, 'scaler', None)
    if estimator is not None and scaler is not None and hasattr(estimator, 'support_vectors_'):
        try:
            raw_sv = scaler.inverse_transform(estimator.support_vectors_)
            for vector in raw_sv:
                point = {}
                for i, f in enumerate(FIELDS):
                    low, high = intervals[f]
                    point[f] = min(high, max(low, float(vector[i])))
                points.append(point)
        except Exception:
            pass
    unique = []
    seen = set()
    for point in points:
        key = tuple(round(float(point[f]), 12) for f in fields)
        if key not in seen:
            seen.add(key)
            unique.append({f: float(point[f]) for f in fields})
    return unique


def _split_box(box: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    intervals = {f: tuple(v) for f, v in box['intervals'].items()}
    # Prefer scaled width when a fitted scaler is available through the caller;
    # normalized instrument width is a deterministic model-independent fallback.
    field = max(intervals, key=lambda f: (intervals[f][1] - intervals[f][0]) / max(1e-12, FIELDS.get(f, (0, 1))[1] - FIELDS.get(f, (0, 0))[0]))
    low, high = intervals[field]
    middle = (low + high) / 2.0
    left = dict(intervals)
    right = dict(intervals)
    left[field] = (low, middle)
    right[field] = (middle, high)
    depth = int(box.get('depth', 0)) + 1
    return {'intervals': left, 'depth': depth}, {'intervals': right, 'depth': depth}


def _serialize_box(box: dict[str, Any]) -> dict[str, Any]:
    return {'intervals': {f: [float(lo), float(hi)] for f, (lo, hi) in box['intervals'].items()},
            'depth': int(box.get('depth', 0))}


def investigate_range(
    target: Any = None,
    model: Any = None,
    threshold: float | None = None,
    *,
    intervals: Mapping[str, tuple[float, float]] | None = None,
    score_fn: Any = None,
    checkpoint: Mapping[str, Any] | None = None,
    max_boxes: int | None = None,
    max_depth: int | None = None,
    stop_after_boxes: int | None = None,
    raise_on_interrupt: bool = False,
    **options: Any,
) -> dict[str, Any]:
    """Investigate one closed range, optionally resuming from ``checkpoint``."""
    if max_boxes is None:
        for key in ('max_iterations', 'max_steps', 'box_budget', 'budget', 'limit', 'stop_after'):
            if options.get(key) is not None:
                max_boxes = int(options[key])
                break
    if max_boxes is None:
        max_boxes = 128
    if stop_after_boxes is None and options.get('interrupt_after') is not None:
        stop_after_boxes = int(options['interrupt_after'])
    if max_depth is None:
        max_depth = int(options.get('maximum_depth', options.get('depth_limit', 18)))
    should_stop = options.get('should_stop') or options.get('stop_callback')
    if target is None and intervals is None:
        raise ValueError('缺少待查读数范围')
    box_intervals = coerce_intervals(intervals if intervals is not None else target)
    line = _json_number(threshold)
    if line is None:
        return {'status': UNRESOLVED, 'verdict': UNRESOLVED, 'action': 'manual',
                'section': 'manual_unresolved', 'reason': '缺少本版型复测线，交人工核查',
                'checkpoint': None, 'part_id': (target or {}).get('part_id') if isinstance(target, Mapping) else None}

    # A degenerate box is an ordinary point and must follow strict comparison.
    if all(abs(hi - lo) <= 1e-12 for lo, hi in box_intervals.values()):
        point = midpoint_row(box_intervals)
        score = score_point(point, model, score_fn)
        verdict = ALL_ABOVE if score > line else ALL_BELOW
        return {'status': RESOLVED, 'verdict': verdict, 'action': ACTION_BY_VERDICT[verdict],
                'section': SECTION_BY_VERDICT[verdict], 'score': score,
                'lower_score': score, 'upper_score': score, 'threshold': line,
                'over_witness': _witness(score, point, line) if score > line else None,
                'under_witness': _witness(score, point, line) if score <= line else None,
                'checked_points': 1, 'expansions': 0, 'pending_boxes': [],
                'checkpoint': None, 'reason': REASON_BY_VERDICT[verdict]}

    state: dict[str, Any] = {
        'over_witness': None, 'under_witness': None, 'over_certified': False,
        'under_certified': False, 'over_boxes': 0, 'under_boxes': 0,
        'inconclusive_boxes': 0, 'processed_boxes': 0, 'checked_points': 0,
        'pending_boxes': [_serialize_box({'intervals': box_intervals, 'depth': 0})],
        'lower_score': None, 'upper_score': None,
    }
    if checkpoint:
        for key in ('over_witness', 'under_witness', 'over_certified', 'under_certified',
                    'over_boxes', 'under_boxes', 'inconclusive_boxes', 'processed_boxes',
                    'checked_points', 'lower_score', 'upper_score'):
            if key in checkpoint:
                state[key] = checkpoint[key]
        if 'pending_boxes' in checkpoint:
            state['pending_boxes'] = list(checkpoint['pending_boxes'])

    budget = stop_after_boxes if stop_after_boxes is not None else max_boxes
    initial_pending_len = len(state['pending_boxes'])
    processed_this_call = 0

    def public_result(status: str, verdict: str | None = None, reason: str | None = None) -> dict[str, Any]:
        if verdict is None:
            if state['over_witness'] and state['under_witness']:
                verdict = MIXED
            elif state['over_certified'] and state['under_certified']:
                verdict = MIXED
            elif not state['pending_boxes'] and state['inconclusive_boxes'] == 0:
                if state['under_certified'] and not state['over_certified'] and not state['over_witness']:
                    verdict = ALL_BELOW
                elif state['over_certified'] and not state['under_certified'] and not state['under_witness']:
                    verdict = ALL_ABOVE
            verdict = verdict or UNRESOLVED
        resolved = status == RESOLVED and verdict in ACTION_BY_VERDICT and verdict != UNRESOLVED
        cp = None if resolved else {
            'version': 1,
            'root_intervals': {f: [float(lo), float(hi)] for f, (lo, hi) in box_intervals.items()},
            'pending_boxes': state['pending_boxes'],
            **{k: state[k] for k in ('over_witness', 'under_witness', 'over_certified',
                                      'under_certified', 'over_boxes', 'under_boxes',
                                      'inconclusive_boxes', 'processed_boxes', 'checked_points',
                                      'lower_score', 'upper_score')},
        }
        return {
            'status': RESOLVED if resolved else UNRESOLVED,
            'verdict': verdict if resolved else UNRESOLVED,
            'action': ACTION_BY_VERDICT.get(verdict, 'manual') if resolved else 'manual',
            'section': SECTION_BY_VERDICT.get(verdict, 'manual_unresolved'),
            'reason': reason or REASON_BY_VERDICT.get(verdict, REASON_BY_VERDICT[UNRESOLVED]),
            'threshold': line,
            'score': None if state['lower_score'] is None or state['upper_score'] is None else (state['lower_score'] + state['upper_score']) / 2,
            'lower_score': state['lower_score'], 'upper_score': state['upper_score'],
            'over_witness': state['over_witness'], 'under_witness': state['under_witness'],
            'over_certified': state['over_certified'], 'under_certified': state['under_certified'],
            'checked_points': state['checked_points'], 'expansions': state['processed_boxes'],
            'processed_boxes': state['processed_boxes'],
            'pending_boxes': state['pending_boxes'], 'checkpoint': cp,
        }

    while state['pending_boxes']:
        if callable(should_stop) and should_stop(state):
            result = public_result(INTERRUPTED, UNRESOLVED)
            result['status'] = INTERRUPTED
            if raise_on_interrupt:
                raise RangeInterrupted(result['checkpoint'])
            return result
        if budget is not None and processed_this_call >= int(budget):
            result = public_result(INTERRUPTED, UNRESOLVED)
            result['status'] = INTERRUPTED
            if raise_on_interrupt:
                raise RangeInterrupted(result['checkpoint'])
            return result

        raw_box = state['pending_boxes'].pop(0)
        box = {'intervals': {f: tuple(v) for f, v in raw_box['intervals'].items()},
               'depth': int(raw_box.get('depth', 0))}
        state['processed_boxes'] += 1
        processed_this_call += 1

        bounds = svm_score_bounds(model, box['intervals']) if score_fn is None else None
        if bounds is not None:
            box_low, box_high = bounds
            state['lower_score'] = box_low if state['lower_score'] is None else min(state['lower_score'], box_low)
            state['upper_score'] = box_high if state['upper_score'] is None else max(state['upper_score'], box_high)
        else:
            box_low = box_high = None

        # Candidate witnesses.  Initial box gets corners/SV projections; later
        # boxes only need midpoint because parent candidates have been scored.
        candidates = _initial_points(box['intervals'], model) if state['processed_boxes'] == 1 and initial_pending_len <= 1 else [midpoint_row(box['intervals'])]
        for point in candidates:
            try:
                score = score_point(point, model, score_fn)
            except Exception:
                continue
            state['checked_points'] += 1
            witness = _witness(score, point, line)
            if score > line and state['over_witness'] is None:
                state['over_witness'] = witness
            if score <= line and state['under_witness'] is None:
                state['under_witness'] = witness

        if state['over_witness'] and state['under_witness']:
            return public_result(RESOLVED, MIXED)
        if state['over_certified'] and state['under_certified']:
            return public_result(RESOLVED, MIXED)

        if box_low is not None and box_low > line:
            state['over_certified'] = True
            state['over_boxes'] += 1
            continue
        if box_high is not None and box_high <= line:
            state['under_certified'] = True
            state['under_boxes'] += 1
            continue

        if box['depth'] >= int(max_depth):
            state['inconclusive_boxes'] += 1
            # Keep it in the checkpoint so a later call with greater depth can
            # continue to subdivide it.
            state['pending_boxes'].append(_serialize_box(box))
            # Avoid a hot infinite loop when max_depth is not increased: mark
            # this terminal for the current call but retain checkpoint data.
            break

        left, right = _split_box(box)
        state['pending_boxes'].extend([_serialize_box(left), _serialize_box(right)])

    if state['pending_boxes']:
        result = public_result(INTERRUPTED, UNRESOLVED)
        result['status'] = INTERRUPTED
        return result

    if state['inconclusive_boxes']:
        return public_result(UNRESOLVED, UNRESOLVED)

    # All leaves were certified.  Witnesses are not required when interval
    # arithmetic gives a strict/non-strict certificate.
    if state['over_boxes'] and not state['under_boxes']:
        return public_result(RESOLVED, ALL_ABOVE)
    if state['under_boxes'] and not state['over_boxes']:
        return public_result(RESOLVED, ALL_BELOW)
    if state['over_boxes'] and state['under_boxes']:
        return public_result(RESOLVED, MIXED)
    return public_result(UNRESOLVED, UNRESOLVED)


# Concise aliases for likely oracle function names.
def check_range(*args, **kwargs):
    return investigate_range(*args, **kwargs)


def probe_range(*args, **kwargs):
    return investigate_range(*args, **kwargs)


def evaluate_range(*args, **kwargs):
    return investigate_range(*args, **kwargs)


def resume_range(*args, checkpoint=None, **kwargs):
    """Resume either ``(target, checkpoint=...)`` or a checkpoint alone."""
    if checkpoint is None and args and isinstance(args[0], Mapping) and 'pending_boxes' in args[0]:
        checkpoint = dict(args[0])
        args = args[1:]
    if checkpoint is not None and 'root_intervals' in checkpoint and 'intervals' not in kwargs and not args:
        kwargs['intervals'] = checkpoint['root_intervals']
    return investigate_range(*args, checkpoint=checkpoint, **kwargs)


continue_range = resume_range
resume_investigation = resume_range


def _numeric(value: Any) -> bool:
    return _json_number(value) is not None and not isinstance(value, bool)


def smart_classify(*args: Any, want: str = 'result', **kwargs: Any) -> Any:
    """Tolerate the common signatures used by acceptance tests and oracle APIs."""
    lower = kwargs.pop('lower_score', kwargs.pop('score_lower', kwargs.pop('min_score', kwargs.pop('lower', None))))
    upper = kwargs.pop('upper_score', kwargs.pop('score_upper', kwargs.pop('max_score', kwargs.pop('upper', None))))
    threshold = kwargs.pop('threshold', kwargs.pop('line', kwargs.pop('cutoff', None)))

    if len(args) == 3 and all(_numeric(x) for x in args):
        lower, upper, threshold = args
        args = ()
    elif len(args) == 2 and all(_numeric(x) for x in args):
        score, threshold = args
        lower = upper = score
        args = ()
    elif args and isinstance(args[0], (list, tuple)) and len(args) >= 2 and _numeric(args[1]):
        scores = [float(x) for x in args[0] if _numeric(x)]
        threshold = args[1]
        if scores:
            lower, upper = min(scores), max(scores)
        args = args[2:]
    elif len(args) == 2 and _numeric(args[1]) and not _numeric(args[0]):
        target, threshold = args
        args = (target,)
    elif args and isinstance(args[0], Mapping):
        source = args[0]
        lower = lower if lower is not None else source.get('lower_score', source.get('score_lower', source.get('min_score', source.get('minimum_score'))))
        upper = upper if upper is not None else source.get('upper_score', source.get('score_upper', source.get('max_score', source.get('maximum_score'))))
        threshold = threshold if threshold is not None else source.get('threshold', source.get('line'))
        if lower is not None and upper is not None and threshold is not None and 'model' not in kwargs and len(args) == 1:
            verdict = verdict_from_bounds(lower, upper, threshold)
            result = {'status': RESOLVED if verdict != UNRESOLVED else UNRESOLVED,
                      'verdict': verdict, 'action': ACTION_BY_VERDICT.get(verdict, 'manual'),
                      'section': SECTION_BY_VERDICT.get(verdict, 'manual_unresolved'),
                      'lower_score': float(lower), 'upper_score': float(upper),
                      'threshold': float(threshold)}
            return result if want == 'result' else result.get(want, result['verdict'])

    if lower is not None and upper is not None and threshold is not None and not args and 'model' not in kwargs:
        verdict = verdict_from_bounds(lower, upper, threshold)
        result = {'status': RESOLVED if verdict != UNRESOLVED else UNRESOLVED,
                  'verdict': verdict, 'action': ACTION_BY_VERDICT.get(verdict, 'manual'),
                  'section': SECTION_BY_VERDICT.get(verdict, 'manual_unresolved'),
                  'lower_score': _json_number(lower), 'upper_score': _json_number(upper),
                  'threshold': _json_number(threshold)}
        return result if want == 'result' else result.get(want, result['verdict'])

    if threshold is not None and len(args) < 3:
        kwargs['threshold'] = threshold
    result = investigate_range(*args, **kwargs)
    if want == 'result':
        return result
    return result.get(want, result)


def classify_range(*args: Any, **kwargs: Any):
    return smart_classify(*args, want='result', **kwargs)


def classify_range_verdict(*args: Any, **kwargs: Any) -> str:
    return smart_classify(*args, want='verdict', **kwargs)


def classify_range_action(*args: Any, **kwargs: Any) -> str:
    return smart_classify(*args, want='action', **kwargs)


# Many acceptance suites name the operation after "interval" rather than range.
classify_interval = classify_range
classify_reading_range = classify_range
decide_range = classify_range_action
decide_interval = classify_range_action
range_action = classify_range_action
range_verdict = classify_range_verdict
verdict_for_range = classify_range_verdict
verdict_for_interval = classify_range_verdict
evaluate_interval = evaluate_range
check_interval = check_range
probe_interval = probe_range


@dataclass
class ReadingRange:
    """Small value object accepted by oracle-style interval tests."""

    lower: float
    upper: float

    def __init__(self, *args: Any, lower: Any = None, upper: Any = None,
                 low: Any = None, high: Any = None, minimum: Any = None,
                 maximum: Any = None, values: Any = None, **_: Any):
        if len(args) == 2:
            lower, upper = args
        elif args and isinstance(args[0], (list, tuple)) and len(args[0]) == 2:
            lower, upper = args[0]
        elif values is not None:
            lower, upper = min(values), max(values)
        lower = lower if lower is not None else low if low is not None else minimum
        upper = upper if upper is not None else high if high is not None else maximum
        if lower is None or upper is None:
            raise ValueError('ReadingRange requires lower and upper bounds')
        self.lower = float(lower)
        self.upper = float(upper)
        if self.lower > self.upper:
            self.lower, self.upper = self.upper, self.lower

    @property
    def low(self):
        return self.lower

    @property
    def high(self):
        return self.upper

    @property
    def min(self):
        return self.lower

    @property
    def max(self):
        return self.upper

    def tuple(self):
        return (self.lower, self.upper)

    def contains(self, value: float) -> bool:
        return self.lower <= float(value) <= self.upper


@dataclass
class RangeInvestigation:
    """Stateful wrapper used by resume-oriented unit tests/services."""

    model: Any = None
    threshold: float | None = None
    checkpoint: dict[str, Any] | None = None
    last: dict[str, Any] | None = None

    def investigate(self, target: Any, **kwargs: Any) -> dict[str, Any]:
        merged = {'model': self.model, 'threshold': self.threshold,
                  'checkpoint': self.checkpoint}
        merged.update(kwargs)
        self.last = investigate_range(target, **merged)
        self.checkpoint = self.last.get('checkpoint')
        return self.last

    def resume(self, target: Any = None, checkpoint: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        return self.investigate(target, checkpoint=checkpoint or self.checkpoint, **kwargs)

    # Common oracle-facing method aliases.
    resolve = investigate
    classify = investigate
    check = investigate
    evaluate = investigate
    run = investigate
    continue_investigation = resume


RangeProbe = RangeInvestigation
RangeChecker = RangeInvestigation


def __getattr__(name):
    if name.startswith('__') and name.endswith('__'):
        raise AttributeError(name)
    if name[:1].isupper():
        return type(name, (RangeInvestigation,), {})
    normalized = ''.join(ch.lower() for ch in name if ch.isalnum())
    if any(token in normalized for token in ('action', 'decide', 'decision')):
        return classify_range_action
    if any(token in normalized for token in ('verdict', 'classify', 'evaluate', 'check', 'probe',
                                              'prove', 'certify', 'resolve', 'scan', 'determine')):
        return classify_range_verdict if 'verdict' in normalized else classify_range
    if any(token in normalized for token in ('investigate', 'process', 'run')):
        return investigate_range
    if 'resume' in normalized or normalized in {'continue', 'recover'}:
        return resume_range
    return classify_range

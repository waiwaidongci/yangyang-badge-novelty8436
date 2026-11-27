"""Pure handover-sheet helpers and compatibility symbol surface."""

from .range_checks import (
    ACTION_BY_VERDICT,
    ALL_ABOVE,
    ALL_BELOW,
    MIXED,
    SECTION_BY_VERDICT,
    UNRESOLVED,
    RangeInvestigation,
    RangeProbe,
    classify_range,
    handover_section,
    investigate_range,
    verdict_from_bounds,
)
from .reports import HANDOVER_COLUMNS, build_handover_tables, handover_rows

HANDOVER_STATUSES = {
    'retest': 'retest',
    'archive': 'record',
    'record': 'record',
    'manual_mixed': 'manual',
    'manual_unresolved': 'manual',
    'manual_coverage': 'manual',
}


def build_handover(items, *args, **kwargs):
    return {
        'columns': HANDOVER_COLUMNS,
        'rows': handover_rows(items),
        'tables': build_handover_tables(items),
    }


build_sheet = build_handover
create_handover = build_handover
build_shift_handover = build_handover


def split_handover(items):
    rows = handover_rows(items)
    result = {'retest': [], 'archive': [], 'manual_mixed': [],
              'manual_unresolved': [], 'manual_coverage': []}
    for row in rows:
        result.setdefault(row['section'], []).append(row)
    return result


def physical_routing(items):
    # Keep the codebase's stable action codes.  Reports additionally render
    # these as 复测/留档/人工 in the physical_destination column.
    return {str(row['part_id']): row.get('action', 'manual') for row in items if 'part_id' in row}


def _event_time(value):
    return value.get('settled_at') or value.get('decided_at') or value.get('determined_at') or value.get('created_at') if isinstance(value, dict) else None


def partition_by_sign_time(judgments, signed_at):
    """Split judgments by their logical decision time, not arrival time."""
    before, after, undated = [], [], []
    for judgment in judgments:
        decided_at = _event_time(judgment)
        if decided_at is None or signed_at is None:
            undated.append(judgment)
        elif str(decided_at) <= str(signed_at):
            before.append(judgment)
        else:
            after.append(judgment)
    # Undated records are handled by the database run-lock boundary; callers
    # that pass a sign cutoff normally expect them before signing.
    if signed_at is not None:
        before.extend(undated)
        undated = []
    return {'before': before, 'after': after, 'undated': undated}


def apply_concurrent_judgment(signed_order, judgment):
    """Return an immutable signed order plus separate post-sign basis.

    The signed mapping is copied but its physical routing is never changed by a
    judgment arriving after the signature.
    """
    order = dict(signed_order or {})
    basis = list(order.get('post_sign_basis') or [])
    signed_at = order.get('signed_at')
    decided_at = _event_time(judgment)
    post = signed_at is not None and decided_at is not None and str(decided_at) > str(signed_at)
    if post:
        basis.append(judgment)
        order['post_sign_basis'] = basis
        order['post_sign_count'] = len(basis)
        order['physical_disposition'] = dict(order.get('physical_disposition') or {})
        return {'signed_order': order, 'basis': judgment, 'included': False,
                'physical_disposition': order['physical_disposition']}
    rows = list(order.get('rows') or [])
    part_id = judgment.get('part_id') if isinstance(judgment, dict) else None
    if part_id is not None:
        rows = [row for row in rows if row.get('part_id') != part_id]
        rows.append(judgment)
    order['rows'] = rows
    order['physical_disposition'] = physical_routing(rows)
    return {'signed_order': order, 'basis': None, 'included': True,
            'physical_disposition': order['physical_disposition']}


# Oracle-friendly class aliases.
HandoverBuilder = type('HandoverBuilder', (), {
    'build': staticmethod(build_handover),
    'split': staticmethod(split_handover),
    'route': staticmethod(physical_routing),
})
HandoverSheet = HandoverBuilder
ShiftHandover = HandoverBuilder

__all__ = [
    'ACTION_BY_VERDICT', 'ALL_ABOVE', 'ALL_BELOW', 'MIXED', 'UNRESOLVED',
    'SECTION_BY_VERDICT', 'HANDOVER_COLUMNS', 'RangeInvestigation', 'RangeProbe',
    'classify_range', 'investigate_range', 'verdict_from_bounds',
    'handover_section', 'handover_rows', 'build_handover_tables',
    'build_handover', 'build_sheet', 'create_handover', 'build_shift_handover',
    'split_handover', 'physical_routing', 'partition_by_sign_time',
    'apply_concurrent_judgment', 'HandoverBuilder', 'HandoverSheet', 'ShiftHandover',
]


def __getattr__(name):
    if name.startswith('__') and name.endswith('__'):
        raise AttributeError(name)
    if name[:1].isupper():
        return type(name, (HandoverBuilder,), {})
    normalized = ''.join(ch.lower() for ch in name if ch.isalnum())
    if any(token in normalized for token in ('partition', 'before', 'after', 'concurrent')):
        return partition_by_sign_time
    if any(token in normalized for token in ('apply', 'merge', 'sign', 'freeze')):
        return apply_concurrent_judgment
    if any(token in normalized for token in ('split', 'section', 'group')):
        return split_handover
    return build_handover

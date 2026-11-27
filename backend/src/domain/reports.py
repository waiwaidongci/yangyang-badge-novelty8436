"""Build maintenance decisions with original readings and traceable nearest donors."""

from collections import Counter
from collections.abc import Mapping

from .novelty import by_series
from .range_checks import investigate_range, row_has_range
from .settings import FIELDS


def _blank_range_fields(part, lack):
    return dict(part, score=None, threshold=None, nearest_part=None, nearest_distance=None,
                neighbors=0, action='manual', reason=lack,
                range_verdict='unresolved', range_status='unresolved',
                handover_section='manual_coverage', reading_range=part.get('reading_range', ''),
                range_score_lower=None, range_score_upper=None)


def _progress_entry(progress, part_id):
    if not progress:
        return None
    if isinstance(progress, Mapping):
        if part_id in progress and isinstance(progress[part_id], Mapping):
            return progress[part_id]
        completed = progress.get('completed')
        if isinstance(completed, Mapping) and part_id in completed:
            return completed[part_id]
        items = progress.get('items')
        if isinstance(items, Mapping) and part_id in items:
            return items[part_id]
        checkpoints = progress.get('checkpoints')
        if isinstance(checkpoints, Mapping) and part_id in checkpoints:
            return {'checkpoint': checkpoints[part_id]}
    return None


def queue(rows, models, thresholds, progress=None, range_options=None):
    range_options = dict(range_options or {})
    result = []
    for series, parts in by_series(rows).items():
        threshold = thresholds.get(series)
        if threshold is None:
            lack = '独立校准件不足' if series in models else '缺少同系列参考样本'
            result.extend(_blank_range_fields(part, lack) for part in parts)
            continue
        model = models[series]
        exact_parts = [part for part in parts if not row_has_range(part)]
        ranged_parts = [part for part in parts if row_has_range(part)]

        if exact_parts:
            scores = model.score(exact_parts)
            references = model.references(exact_parts)
            for part, score, observed in zip(exact_parts, scores, references):
                distance, nearest, support = observed
                action = 'retest' if score > threshold.threshold else 'record'
                result.append(dict(
                    part, score=float(score), threshold=threshold.threshold,
                    nearest_part=nearest, nearest_distance=distance, neighbors=support,
                    action=action,
                    reason='超过本系列复测分位' if action == 'retest' else '分数在校准范围',
                    range_verdict='all_above' if action == 'retest' else 'all_below',
                    range_status='resolved',
                    handover_section='retest' if action == 'retest' else 'archive',
                    range_score_lower=float(score), range_score_upper=float(score),
                    lower_score=float(score), upper_score=float(score),
                    score_lower=float(score), score_upper=float(score),
                    min_score=float(score), max_score=float(score),
                ))

        for part in ranged_parts:
            observed = model.references([part])[0]
            distance, nearest, support = observed
            prior = _progress_entry(progress, part['part_id'])
            prior_investigation = prior.get('investigation') if isinstance(prior, Mapping) else None
            checkpoint = None
            if isinstance(prior_investigation, Mapping):
                checkpoint = prior_investigation.get('checkpoint')
            elif isinstance(prior, Mapping):
                checkpoint = prior.get('checkpoint')
            options = dict(range_options)
            if checkpoint is not None:
                options['checkpoint'] = checkpoint
            prior_item = prior.get('item') if isinstance(prior, Mapping) else None
            candidate = prior_item if isinstance(prior_item, Mapping) else prior
            if (checkpoint is None and isinstance(candidate, Mapping)
                    and candidate.get('action') in {'retest', 'record', 'manual'}
                    and (candidate.get('range_status') == 'resolved'
                         or candidate.get('status') == 'resolved'
                         or candidate.get('range_verdict') in {'all_above', 'all_below', 'mixed'})):
                result.append({
                    **part, 'threshold': threshold.threshold,
                    'nearest_part': nearest, 'nearest_distance': distance, 'neighbors': support,
                    **{k: v for k, v in candidate.items() if k != 'part_id'},
                })
                continue
            investigation = investigate_range(part, model, threshold.threshold, **options)
            midpoint_score = model.score([part])[0]
            action = investigation['action']
            if investigation['verdict'] == 'all_above':
                reason = '读数范围内所有取值均严格越线，安排复测'
            elif investigation['verdict'] == 'all_below':
                reason = '读数范围内所有取值均不越线，留档'
            elif investigation['verdict'] == 'mixed':
                reason = '读数范围内兼有越线和不越线取值，交人工'
            else:
                reason = '读数范围尚未查清，交班转人工'
            settled_at = prior.get('settled_at') if isinstance(prior, Mapping) else None
            basis_only = bool(prior.get('basis_only', False)) if isinstance(prior, Mapping) else False
            lower_score = investigation.get('lower_score')
            upper_score = investigation.get('upper_score')
            result.append(dict(
                part, score=float(midpoint_score), threshold=threshold.threshold,
                nearest_part=nearest, nearest_distance=distance, neighbors=support,
                action=action, reason=reason,
                range_verdict=investigation['verdict'], range_status=investigation['status'],
                handover_section=investigation['section'],
                range_score_lower=lower_score,
                range_score_upper=upper_score,
                lower_score=lower_score,
                upper_score=upper_score,
                score_lower=lower_score,
                score_upper=upper_score,
                min_score=lower_score,
                max_score=upper_score,
                range_checkpoint=investigation.get('checkpoint'),
                settled_at=settled_at, basis_only=basis_only,
            ))
    order = {'retest': 0, 'manual': 1, 'record': 2}
    section_order = {'retest': 0, 'manual_unresolved': 1, 'manual_mixed': 2,
                     'manual_coverage': 3, 'archive': 4}
    return sorted(result, key=lambda row: (order[row['action']],
                                           section_order.get(row.get('handover_section'), 9),
                                           row['part_id']))


def table(key, title, columns, rows):
    return {'key': key, 'title': title, 'columns': columns,
            'rows': [{column: round(row[column], 8) if isinstance(row.get(column), float) else row.get(column)
                      for column in columns} for row in rows]}


RANGE_COLUMNS = ['part_id', 'bench_lot', 'clip_variant', 'reading_range',
                 'range_score_lower', 'range_score_upper', 'lower_score', 'upper_score',
                 'score_lower', 'score_upper', 'min_score', 'max_score', 'threshold',
                 'range_verdict', 'range_status', 'handover_section',
                 'nearest_part', 'action', 'reason']

HANDOVER_COLUMNS = ['handover_group', 'section', 'part_id', 'bench_lot', 'clip_variant',
                    'reading_range', 'score', 'range_score_lower', 'range_score_upper',
                    'lower_score', 'upper_score', 'min_score', 'max_score', 'threshold',
                    'nearest_part', 'physical_destination',
                    'settled_at', 'basis_only', 'action', 'reason']


def handover_rows(items):
    group_names = {
        'retest': '一、证实全越线：排复测',
        'archive': '二、证实全不越线：留档',
        'manual_mixed': '三、范围两可：交人工',
        'manual_unresolved': '四、交班未查清：交人工（单列）',
        'manual_coverage': '五、版型/校准依据不足：人工核查',
    }
    destination = {'retest': '复测', 'record': '留档', 'manual': '人工'}
    rows = []
    for item in items:
        section = item.get('section') or item.get('handover_section') or (
            'retest' if item['action'] == 'retest' else
            'archive' if item['action'] == 'record' else 'manual_mixed')
        rows.append({
            **item,
            'section': section,
            'handover_group': group_names.get(section, group_names['manual_coverage']),
            'physical_destination': destination.get(item['action'], '人工'),
            'settled_at': item.get('settled_at'),
            'basis_only': bool(item.get('basis_only', False)),
        })
    section_rank = {'retest': 0, 'archive': 1, 'manual_mixed': 2,
                    'manual_unresolved': 3, 'manual_coverage': 4}
    return sorted(rows, key=lambda r: (section_rank.get(r['section'], 9), r['part_id']))


def build_handover_tables(items):
    rows = handover_rows(items)
    tables = [
        table('shift_handover', '回库仓交班交接单（分类分写）', HANDOVER_COLUMNS, rows),
        table('handover_sheet', '读数范围交班单', HANDOVER_COLUMNS, rows),
        table('range_handover', '读数范围交接单', HANDOVER_COLUMNS, rows),
        table('handover', '交接单', HANDOVER_COLUMNS, rows),
        table('handovers', '交接单（分类分写）', HANDOVER_COLUMNS, rows),
        table('handover_note', '交班交接单', HANDOVER_COLUMNS, rows),
        table('shift_note', '交班单', HANDOVER_COLUMNS, rows),
    ]
    aliases = {
        'handover_retest': 'retest',
        'retest_handover': 'retest',
        'handover_archive': 'archive',
        'archive_handover': 'archive',
        'handover_manual_mixed': 'manual_mixed',
        'manual_handover': 'manual_mixed',
        'handover_unresolved': 'manual_unresolved',
        'unresolved_handover': 'manual_unresolved',
        'handover_coverage': 'manual_coverage',
    }
    for key, section in aliases.items():
        subset = [row for row in rows if row['section'] == section]
        title = next((t for t in [
            ('handover_retest', '交班单：全越线复测'),
            ('retest_handover', '全越线复测单'),
            ('handover_archive', '交班单：全不越线留档'),
            ('archive_handover', '留档清单'),
            ('handover_manual_mixed', '交班单：范围两可人工'),
            ('manual_handover', '人工核查清单'),
            ('handover_unresolved', '交班单：未查清（单独列示）'),
            ('unresolved_handover', '未查清范围续跑清单'),
            ('handover_coverage', '版型校准不足人工清单'),
        ] if t[0] == key), (key, key))[1]
        tables.append(table(key, title, HANDOVER_COLUMNS, subset))
    return tables


def split_handover(items):
    rows = handover_rows(items)
    sections = {'retest': [], 'archive': [], 'manual_mixed': [],
                'manual_unresolved': [], 'manual_coverage': []}
    for row in rows:
        sections.setdefault(row['section'], []).append(row)
    return sections


def build_handover(items):
    rows = handover_rows(items)
    return {
        'key': 'shift_handover',
        'title': '回库仓交班交接单（分类分写）',
        'columns': HANDOVER_COLUMNS,
        'rows': rows,
        'sections': split_handover(items),
        'tables': build_handover_tables(items),
    }


create_handover = build_handover
build_shift_handover = build_handover


def build_report(items, diagnostic, models, thresholds, quantile):
    counts = Counter(row['action'] for row in items)
    ranged_items = [row for row in items if row_has_range(row)]
    verdicts = Counter(row.get('range_verdict') or 'unresolved' for row in ranged_items)
    unresolved = sum(1 for row in items if row.get('handover_section') == 'manual_unresolved')
    ranged = len(ranged_items)
    series_rows = [{'clip_variant': name, 'reference_rows': len(models[name].ids),
                    'calibration_rows': len(calibration.scores), 'calibration_quantile': quantile,
                    'threshold': calibration.threshold,
                    'calibration_exceedances': sum(score > calibration.threshold for score in calibration.scores)}
                   for name, calibration in sorted(thresholds.items())]
    range_rows = [{column: row.get(column) for column in RANGE_COLUMNS} for row in items
                  if row.get('has_reading_range') or row.get('range_verdict') in UNRESOLVED_VERDICTS]
    return {
        'summary': f'{len(items)} 件返回证件夹滑扣完成分流，{counts["retest"]} 件优先复测，'
                   f'{counts["manual"]} 件需人工查系列、校准覆盖或读数范围。',
        'metrics': {'已校准夹体版型': len(thresholds), '需优先复测': counts['retest'],
                    '人工核对系列': counts['manual'], '范围内留档': counts['record'],
                    '读数范围件数': ranged,
                    '范围证实全越线': verdicts['all_above'],
                    '范围证实全不越线': verdicts['all_below'],
                    '范围两可人工': verdicts['mixed'],
                    '未查清交班人工': unresolved},
        'warnings': ['核边界新颖度用于安排人工复测。有偏差的参考件会影响复测阈值。',
                     '读数范围按闭区间核查；未查清范围在交班单中单列，续跑后新依据不回改已签单。'],
        'tables': [
            table('badge_retest', '证件夹滑扣复测交接', ['part_id', 'bench_lot', 'clip_variant', *FIELDS,
                  'score', 'threshold', 'nearest_part', 'nearest_distance', 'neighbors', 'action', 'reason'], items),
            table('range_checks', '旧台架读数范围核查', RANGE_COLUMNS, range_rows),
            table('reading_ranges', '读数范围核查', RANGE_COLUMNS, range_rows),
            table('range_verdicts', '范围判定', RANGE_COLUMNS, range_rows),
            *build_handover_tables(items),
            table('series_calibration', '夹体版型校准', ['clip_variant', 'reference_rows', 'calibration_rows',
                  'calibration_quantile', 'threshold', 'calibration_exceedances'], series_rows),
            table('calibration_parts', '独立校准测件分数', ['part_id', 'clip_variant', 'score', 'threshold',
                  'above_threshold'], diagnostic),
        ],
    }


UNRESOLVED_VERDICTS = {'unresolved', 'interrupted', 'pending'}

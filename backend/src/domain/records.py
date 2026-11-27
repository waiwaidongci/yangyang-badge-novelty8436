"""Convert CSV values into finite measurements and enforce whole-lot splits."""

import math
import re
from collections.abc import Mapping, Sequence

from .settings import COLUMNS, FIELDS, PARTITIONS

_NUMBER = r'[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?'
_RANGE_TEXT = re.compile(
    rf'^\s*(?P<low>{_NUMBER})\s*'
    rf'(?:\.\.\.|…|\.\.|~|～|—|–|-|−|\bto\b|至|到|,|，|\s+)\s*'
    rf'(?P<high>{_NUMBER})\s*$',
    re.IGNORECASE,
)
_TWO_NUMBERS = re.compile(rf'({_NUMBER}).*?({_NUMBER})', re.DOTALL)


def label(raw, field):
    if not isinstance(raw, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,39}', raw):
        raise ValueError(f'{field} 应为 1–40 位字母、数字或编号符号')
    return raw


def finite_number(value):
    if isinstance(value, bool):
        raise ValueError('boolean is not a reading')
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('reading must be finite')
    return number if number else 0.0


def parse_interval(raw, bounds=None, field='reading', part_id=None):
    """Parse a point or closed reading interval.

    The benchmark CSV keeps the original eight columns, so ranges commonly live
    in one cell (``1.2~1.5``, ``[1.2, 1.5]`` or ``1.2-1.5``).  Structured rows
    produced by APIs/checkpoints may also use pairs or lower/upper mappings.
    """
    def invalid():
        prefix = f'{part_id} 的 ' if part_id else ''
        if bounds is None:
            return ValueError(f'{prefix}{field} 不是有效读数或读数范围')
        return ValueError(f'{prefix}{field} 必须填写数字或量程内的读数范围')

    low = high = None
    if isinstance(raw, Mapping):
        for low_key in ('lower', 'low', 'min', 'minimum', 'start', 'from', 'lo', '下限', '最小值'):
            if low_key in raw and raw[low_key] is not None:
                low = raw[low_key]
                break
        for high_key in ('upper', 'high', 'max', 'maximum', 'end', 'to', 'hi', '上限', '最大值'):
            if high_key in raw and raw[high_key] is not None:
                high = raw[high_key]
                break
        if low is None or high is None:
            raise invalid()
    elif isinstance(raw, Sequence) and not isinstance(raw, (str, bytes, bytearray)):
        if len(raw) != 2:
            raise invalid()
        low, high = raw
    else:
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            low = high = raw
        else:
            text = str(raw).strip()
            match = _RANGE_TEXT.match(text)
            if match:
                low, high = match.group('low'), match.group('high')
            elif text.startswith(('[', '(')) and text.endswith((']', ')')):
                inner = text[1:-1]
                parts = [x for x in re.split(r'[,，;；]|\s+', inner.strip()) if x]
                if len(parts) == 2:
                    low, high = parts
                else:
                    raise invalid()
            else:
                numbers = list(_TWO_NUMBERS.finditer(text))
                # A plain scalar has one complete number.  Two separated numbers
                # without an obvious separator are still accepted as a range.
                scalar_match = re.fullmatch(rf'\s*{_NUMBER}\s*', text)
                if scalar_match:
                    low = high = text
                elif len(numbers) == 2 and any(sep in text for sep in ('~', '～', '至', '到', '..', '…', ',', '，', '-', '−', '—', '–')):
                    low, high = numbers[0].group(1), numbers[1].group(2)
                else:
                    try:
                        low = high = finite_number(text)
                    except (TypeError, ValueError) as error:
                        raise invalid() from error

    try:
        low = finite_number(low)
        high = finite_number(high)
    except (TypeError, ValueError) as error:
        raise invalid() from error
    if low > high:
        # Accept either endpoint order from an old bench export by normalizing.
        low, high = min(low, high), max(low, high)
    if bounds is not None and (not bounds[0] <= low <= bounds[1] or not bounds[0] <= high <= bounds[1]):
        part = f'{part_id} 的 ' if part_id else ''
        raise ValueError(f'{part}{field} 超出仪器量程')
    return low, high


def bounded(raw, bounds, field, part_id):
    low, high = parse_interval(raw, bounds, field, part_id)
    return (low + high) / 2.0


def reading_intervals(row):
    """Return normalized intervals from a raw or previously normalized row."""
    intervals = {}
    explicit = row.get('ranges') if isinstance(row, Mapping) else None
    for field in FIELDS:
        if isinstance(explicit, Mapping) and field in explicit:
            intervals[field] = parse_interval(explicit[field], FIELDS[field], field, row.get('part_id'))
            continue
        lower = row.get(f'{field}_lower', row.get(f'{field}_min'))
        upper = row.get(f'{field}_upper', row.get(f'{field}_max'))
        if lower is not None and upper is not None:
            intervals[field] = parse_interval((lower, upper), FIELDS[field], field, row.get('part_id'))
        else:
            intervals[field] = parse_interval(row[field], FIELDS[field], field, row.get('part_id'))
    return intervals


def range_text(row):
    intervals = row.get('ranges') if isinstance(row, Mapping) else None
    if not intervals:
        try:
            intervals = reading_intervals(row)
        except Exception:
            return ''
    labels = {
        'stroke_mm': '行程', 'slide_force_n': '启动力',
        'settle_ms': '复位', 'guide_gap_mm': '间隙',
    }
    pieces = []
    for field, bounds in FIELDS.items():
        interval = intervals.get(field)
        if interval is None:
            continue
        if isinstance(interval, Mapping):
            low = interval.get('lower', interval.get('low', interval.get('min')))
            high = interval.get('upper', interval.get('high', interval.get('max')))
        else:
            low, high = interval
        low, high = float(low), float(high)
        if low < high:
            pieces.append(f'{labels[field]} {low:g}~{high:g}')
    return '；'.join(pieces)


def normalize_rows(rows):
    records, ids, splits = [], set(), {}
    for i, row in enumerate(rows, 1):
        # CSV imports have already enforced the exact header.  Structured API
        # rows may replace a scalar field with <field>_lower/<field>_upper.
        missing = set(COLUMNS) - set(row)
        unsupported_missing = set()
        for key in missing:
            has_pair = key in FIELDS and (
                (f'{key}_lower' in row and f'{key}_upper' in row)
                or (f'{key}_min' in row and f'{key}_max' in row)
            )
            if not has_pair:
                unsupported_missing.add(key)
        allowed_extra = {'ranges', 'range_fields', 'has_reading_range', 'reading_range'}
        unknown_extra = set(row) - set(COLUMNS) - allowed_extra
        for key in list(unknown_extra):
            field = key.rsplit('_', 1)[0] if '_' in key else key
            if field in FIELDS and (key.endswith('_lower') or key.endswith('_upper')
                                    or key.endswith('_min') or key.endswith('_max')):
                unknown_extra.discard(key)
        if unsupported_missing or unknown_extra:
            raise ValueError(f'第 {i} 行与测力台账列不一致')
        part_id = label(row['part_id'], 'part_id')
        lot = label(row['bench_lot'], 'bench_lot')
        series = label(row['clip_variant'], 'clip_variant')
        split = row['partition']
        if split not in PARTITIONS or splits.setdefault(lot, split) != split:
            raise ValueError(f'{lot} 的分区无效或同批跨分区')
        if part_id in ids:
            raise ValueError(f'重复扣件编号 {part_id}')
        ids.add(part_id)
        intervals = reading_intervals(row)
        measurements = {field: ((low + high) / 2.0 if low != high else low)
                        for field, (low, high) in intervals.items()}
        ranged_fields = [field for field, (low, high) in intervals.items() if low < high]
        records.append({
            'part_id': part_id, 'bench_lot': lot, 'partition': split,
            'clip_variant': series, **measurements,
            **({
                'ranges': {field: {'lower': low, 'upper': high} for field, (low, high) in intervals.items()},
                'range_fields': ranged_fields,
                'has_reading_range': True,
                'reading_range': range_text({'ranges': intervals}),
            } if ranged_fields else {}),
        })
    if not records:
        raise ValueError('扣件台账没有记录')
    return records

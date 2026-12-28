"""Immutable IMARPE calendar-month normals; no Excel or network at runtime."""
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
from pathlib import Path


DEFAULT_PATH = Path(__file__).resolve().parent / 'Paita' / 'referencia_mensual.json'
SOURCE_FILES = {
    'tsm': 'TSM_M_2.txt',
    'anomaly': 'ATSM_M_2.txt',
}
SOURCE_ROOT = 'https://siofen-admin.imarpe.gob.pe/img/menuNivel5/SIOFEN_MON_COM_EC_'


def _date(value):
    return value if isinstance(value, date) else date.fromisoformat(value) if value else date.today()


def _monthly_rows(text):
    rows = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith('%'):
            continue
        tokens = line.split()
        if len(tokens) != 3:
            raise ValueError('Invalid monthly IMARPE row')
        year, month = int(tokens[0]), int(tokens[1])
        date(year, month, 1)
        try:
            value = Decimal(tokens[2])
        except InvalidOperation as error:
            raise ValueError('Invalid monthly IMARPE value') from error
        if value.is_finite() and value > -90:
            key = f'{year:04}-{month:02}'
            if key in rows and rows[key] != value:
                raise ValueError('Conflicting duplicate monthly row')
            rows = {**rows, key: value}
    return rows


def derive_reference(tsm_text, anomaly_text, as_of=None):
    """Choose latest closed paired month for each calendar month.

    Rounded TSM minus rounded ATSM may vary by 0.01 C across years.
    Larger historical discrepancies fail, rather than silently changing normal.
    """
    cutoff = _date(as_of)
    cutoff_month = cutoff.strftime('%Y-%m')
    tsm, anomaly = _monthly_rows(tsm_text), _monthly_rows(anomaly_text)
    pairs = sorted(key for key in tsm.keys() & anomaly.keys() if key < cutoff_month)
    months = {}
    for month in range(1, 13):
        key = f'{month:02}'
        selected = [period for period in pairs if period.endswith('-' + key)]
        if not selected:
            raise ValueError('All 12 calendar months require a closed paired observation')
        normals = [tsm[period] - anomaly[period] for period in selected]
        spread = max(normals) - min(normals)
        if spread > Decimal('0.01'):
            raise ValueError(f'Month {key}: monthly normal not consistent across years')
        last = selected[-1]
        months = {**months, key: {
            'value': float(normals[-1]), 'source_month': last,
            'source_tsm': float(tsm[last]), 'source_anomaly': float(anomaly[last]),
            'paired_years': len(selected), 'historical_spread_c': float(spread),
        }}
    return {
        'schema_version': 1, 'station': 'Paita', 'climatology': '1991-2020',
        'snapshot_as_of': cutoff.isoformat(),
        'method': 'Latest closed monthly TSM minus monthly ATSM for each calendar month',
        'monthly_values': {key: item['value'] for key, item in months.items()},
        'months': months,
    }


def load_paita_reference(path=None, as_of=None):
    """Validate snapshot against original monthly source bytes and source dates."""
    path = Path(path) if path else DEFAULT_PATH
    snapshot = json.loads(path.read_text(encoding='utf-8'))
    if snapshot.get('schema_version') != 1 or snapshot.get('climatology') != '1991-2020':
        raise ValueError('Unsupported Paita monthly reference')
    texts = {}
    for proof in snapshot.get('sources', []):
        kind = proof.get('kind')
        expected_path = 'referencia_mensual/' + SOURCE_FILES.get(kind, '')
        if kind not in SOURCE_FILES or proof.get('path') != expected_path:
            raise ValueError('Invalid monthly source path')
        if proof.get('url') != SOURCE_ROOT + SOURCE_FILES[kind]:
            raise ValueError('Invalid monthly source URL')
        raw = (path.parent / expected_path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != proof.get('sha256'):
            raise ValueError('Monthly source hash mismatch')
        texts = {**texts, kind: raw.decode('utf-8-sig')}
    if set(texts) != set(SOURCE_FILES):
        raise ValueError('Both monthly source proofs are required')
    derived = derive_reference(texts['tsm'], texts['anomaly'], snapshot['snapshot_as_of'])
    if any(snapshot.get(key) != derived[key] for key in derived):
        raise ValueError('Monthly reference does not match source proofs')
    cutoff_month = _date(as_of).strftime('%Y-%m')
    if any(item['source_month'] >= cutoff_month for item in snapshot['months'].values()):
        raise ValueError('Monthly reference contains a source month not yet closed')
    return snapshot


def period_anomaly(observed_sst, month, reference=None):
    """Mean observed daily SST minus ONE fixed calendar-month normal."""
    values = tuple(observed_sst)
    if not values or any(isinstance(value, bool) or not isinstance(value, (int, float))
                         or not math.isfinite(value) for value in values):
        raise ValueError('Finite daily SST observations are required')
    if not 1 <= month <= 12:
        raise ValueError('Invalid calendar month')
    reference = reference if reference is not None else load_paita_reference()
    return math.fsum(values) / len(values) - reference['monthly_values'][f'{month:02}']


def build_snapshot(as_of):
    """Explicit maintenance only: freeze cached official sources, then derive."""
    target = DEFAULT_PATH.parent / 'referencia_mensual'
    target.mkdir(parents=True, exist_ok=True)
    proofs, texts = [], {}
    for kind, filename in SOURCE_FILES.items():
        raw = (DEFAULT_PATH.parent / 'validacion_imarpe' / filename).read_bytes()
        (target / filename).write_bytes(raw)
        texts = {**texts, kind: raw.decode('utf-8-sig')}
        proofs = [*proofs, {'kind': kind, 'path': 'referencia_mensual/' + filename,
                           'url': SOURCE_ROOT + filename,
                           'sha256': hashlib.sha256(raw).hexdigest(),
                           'retrieved_on': '2026-10-20'}]
    snapshot = {**derive_reference(texts['tsm'], texts['anomaly'], as_of), 'sources': proofs}
    DEFAULT_PATH.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return snapshot


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', action='store_true', help='Explicitly freeze official cached monthly proofs')
    parser.add_argument('--as-of', default=None)
    args = parser.parse_args()
    if args.build:
        build_snapshot(args.as_of)
    print(json.dumps(load_paita_reference(as_of=args.as_of)['monthly_values'], indent=2))

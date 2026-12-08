"""Restore source coverage without treating a directory hit as opening evidence."""
from __future__ import annotations

import base64
import gzip
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from monthly_update import DBLAND_SNAPSHOT, load_app_data, phone_suffix

START, END = '2026-01', '2026-10'
VERIFIED_LINKS = ((2026030391, '2026-09-09', '0669'), (2026030399, '2026-09-04', '5271'),
                  (2026030400, '2026-09-18', '0270'),
                  (2026030395, '2026-09-29', '3103'), (2026030363, '2026-09-27', '1556'),
                  (2026030383, '2026-09-30', '8315'), (2026030385, '2026-09-15', '2601'),
                  (2026030361, '2026-10-15', '5858'), (2026030492, '2026-09-30', '1079'),
                  (2026030341, '2026-09-12', '8683'), (2026030396, '2026-09-09', '7645'))
# Existing DB labels on these two rows belonged to another branch; replace them before reconciliation.
VERIFIED_DB_CORRECTIONS = ((2026030465, '2026-10-25', '9254'), (2026030472, '2026-10-12', '6186'))
VERIFIED_ADDITIONAL_DB_ROWS = ((2026030375, '2026-10-17', '2797'),)
CITY_PREFIXES = {
    '서울': ('서울',), '부산': ('부산',), '대구': ('대구',), '인천': ('인천',),
    '대전': ('대전',), '울산': ('울산',), '세종': ('세종',), '경기': ('경기',),
    '강원': ('강원',), '충북': ('충북', '충청북'), '충남': ('충남', '충청남'),
    '전북': ('전북', '전라북'), '전남광주': ('전남광주', '전남', '전라남', '광주광역', '광주'),
    '경북': ('경북', '경상북'), '경남': ('경남', '경상남'), '제주': ('제주',),
}


def province(token: str) -> str:
    return next((k for k, prefixes in CITY_PREFIXES.items() if any(token.startswith(p) for p in prefixes)), '')


def normalized_name(text: str) -> str:
    return re.sub(r'[^0-9a-z가-힣*]', '', (text or '').lower())


def agrees(mask: str, name: str) -> bool:
    left, right = normalized_name(mask), normalized_name(name)
    if len(left.replace('*', '')) < 4 or not right or '*' in right:
        return False
    pattern = '.*'.join(re.escape(fragment) for fragment in re.split(r'\*+', left))
    return bool(re.fullmatch(pattern, right))


def area_terms(value: str) -> set[str]:
    tokens = value.split()[1:]
    parts = {t for t in tokens if len(t) >= 2 and not t.isdigit() and '*' not in t}
    return {t[:-1] if t.endswith(('시', '군', '구')) and len(t) >= 3 else t for t in parts}


def same_area(raw: dict, record: dict) -> bool:
    address = raw.get('address') or ''
    for a in (record.get('address'), record.get('sourceAddress')):
        if not a or not address:
            continue
        if province(address.split()[0]) and province(address.split()[0]) == province(a.split()[0]) and area_terms(address) & area_terms(a):
            return True
    return False


def phone_key(value: str) -> tuple[str, str]:
    p = re.match(r'^(\d{2,4})[- ]', value or '')
    suffix = re.search(r'[- ](\d{4})$', value or '')
    return (p[1] if p else '', suffix[1] if suffix else '')


def snapshot_rows() -> list[dict]:
    raw = gzip.decompress(base64.b64decode(DBLAND_SNAPSHOT.read_text(encoding='ascii')))
    return [r for r in json.loads(raw)['rows'] if START <= r['date'][:7] <= END]


def raw_key(r: dict) -> tuple[str, str, tuple[str, str]]:
    return r['date'].replace(' ', 'T')[:19], normalized_name(r['name']), phone_key(r['phone'])


def raw_row_for(rows: list[dict], when: str, suffix: str) -> dict:
    candidates = [r for r in rows if r['date'][:10] == when and phone_suffix(r['phone']) == suffix]
    if len(candidates) != 1:
        raise ValueError(f'원본 날짜와 끝자리 재확인 필요: {when}/{suffix}')
    return candidates[0]


def add_db_evidence(record: dict, raw: dict) -> None:
    record.update(dbName=raw['name'], dbDate=raw['date'],
                  dbUrl=f"https://db-land.kr/archive/place/021302/{raw['page']}",
                  dbSourceAddress=raw['address'], dbSourcePhone=raw['phone'],
                  source='DB랜드+QDB' if record.get('qdbName') else 'DB랜드만')


def apply_verified_events(records: list[dict], rows: list[dict]) -> None:
    path = Path(__file__).with_name('2026-reconciled-events.json')
    events = json.loads(path.read_text(encoding='utf-8'))
    for item in events:
        raw = raw_row_for(rows, item['registrationDate'], item['tail'])
        current = next((r for r in records if r['id'] == item['id']), None)
        existing = next((r for r in records if r.get('dbName') == raw['name'] and
                         r.get('dbDate', '').replace(' ', 'T')[:19] == raw['date'][:19] and
                         str(r.get('placeId')) == item['placeId']), None)
        if current is None and existing is not None:
            current = existing
        if current is None:
            current = {'id': item['id'], 'phone': raw['phone'], 'qdbName': '', 'qdbDate': '', 'qdbUrl': '',
                       'sourceAddress': raw['address'], 'historicalBackfill': True}
            records.append(current)
        add_db_evidence(current, raw)
        registration = min(raw['date'], current.get('qdbDate') or raw['date'])
        current.update(month=registration[:7], date=registration,
                       placeId=item['placeId'], naverUrl=f"https://map.naver.com/p/entry/place/{item['placeId']}",
                       name=item['name'], brand=item['brand'], address=item['address'], brandStatus='네이버 확인',
                       identity='확인', reviewRequired=False, adjudicationLocked=True,
                       judgment=item['judgment'], reason=item['note'], evidenceNote=item['note'],
                       evidenceType=item.get('evidenceType', '날짜가 확인된 플레이스 공지·리뷰'))
        if item.get('roadviewDate'):
            if item['roadviewDate'] >= registration[:7]:
                raise ValueError(f"등록월 이전 거리뷰 필요: {item['id']}")
            current.update(roadviewUrl=item['roadviewUrl'], roadviewEvidenceUrl=item['roadviewUrl'],
                           roadviewEvidenceDate=item['roadviewDate'], roadviewVerified=True,
                           roadviewBeforeRegistrationHasLaundry=item['judgment'] == '기존/양도매장',
                           evidenceType='등록 전 거리뷰', evidenceUrl=item['roadviewUrl'])
        else:
            if item['judgment'] == '기존/양도매장' and item['evidenceDate'] >= registration[:10]:
                raise ValueError(f"등록일 이전 근거 필요: {item['id']}")
            current.update(evidenceUrl=item['evidenceUrl'], operationEvidenceDate=item['evidenceDate'])


def merge_same_place_same_day(records: list[dict]) -> list[dict]:
    """A verified backfill must not create a second event for the same Place and day."""
    groups = defaultdict(list)
    for row in records:
        if row.get('placeId') and row.get('month', '').startswith('2026-'):
            groups[str(row['placeId']), row['date'][:10]].append(row)
    dropped = set()
    for group in groups.values():
        if len(group) < 2:
            continue
        keep = max(group, key=lambda row: (row.get('roadviewVerified') is True,
                   bool(row.get('adjudicationLocked')), bool(row.get('operationEvidenceDate')),
                   bool(row.get('dbName') and row.get('qdbName')), -row['id']))
        for row in group:
            if row is keep:
                continue
            dropped.add(id(row))
            ids = set(keep.get('mergedRecordIds', [])) | set(row.get('mergedRecordIds', [])) | {row['id']}
            keep['mergedRecordIds'] = sorted(ids - {keep['id']})
            db_fields = ('dbName', 'dbDate', 'dbUrl', 'dbSourcePhone', 'dbAddress')
            if row.get('dbName') and row.get('dbDate') and row.get('dbDate') != keep.get('dbDate'):
                extra = keep.setdefault('additionalDbRegistrations', [])
                for entry in [{k: row[k] for k in db_fields if row.get(k)}, *row.get('additionalDbRegistrations', [])]:
                    if entry not in extra:
                        extra.append(entry)
            for field in (*db_fields, 'qdbName', 'qdbDate', 'qdbUrl', 'qdbAddress'):
                if not keep.get(field) and row.get(field):
                    keep[field] = row[field]
        if keep.get('dbName') and keep.get('qdbName'):
            keep['source'] = 'DB랜드+QDB'
            db_date, qdb_date = keep.get('dbDate'), keep.get('qdbDate')
            if db_date and qdb_date and db_date[:10] == qdb_date[:10] == keep['date'][:10]:
                keep['date'] = min(db_date.replace(' ', 'T'), qdb_date.replace(' ', 'T'))
    return [row for row in records if id(row) not in dropped]


def reconcile(records: list[dict], archived: list[dict]) -> dict:
    rows = snapshot_rows()
    apply_verified_events(records, rows)
    records[:] = merge_same_place_same_day(records)
    pool = records + archived
    by_id = {r['id']: r for r in pool}
    for identifier, when, suffix in VERIFIED_DB_CORRECTIONS:
        r = by_id.get(identifier)
        if r and phone_suffix(r['phone']) == suffix:
            raw = raw_row_for(rows, when, suffix)
            add_db_evidence(r, raw)
            r['dbAddress'] = raw['address']
    for identifier, when, suffix in VERIFIED_LINKS:
        r = by_id.get(identifier)
        if r and not r.get('dbName') and phone_suffix(r['phone']) == suffix:
            add_db_evidence(r, raw_row_for(rows, when, suffix))
    for identifier, when, suffix in VERIFIED_ADDITIONAL_DB_ROWS:
        r = by_id.get(identifier)
        if r and phone_suffix(r['phone']) == suffix:
            row = {}
            add_db_evidence(row, raw_row_for(rows, when, suffix))
            row.pop('source')
            extra = r.setdefault('additionalDbRegistrations', [])
            if row not in extra:
                extra.append(row)
    known = {(str(r.get('dbDate') or '').replace(' ', 'T')[:19], normalized_name(r.get('dbName')), phone_key(r.get('dbSourcePhone') or r.get('phone')))
             for r in pool if r.get('dbDate') and r.get('dbName')}
    known.update((extra['dbDate'].replace(' ', 'T')[:19], normalized_name(extra['dbName']),
                  phone_key(extra.get('dbSourcePhone') or row.get('phone')))
                 for row in pool for extra in row.get('additionalDbRegistrations', [])
                 if extra.get('dbDate') and extra.get('dbName'))
    index = defaultdict(list)
    for r in pool:
        p = phone_key(r.get('phone'))
        if all(p) and r.get('qdbName') and not r.get('dbName'):
            index[r['month'], p].append(r)

    linked = Counter()
    matched = Counter()
    pending = []
    for raw in rows:
        m = raw['date'][:7]
        k = raw_key(raw)
        if k in known:
            matched[m] += 1
            continue
        candidates = []
        for r in index[m, k[2]]:
            q = r.get('qdbDate') or r['date']
            delta_days = abs((date.fromisoformat(raw['date'][:10]) - date.fromisoformat(q[:10])).days)
            if (not r.get('dbName') and delta_days <= 4 and same_area(raw, r)
                    and agrees(raw['name'], r['name']) and agrees(r['qdbName'], r['name'])):
                candidates.append(r)
        if len(candidates) == 1:
            add_db_evidence(candidates[0], raw)
            linked[m] += 1
            matched[m] += 1
        else:
            pending.append(raw)

    raw_counts, missing = Counter(r['date'][:7] for r in rows), Counter(r['date'][:7] for r in pending)
    report = {m: {'dbRows': n, 'dbMatched': matched[m], 'dbUnmatched': missing[m]} for m, n in sorted(raw_counts.items())}
    return {'coverage': report, 'linkedNow': dict(sorted(linked.items())), 'unmatched': pending}


if __name__ == '__main__':
    _, dashboard = load_app_data()
    audit = Path(__file__).with_name('july-november-2026-unresolved.json')
    report = reconcile(dashboard['records'], [r['record'] for r in json.loads(audit.read_text(encoding='utf-8'))])
    report.pop('unmatched')
    print(json.dumps(report, ensure_ascii=False))

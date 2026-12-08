"""List annual review coverage without changing judgments or dashboard data."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

from monthly_update import load_app_data

VERIFIED_EVIDENCE = {'등록 전 거리뷰', '날짜 있는 대체 근거', '사용자 확인'}


def evidence_status(row: dict) -> str:
    if row.get('evidenceType') == '사용자 확인' and row.get('adjudicationLocked'):
        return '사용자 확인'
    capture = row.get('roadviewEvidenceDate', '')
    if (row.get('roadviewVerified') is True
            and row.get('roadviewEvidenceUrl')
            and capture and capture < row['date'][:7]
            and isinstance(row.get('roadviewBeforeRegistrationHasLaundry'), bool)):
        return '등록 전 거리뷰'
    if (row.get('evidenceType') in {'날짜가 확인된 플레이스 공지·리뷰', '등록 전 공공 상권자료', '동일 플레이스 재등록'}
            and row.get('evidenceUrl') and row.get('operationEvidenceDate')):
        return '날짜 있는 대체 근거'
    if not row.get('placeId'):
        return '플레이스 매칭 필요'
    return '거리뷰 또는 대체 근거 필요'


def inventory(data: dict, archive: list[dict], year: str) -> list[dict]:
    active = {(r['month'], r['id']): r for r in data['records'] if r['month'].startswith(year + '-')}
    rows = []
    for row in active.values():
        rows.append(dict(row, auditLocation='대시보드', auditEvidence=evidence_status(row)))
    for item in archive:
        if item.get('disposition') == '셀프빨래방 아님 — 집계 제외':
            continue
        row = item['record']
        key = row['month'], row['id']
        if key not in active and key[0].startswith(year + '-'):
            rows.append(dict(row, auditLocation='미확정 별도 보존', auditEvidence=evidence_status(row)))
    return sorted(rows, key=lambda r: (r['month'], r['date'], r['id']))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--year', default='2026')
    parser.add_argument('--month', help='YYYY-MM: print individual unverified cases')
    args = parser.parse_args()
    data = load_app_data()[1]
    archive_path = Path(__file__).with_name('july-november-2026-unresolved.json')
    archive = json.loads(archive_path.read_text(encoding='utf-8'))
    rows = inventory(data, archive, args.year)
    for m in range(1, 12):
        month = f'{args.year}-{m:02}'
        group = [r for r in rows if r['month'] == month]
        print(json.dumps({'month': month, 'records': len(group),
                          'active': sum(r['auditLocation'] == '대시보드' for r in group),
                          'evidence': dict(Counter(r['auditEvidence'] for r in group))}, ensure_ascii=False))
    if args.month:
        for row in rows:
            if row['month'] == args.month and row['auditEvidence'] != '등록 전 거리뷰':
                fields = ('id', 'date', 'name', 'address', 'placeId', 'naverUrl', 'judgment', 'auditEvidence')
                print(json.dumps({k: row.get(k) for k in fields}, ensure_ascii=False))


if __name__ == '__main__':
    main()

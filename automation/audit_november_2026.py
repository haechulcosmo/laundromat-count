"""11월 검수 전 자동 신규 판정이 확정 통계에 포함되지 않도록 합니다."""
from __future__ import annotations
import json
from collections import Counter
from pathlib import Path
from monthly_update import load_app_data, replace_app_data
from repair_app_data import monthly_history
from adjudication_policy import apply_owner_corrections, verified_new
from reconcile_2026_sources import reconcile
from annual_roadview_queue import inventory, VERIFIED_EVIDENCE


def load_review_evidence() -> dict:
    evidence = {}
    for filename in ('november-2026-review-evidence.json', 'midyear-2026-review-evidence.json',
                     'early-2026-review-evidence.json'):
        path = Path(__file__).with_name(filename)
        for item in json.loads(path.read_text(encoding='utf-8')):
            key = (item.get('month', '2026-11'), item['id'])
            if key in evidence:
                raise ValueError(f'중복 검수 근거: {key}')
            evidence[key] = item
    return evidence


def apply_review_evidence(records: list[dict], evidence: dict) -> list[dict]:
    excluded_by_place = {item['placeId']: item for (month, _), item in evidence.items()
                         if month == '2026-11' and item['judgment'] == '집계 제외'}
    excluded = []
    for row in records:
        month = row.get('month')
        item = evidence.get((month, row['id']))
        if item is None and month == '2026-11':
            item = excluded_by_place.get(row.get('placeId'))
        if item is None:
            continue
        if item.get('sourceFields'):
            row.update(item['sourceFields'])
        row['name'] = item.get('name', row['name'])
        if item.get('brand'):
            row.update(brand=item['brand'], brandStatus='네이버 확인')
        if item.get('placeId'):
            row['placeId'] = item['placeId']
            row['naverUrl'] = f"https://map.naver.com/p/entry/place/{item['placeId']}"
        if item.get('address'):
            row.setdefault('sourceAddress', row['address'])
            row['address'] = item['address']
        if item.get('roadviewUrl'):
            row['roadviewUrl'] = item['roadviewUrl']
        if item.get('archive') and not item['judgment']:
            for stale in ('adjudicationLocked', 'evidenceUrl', 'operationEvidenceDate', 'roadviewVerified',
                          'roadviewEvidenceDate', 'roadviewEvidenceUrl', 'roadviewBeforeRegistrationHasLaundry'):
                row.pop(stale, None)
            if not item.get('roadviewUrl'):
                row.pop('roadviewUrl', None)
            if item.get('clearIdentity'):
                for stale in ('placeId', 'naverUrl', 'identityBasis', 'matchConfidence'):
                    row.pop(stale, None)
                row.update(identity='미확인', brandStatus='검증 근거 부족')
            row.update(judgment='사용자검토필요', reviewRequired=True, reason=item['note'],
                       evidenceNote=item['note'], evidenceType='운영이력 미확인')
            continue
        if 'evidenceDate' in item:
            note = f"{item['evidenceDate']} / {item['note']}"
            if item['judgment'] == '집계 제외':
                excluded.append({'id': row['id'], 'name': row['name'], 'reason': note, 'evidenceUrl': item['evidenceUrl']})
                continue
            if item['judgment'] == '기존/양도매장' and item['evidenceDate'] >= row['date'][:10]:
                raise ValueError(f"등록일 이후 운영 근거: {row['id']}")
            row.update(judgment=item['judgment'], reviewRequired=False, adjudicationLocked=True,
                       reason=note, evidenceNote=note, evidenceType=item.get('evidenceType', '날짜가 확인된 플레이스 공지·리뷰'),
                       evidenceUrl=item['evidenceUrl'], operationEvidenceDate=item['evidenceDate'])
            continue
        if not item.get('roadviewDate') and not item['judgment']:
            row['evidenceNote'] = item['note']
            if item.get('archive'):
                row.update(judgment='사용자검토필요', reviewRequired=True, reason=item['note'])
            continue
        row['roadviewUrl'] = item['roadviewUrl']
        row['evidenceNote'] = f"{item['roadviewDate']} 촬영 / {item['note']}"
        if not item['judgment']:
            continue
        if item['roadviewDate'] >= row['date'][:7]:
            raise ValueError(f"등록월 이후 거리뷰 근거: {row['id']}")
        row.update(
            judgment=item['judgment'], reviewRequired=False, adjudicationLocked=True,
            reason=row['evidenceNote'], evidenceType='등록 전 거리뷰', evidenceUrl=item['roadviewUrl'],
            roadviewVerified=True, roadviewEvidenceDate=item['roadviewDate'],
            roadviewEvidenceUrl=item['roadviewUrl'],
            roadviewBeforeRegistrationHasLaundry=item['judgment'] == '기존/양도매장',
        )
    return excluded


def archive_unresolved(records: list[dict], archive: dict, evidence: dict) -> list[dict]:
    kept = []
    for row in records:
        key = (row.get('month'), row['id'])
        item = evidence.get(key, {})
        if ('2026-07' <= (key[0] or '') <= '2026-11' or item.get('archive')) and row.get('judgment') == '사용자검토필요':
            archive[key] = {
                'disposition': '근거 부족 — 신규·기존 통계에서 제외',
                'note': row.get('evidenceNote') or row.get('reason') or '날짜 있는 개점·운영 근거 미확인.',
                'evidenceUrl': item.get('evidenceUrl') or item.get('roadviewUrl') or row.get('naverUrl', ''),
                'record': row,
            }
        else:
            kept.append(row)
    return kept


def main():
    html, data = load_app_data()
    records = data['records']
    archive_path = Path(__file__).with_name('july-november-2026-unresolved.json')
    previous_archive = json.loads(archive_path.read_text(encoding='utf-8')) if archive_path.exists() else []
    archive = {(item['record']['month'], item['record']['id']): item for item in previous_archive}
    evidence = load_review_evidence()
    active_keys = {(row['month'], row['id']) for row in records}
    for key in list(archive):
        item = evidence.get(key, {})
        if archive[key].get('disposition') == '셀프빨래방 아님 — 집계 제외' and item.get('judgment') == '집계 제외':
            continue
        if item.get('judgment') in {'신규오픈', '기존/양도매장', '집계 제외'}:
            item = archive.pop(key)
            if key not in active_keys:
                records.append(item['record'])
        elif item.get('archive') and key not in active_keys:
            apply_review_evidence([archive[key]['record']], {key: item})
            archive[key]['note'] = item['note']
            archive[key]['evidenceUrl'] = item.get('evidenceUrl') or item.get('roadviewUrl') or archive[key]['record'].get('naverUrl', '')
    apply_owner_corrections(records)
    excluded = apply_review_evidence(records, evidence)
    excluded_ids = {item['id'] for item in excluded}
    removed = []
    # 11월 2일 DB랜드와 QDB의 호텔런드리 오류역점은 매장과 전화 뒷자리가 일치한다.
    hotel = next((row for row in records if row['id'] == 2026030436), None)
    duplicate = next((row for row in records if row.get('month') == '2026-11'
                      and row.get('dbName') == '호텔**역점' and row.get('phone') == '070-****-4026'
                      and str(row.get('dbDate') or '').startswith('2026-11-02')), None)
    if hotel is not None and duplicate is not None and hotel is not duplicate:
        for field in ('dbName', 'dbDate', 'dbUrl'):
            hotel[field] = duplicate[field]
        hotel['date'] = duplicate['dbDate']
        hotel['source'] = 'DB랜드+QDB'
        hotel['identityBasis'] = '11월 2일 DB랜드·QDB 상호, 전화 끝자리 4026, 네이버 플레이스 주소 대조'
        removed.append({'canonicalId': hotel['id'], 'record': duplicate})
        excluded_ids.add(duplicate['id'])
    seen = {}
    kept = []
    for row in records:
        if row['id'] in excluded_ids:
            key = row.get('month'), row['id']
            if '2026-08' <= (key[0] or '') <= '2026-10' and evidence.get(key, {}).get('judgment') == '집계 제외':
                item = evidence[key]
                archive[key] = {'disposition': '셀프빨래방 아님 — 집계 제외',
                                'note': item['note'], 'evidenceUrl': item['evidenceUrl'], 'record': row}
            elif row.get('month') != '2026-11':
                # Only remove verified exclusions in the explicitly reviewed period.
                kept.append(row)
            continue
        name = ''.join(str(row.get('name') or '').split())
        phone = str(row.get('phone') or '')
        region = str(row.get('address') or '').split()[:2]
        key = (name, phone, tuple(region), str(row.get('date') or '')[:10])
        eligible = row.get('month') == '2026-11' and '*' not in name and len(name) >= 6 and bool(phone)
        if eligible and key in seen:
            canonical = seen[key]
            canonical.setdefault('mergedRecordIds', []).append(row['id'])
            for field in ['dbName', 'dbDate', 'dbUrl', 'qdbName', 'qdbDate', 'qdbUrl']:
                if not canonical.get(field) and row.get(field):
                    canonical[field] = row[field]
            if canonical.get('dbName') and canonical.get('qdbName'):
                canonical['source'] = 'DB랜드+QDB'
            removed.append({'canonicalId': canonical['id'], 'record': row})
            continue
        if eligible:
            seen[key] = row
        kept.append(row)

    unsafe_reasons = ('과거 동일 매장 재등장 근거가 확인되지 않아',)
    for row in kept:
        if row.get('month') != '2026-11' or row.get('adjudicationLocked'):
            continue
        if row.get('judgment') == '신규오픈' and not verified_new(row) and any(s in str(row.get('reason') or '') for s in unsafe_reasons):
            row['previousAutomaticJudgment'] = {'judgment': row['judgment'], 'reason': row.get('reason'), 'evidenceType': row.get('evidenceType')}
            row.update(judgment='사용자검토필요', reviewRequired=True,
                       reason='상호 식별은 완료됐으나 등록일 이전 동일 위치 거리뷰 검수 미완료. 개설 판정 미확정.',
                       evidenceType='운영이력 미검수')
    kept = archive_unresolved(kept, archive, evidence)
    source_report = reconcile(kept, [item['record'] for item in archive.values()])
    kept.sort(key=lambda row: row['date'].replace(' ', 'T')[:19], reverse=True)
    data['records'] = kept
    data['dbLandAuditCoverage2026'] = source_report['coverage']
    source_audit = Path(__file__).with_name('2026-source-coverage.json')
    source_audit.write_text(json.dumps({k: v for k, v in source_report.items() if k != 'linkedNow'},
                                      ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    audit_counts = dict(sorted(Counter(key[0] for key, item in archive.items()
                                       if item.get('disposition') != '셀프빨래방 아님 — 집계 제외').items()))
    data['unresolvedAuditExcludedByMonth'] = audit_counts
    counts = {}
    for row in inventory(data, list(archive.values()), '2026'):
        if row['month'] > '2026-11':
            continue
        c = counts.setdefault(row['month'], {'total': 0, 'verified': 0, 'provisionalInTable': 0})
        c['total'] += 1
        verified = row['auditEvidence'] in VERIFIED_EVIDENCE
        c['verified'] += verified
        c['provisionalInTable'] += not verified and row['auditLocation'] == '대시보드'
    data['reviewCoverage2026'] = counts
    archive_path.write_text(json.dumps(list(archive.values()), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    data['monthlyHistory'] = monthly_history(kept)
    summary = {'month': '2026-11', 'total': sum(r.get('month') == '2026-11' for r in kept),
               'judgments': dict(Counter(r.get('judgment') for r in kept if r.get('month') == '2026-11')),
               'removedDuplicates': removed,
               'unresolvedExcluded': audit_counts.get('2026-11', 0),
               'roadviewVerified': sum(r.get('month') == '2026-11' and r.get('roadviewVerified') is True for r in kept),
               'roadviewReviewCompleted': False}
    path = Path(__file__).parent / 'november-2026-audit.json'
    previous = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    summary['removedDuplicates'] = previous.get('removedDuplicates', []) + removed
    midyear_excluded_ids = {identifier for (month, identifier), item in evidence.items()
                            if '2026-08' <= month <= '2026-10' and item['judgment'] == '집계 제외'}
    summary['excludedNonStores'] = previous.get('excludedNonStores', []) + [
        item for item in excluded if item['id'] not in {row['id'] for row in previous.get('excludedNonStores', [])}
        and item['id'] not in midyear_excluded_ids
    ]
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    replace_app_data(html, data)
    print(json.dumps({k:v for k,v in summary.items() if k != 'removedDuplicates'}, ensure_ascii=False))


if __name__ == '__main__':
    main()

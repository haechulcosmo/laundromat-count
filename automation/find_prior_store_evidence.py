"""공단 상권자료 분기 ZIP과 대시보드를 대조해 등록 전 영업 근거 후보만 출력한다."""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

from monthly_update import load_app_data


ROAD = re.compile(r'(?:^|\s)([^\s*]+(?:길|로))\s+(\d+(?:-\d+)?)(?![\d*-])')
GENERIC = re.compile(r'셀프빨래방|셀프빨래|빨래방|코인세탁|무인|24시간|24시')


def norm(value: str) -> str:
    return re.sub(r'[^가-힣a-z0-9]', '', value.lower())


def identity(value: str) -> str:
    return GENERIC.sub('', norm(value or ''))


def road(value: str) -> tuple[str, str] | None:
    m = ROAD.search(value or '')
    return m.groups() if m else None


def main(paths: list[str], from_month: str = '2026-07', through_month: str = '2026-11') -> None:
    _, data = load_app_data()
    records = [r for r in data['records'] if from_month <= r['month'] <= through_month
               and r['judgment'] != '기존/양도매장' and not r.get('adjudicationLocked')]
    by_name, by_road = defaultdict(list), defaultdict(list)
    for r in records:
        n = identity(r['name'])
        if len(n) >= 4 and '*' not in r['name']:
            by_name[n].append(r)
        for value in {r.get('address') or '', r.get('sourceAddress') or '', r.get('qdbAddress') or '', r.get('dbAddress') or ''}:
            if street := road(value):
                by_road[street].append(r)

    seen = set()
    for src in paths:
        filename = Path(src).name
        stamp = re.search(r'20\d{6}', filename).group(0)
        cutoff = f'{stamp[:4]}-{stamp[4:6]}-{stamp[6:]}'
        with zipfile.ZipFile(src) as z:
            for member in z.namelist():
                if not member.lower().endswith('.csv') or member.endswith('/') or '__MACOSX' in member:
                    continue
                with z.open(member) as f:
                    reader = csv.reader(io.TextIOWrapper(f, encoding='utf-8-sig', newline=''))
                    header = next(reader, [])
                    if not {'상권업종소분류코드', '상권업종소분류명'}.issubset(header):
                        continue
                    code_col = header.index('상권업종소분류코드')
                    label_col = header.index('상권업종소분류명')
                    for cells in reader:
                        if len(cells) <= max(code_col, label_col):
                            continue
                        if cells[code_col] != 'S20902' and '셀프빨래방' not in cells[label_col].replace(' ', ''):
                            continue
                        store = dict(zip(header, cells))
                        addr = store.get('도로명주소', '')
                        street = road(addr)
                        name = store.get('상호명', '')
                        branch = store.get('지점명', '') or ''
                        names = {identity(name), identity(name + branch)}
                        candidates = {r['id']: r for n in names for r in by_name[n]}
                        candidates.update({r['id']: r for r in by_road.get(street, [])})
                        for r in candidates.values():
                            if cutoff >= r['date'][:10]:
                                continue
                            original = ' '.join(str(r.get(k) or '') for k in ('address', 'sourceAddress', 'qdbAddress', 'dbAddress'))
                            locality = {store.get(k) for k in ('시군구명', '법정동명', '행정동명')} - {'', None}
                            if not locality.intersection(original.split()):
                                continue
                            key = (cutoff, r['id'], store.get('상가업소번호'))
                            if key in seen:
                                continue
                            seen.add(key)
                            print(json.dumps(dict(date=cutoff, id=r['id'], month=r['month'], current=r['name'],
                                  currentAddress=r['address'], prior=(name + ' ' + branch).strip(), address=addr,
                                  floor=store.get('층정보'), unit=store.get('호정보'), shopId=store.get('상가업소번호'),
                                  sameName=identity(r['name']) in names, sameRoad=r in by_road.get(street, [])), ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', nargs='+')
    parser.add_argument('--from-month', default='2026-07')
    parser.add_argument('--through-month', default='2026-11')
    args = parser.parse_args(sys.argv[1:])
    main(args.paths, args.from_month, args.through_month)

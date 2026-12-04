"""개설 판정에는 매장 식별과 별도의 운영 이력 근거가 필요합니다."""
from __future__ import annotations

import re


def verified_new(record: dict) -> bool:
    return (
        record.get('roadviewVerified') is True
        and record.get('roadviewBeforeRegistrationHasLaundry') is False
        and bool(record.get('roadviewEvidenceUrl'))
        and bool(record.get('roadviewEvidenceDate'))
    )


def apply_owner_corrections(records: list[dict]) -> None:
    for record in records:
        name = re.sub(r'\s+', '', str(record.get('name') or ''))
        if name == '더런드리서산예천점':
            record.update(
                judgment='기존/양도매장', reviewRequired=False,
                reason='더런드리 담당자가 기존 운영 매장임을 확인 (2026-12-04)',
                evidenceType='사용자 확인',
                evidenceNote='사용자 확인: 서산예천점은 등록 이전부터 운영 중인 매장. 로드뷰 직접 검수 완료를 의미하지 않음.',
                adjudicationLocked=True,
            )

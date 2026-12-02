"""Wafer · DC Test 엔지니어용 Track A 커리큘럼 및 순환 심화 주제를 관리한다."""

from __future__ import annotations

from semi_study.models import CurriculumTopic

CORE_CURRICULUM: tuple[CurriculumTopic, ...] = (
    CurriculumTopic(
        lesson_number=2,
        stage="1단계 · SiC MOSFET ↔ Wafer DC",
        title="Gate Oxide 계면 트랩(D_it), V_th 불안정성 & Gate Oxide Screening",
        subtitle="SiC/SiO₂ 계면 물리부터 양산 Wafer 레벨 High-V_gs Screening 원리까지",
        focus_keywords=[
            "D_it",
            "V_th hysteresis",
            "BTI/HTGB",
            "NOA 질화처리",
            "Gate Oxide Screening",
        ],
        diagram_idea="SiC/SiO₂ 밴드 다이어그램과 계면 트랩(D_it) 전자 포획·방출 및 High-V_gs 외인성 결함 스크리닝 분포 도식",
    ),
    CurriculumTopic(
        lesson_number=3,
        stage="1단계 · SiC MOSFET ↔ Wafer DC",
        title="Wafer DC 측정 물리 — Kelvin(4-wire), 고전압 BV_dss & 초저전류 I_dss/I_gss",
        subtitle="Probe Card 접촉 저항, Guarding, Settling Time, 고전압 Arcing 제어 원리",
        focus_keywords=[
            "4-wire Kelvin",
            "R_contact",
            "Guarding",
            "Settling Time",
            "Arcing/Passivation",
        ],
        diagram_idea="2-wire vs 4-wire Kelvin 센싱 회로 비교 및 Triax Guarding으로 기생 누설전류를 차단하는 도식",
    ),
    CurriculumTopic(
        lesson_number=4,
        stage="2단계 · 신뢰성 · 동적 · 수율",
        title="Wafer DC 너머: KGD, Bipolar Degradation(BPD) & Dynamic(DPT)·UIS",
        subtitle="DC Pass 칩이 모듈·동적 구동에서 실패하는 이유와 KGD 스크리닝 전략",
        focus_keywords=[
            "KGD",
            "BPD",
            "Stacking Fault",
            "Double Pulse Test",
            "UIS",
            "Short-Circuit t_sc",
        ],
        diagram_idea="Body Diode 통전 시 BPD가 Stacking Fault로 성장하는 개념도와 DPT 스위칭 파형(V_ds/I_d 오버슈트) 도식",
    ),
    CurriculumTopic(
        lesson_number=5,
        stage="2단계 · 신뢰성 · 동적 · 수율",
        title="Wafer Map 패턴 해석 & 통계적 이상치 스크리닝 (PAT / DPAT / GDBN)",
        subtitle="Spec Pass 칩 중 잠재 불량(Outlier)을 통계적으로 걸러내는 차량용 테스트 기법",
        focus_keywords=[
            "PAT",
            "DPAT",
            "GDBN",
            "SBL",
            "Wafer Map Signature",
            "Automotive Zero Defect",
        ],
        diagram_idea="정규분포 상의 Spec Limit vs PAT/DPAT 6-Sigma 컷라인 비교 및 GDBN 인접 칩 스크리닝 맵 도식",
    ),
    CurriculumTopic(
        lesson_number=6,
        stage="3단계 · 메모리 & ATE 확장",
        title="SiC 파워 반도체 vs 메모리(DRAM · 3D NAND · HBM) 공정·소자 핵심 비교",
        subtitle="고내압 수직 파워 소자와 초미세 전하 저장 메모리의 구조·공정 패러다임 대비",
        focus_keywords=[
            "DRAM 1T1C",
            "3D NAND Charge Trap",
            "HARC 식각",
            "HBM TSV",
            "Hybrid Bonding",
        ],
        diagram_idea="SiC 수직 파워 셀 vs DRAM 1T1C vs 3D NAND 수직 채널 스택의 구조·전류·공정 핵심 대비 도식",
    ),
    CurriculumTopic(
        lesson_number=7,
        stage="3단계 · 메모리 & ATE 확장",
        title="메모리 Wafer Test(EDS/CP) & Power ATE vs Memory ATE 아키텍처",
        subtitle="March 패턴, Retention/Refresh, Redundancy Repair(eFuse)와 고속 Multi-site 테스터",
        focus_keywords=[
            "EDS",
            "ALPG",
            "March Algorithm",
            "Retention",
            "Redundancy Repair",
            "Multi-site",
        ],
        diagram_idea="Power DC ATE(고전압/대전류 SMU 중심) vs Memory ATE(ALPG 패턴·타이밍·병렬 핀 일렉트로닉스) 블록 비교도",
    ),
    CurriculumTopic(
        lesson_number=8,
        stage="4단계 · 심화 · 신뢰성 & 규격",
        title="차량용 SiC 신뢰성 규격 (AEC-Q101 / AQG-324) & 가속 스트레스 테스트",
        subtitle="HTRB, HTGB, H3TRB, Power Cycling의 열화 메커니즘과 Wafer Test 연계점",
        focus_keywords=["AEC-Q101", "AQG-324", "HTRB", "HTGB", "H3TRB", "Power Cycling"],
        diagram_idea="신뢰성 스트레스 항목별(전압/온도/습도/열사이클) 타겟 취약 영역(산화막/에지/와이어본드/솔더) 매핑 도식",
    ),
    CurriculumTopic(
        lesson_number=9,
        stage="4단계 · 심화 · 메모리 & 공정",
        title="DRAM 미세화 핵심 이슈 — RowHammer, Refresh(tRFC) & Cell Leakage",
        subtitle="미세화에 따른 인접 워드라인 간섭과 리텐션 열화를 EDS 테스트에서 검출하는 원리",
        focus_keywords=["RowHammer", "tRFC", "Variable Retention Time", "Cell Leakage", "ECC"],
        diagram_idea="Aggressor Wordline 반복 활성화로 Victim Cell 전하가 누설되는 RowHammer 메커니즘 도식",
    ),
    CurriculumTopic(
        lesson_number=10,
        stage="4단계 · 심화 · 패키징 & 테스트",
        title="HBM3E / HBM4 적층 공정(TSV · Hybrid Bonding) & KGD 스택 테스트",
        subtitle="적층 수율(Compound Yield)을 지키기 위한 Base Die / Core Die Wafer 테스트 전략",
        focus_keywords=["HBM4", "TSV", "Micro-bump", "Hybrid Bonding", "Compound Yield", "KGD"],
        diagram_idea="Base Logic Die 위 12단/16단 Core DRAM 적층 단면도와 단품 수율 대비 누적 적층 수율 그래프 도식",
    ),
    CurriculumTopic(
        lesson_number=11,
        stage="4단계 · 심화 · 양산 테스트 최적화",
        title="Test Time Reduction(TTR) & Multi-Site 병렬성 최적화 실무",
        subtitle="품질 손실 없이 테스트 비용을 줄이는 시퀀스 최적화, Settling 단축, Fail-Fast 전략",
        focus_keywords=[
            "TTR",
            "Parallel Test Efficiency",
            "Fail-Fast",
            "Settling Time",
            "Site-to-Site",
        ],
        diagram_idea="직렬 테스트 vs Multi-site 병렬 테스트 타임라인 비교 및 Fail-Fast 조기 Binning 흐름도",
    ),
    CurriculumTopic(
        lesson_number=12,
        stage="4단계 · 심화 · 양산 테스트 최적화",
        title="CP(Wafer) ↔ FT(Package) ↔ Bench 상관성(Correlation) 및 Guardband 설계",
        subtitle="측정 오차(GR&R), 온도·기생 저항 차이를 반영한 안전한 양산 테스트 리밋 설정",
        focus_keywords=["CP-FT Correlation", "Guardband", "GR&R", "Overkill", "Underkill/Escape"],
        diagram_idea="Datasheet Spec Limit 안쪽에 Test Guardband를 두어 Overkill과 Escape(Underkill)를 균형 잡는 분포 도식",
    ),
)

_EXTENDED_THEMES: tuple[tuple[str, str, str, list[str], str], ...] = (
    (
        "5단계 · 심화 시리즈 · SiC 소자",
        "SiC MOSFET Short-Circuit(단락 내량) 물리와 R_ds(on) 트레이드오프",
        "포화 전류(I_sat) 억제와 열 폭주(Thermal Runaway) 지연 설계 포인트",
        ["Short-Circuit", "t_sc", "Saturation Current", "JFET Pinch-off", "Thermal Runaway"],
        "단락 시 V_ds·I_d·접합온도(T_j) 상승 파형과 게이트-소스 누설 발생 시점 도식",
    ),
    (
        "5단계 · 심화 시리즈 · 테스트 실무",
        "Probe Card 기술 비교 — Cantilever vs Vertical(Cobra) vs MEMS",
        "고전류 SiC 패드 손상 억제와 초미세 메모리 피치 대응 프로브 카드 구조",
        ["Cantilever", "Vertical Probe", "MEMS Probe", "CRES", "Overdrive"],
        "Cantilever vs Vertical vs MEMS 프로브 니들 구조·전류용량·피치 비교 도식",
    ),
    (
        "5단계 · 심화 시리즈 · 메모리",
        "3D NAND 적층 심화 — ONO Stack, Cell-to-Cell Interference & Read Disturb",
        "수백 단 HARC 채널에서 발생하는 문턱전압 분포 퍼짐과 테스트 검증 방법",
        ["3D NAND", "Charge Trap", "TLC/QLC V_th 분포", "Read Disturb", "Program Verify"],
        "TLC 8개 상태의 V_th 분포와 Read Disturb로 마진이 좁아지는 현상 도식",
    ),
)


def get_next_topic(existing_lesson_numbers: set[int]) -> CurriculumTopic:
    """아직 생성되지 않은 다음 학습 주제를 반환한다.

    기본 커리큘럼(2~12강)을 모두 마치면 13강 이후 심화 주제를 순환 생성한다.

    Args:
        existing_lesson_numbers: 이미 카탈로그에 존재하는 강좌 번호 집합.

    Returns:
        다음으로 생성할 CurriculumTopic 객체.
    """
    for topic in CORE_CURRICULUM:
        if topic.lesson_number not in existing_lesson_numbers:
            return topic

    next_number = max(existing_lesson_numbers, default=1) + 1
    theme_idx = (next_number - 13) % len(_EXTENDED_THEMES)
    stage, title, subtitle, keywords, diagram_idea = _EXTENDED_THEMES[theme_idx]
    return CurriculumTopic(
        lesson_number=next_number,
        stage=stage,
        title=f"{title} (#{next_number})",
        subtitle=subtitle,
        focus_keywords=keywords,
        diagram_idea=diagram_idea,
    )


def get_topic_by_number(lesson_number: int) -> CurriculumTopic:
    """특정 강좌 번호에 해당하는 주제를 반환한다.

    Args:
        lesson_number: 조회할 강좌 번호 (2 이상).

    Returns:
        해당 강좌 번호의 CurriculumTopic 객체.

    Raises:
        ValueError: 강좌 번호가 2 미만인 경우.
    """
    if lesson_number < 2:
        raise ValueError("동적 생성 강좌 번호는 2 이상이어야 합니다.")

    for topic in CORE_CURRICULUM:
        if topic.lesson_number == lesson_number:
            return topic

    theme_idx = (lesson_number - 13) % len(_EXTENDED_THEMES)
    stage, title, subtitle, keywords, diagram_idea = _EXTENDED_THEMES[theme_idx]
    return CurriculumTopic(
        lesson_number=lesson_number,
        stage=stage,
        title=f"{title} (#{lesson_number})",
        subtitle=subtitle,
        focus_keywords=keywords,
        diagram_idea=diagram_idea,
    )

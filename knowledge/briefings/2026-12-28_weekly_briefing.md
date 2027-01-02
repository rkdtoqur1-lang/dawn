# 주간 반도체·SiC·메모리 논문 브리핑 (2026-W53)

- **발행일:** 2026-12-28 (KST)
- **수집 범위:** 최근 7일 arXiv (`cond-mat.mtrl-sci`, `physics.app-ph`, `eess.SY`, `cs.AR`/`cs.ET` 메모리·테스트 키워드)
- **검토 후보:** 1편 중 핵심 1편 선별

## 금주의 핵심 총평

> 금주에는 SiC CMOS 공정에서 발생하는 비이상적 효과(계면 트랩, 고정 산화물 전하 등)를 표면 전위 기반으로 모델링하여 C-V 특성을 분석한 연구가 주목받았습니다. 이는 파운드리 공정 최적화 및 Wafer DC/C-V 테스트 결과 해석에 직접적인 실무 가치를 제공합니다.

---

## 1. [SiC · Power] SiC CMOS 공정을 위한 비이상적 효과를 고려한 표면 전위 기반 MOS 커패시터 모델링

- **원문 제목:** Surface-Potential-Based Modeling of MOS Capacitors Including Non-Ideal Effects for SiC CMOS Processes
- **arXiv ID:** `arXiv:2612.41289` · **발행일:** 2026-12-24
- **키워드:** `SiC`, `MOSCAP`, `Interface Trap`, `Surface Potential`, `C-V Characterization`
- **링크:** [초록 원문](https://arxiv.org/abs/2612.41289v1) · [PDF 다운로드](https://arxiv.org/pdf/2612.41289v1)

- [문제/배경] 실리콘 기반 MOSCAP 모델과 달리 SiC 기반 소자는 공정 상의 한계와 재료 특성으로 인해 비이상적 거동을 보이나 기존 모델은 이를 충분히 반영하지 못함.
- [공정→물성] 산화막 공정 및 계면 결함으로 인해 인터페이스 트랩 밀도(Dit), 고정 산화물 전하, 소수 캐리어 생성 수명이 소자의 물리적 거동에 직접적인 영향을 미침.
- [테스트/신뢰성 영향] 이러한 비이상성은 Wafer DC C-V 측정 시 주파수 및 전압에 따른 커패시턴스 이상 징후와 단말 임피던스 변화로 직결됨.
- [핵심 수치/결과] 비이상적 효과들을 통합한 표면 전위 기반 분석 모델을 개발하였으며, 시각화 툴을 통해 C-V 특성 곡선 왜곡 현상을 정량적으로 분석함.
- [엔지니어 시사점] SiC 파운드리 공정 모니터링 및 ATE/DC 테스트에서 발생하는 C-V 왜곡 원인을 진단하고 소자 설계를 최적화하는 데 실무적으로 활용 가능함.

---

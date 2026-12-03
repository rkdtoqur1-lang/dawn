# Notion 통합 허브 설정 가이드 (논문 · 채용 · 주식 · AI 팁 & 영어)

지금 저장소에 구축된 **4가지 Notion 자동화**를 **Notion 데이터베이스 1개**에 모두 모아 보는 설정 방법입니다.  
(원한다면 항목별로 다른 Notion 데이터베이스 ID를 연결할 수도 있습니다.)

---

## 자동화 전체 스케줄 (KST 기준)

| 자동화 항목 | 실행 주기 (KST) | 워크플로우 파일 | Notion `유형` 라벨 |
| :--- | :--- | :--- | :--- |
| **1. 주간 반도체·SiC·메모리 논문 브리핑** | 매주 월요일 06:07 | `.github/workflows/weekly-paper-briefing.yml` | `주간 논문` |
| **2. 맞춤 채용 공고 필터링** | 매일 06:14 | `.github/workflows/job-radar.yml` | `맞춤 채용` |
| **3. 미국·한국 주식 모닝 요약** | 평일(월~금) 06:18 | `.github/workflows/daily-market-briefing.yml` | `주식 모닝` |
| **4. 매일 Antigravity 팁 & 영어 스피킹** | 매일 06:11 | `.github/workflows/daily-coach.yml` | `AI 팁 & 영어` |

*(기존 평일 아침 시각 강좌 `.github/workflows/daily-lesson.yml`은 06:03 / 백업 06:23 KST에 실행됩니다.)*

---

## 1단계: Notion Integration 생성

1. [Notion Integrations](https://www.notion.so/profile/integrations) 접속 → **새 API 통합(New integration)** 생성
2. 이름 입력(예: `semi-study-hub`) → 워크스페이스 선택 → 저장
3. **프라이빗 API 통합 시크릿(Internal Integration Secret)** 복사 → 이것이 `NOTION_TOKEN` 입니다.

---

## 2단계: Notion 데이터베이스 1개 만들기

1. Notion에 새 페이지 생성 → `/데이터베이스 - 전체 페이지` (또는 인라인 표) 추가
2. **우측 상단 `···` → `연결(Connections)` → 방금 만든 Integration(`semi-study-hub`) 추가** *(빠뜨리면 404 오류가 납니다)*
3. 컬럼(속성) 구성:
   * **제목 컬럼**: 기본 `이름` 또는 `Name` 그대로 두어도 자동 인식됩니다.
   * **선택 권장 컬럼** (추가해 두면 필터·정렬이 훨씬 편해집니다):
     * `날짜` (유형: **날짜 / Date**)
     * `유형` (유형: **선택 / Select**) → 보기 탭을 `유형별(주간 논문 / 맞춤 채용 / 주식 모닝 / AI 팁 & 영어)`로 4개 만들어 두면 대시보드처럼 쓸 수 있습니다!
     * `태그` (유형: **다중 선택 / Multi-select**)
     * `링크` (유형: **URL**)
4. 데이터베이스 페이지 링크 복사 → URL 그대로 또는 32자리 ID 부분이 `NOTION_DATABASE_ID` 입니다.

---

## 3단계: GitHub Secrets & Variables 등록

GitHub 저장소 → **Settings → Secrets and variables → Actions** 에서 등록합니다.

### 필수 Secrets (4개 + 기존 `GEMINI_API_KEY`)
| 이름 | 설명 |
| --- | --- |
| `GEMINI_API_KEY` | 기존 등록된 Gemini API 키 |
| `NOTION_TOKEN` | 1단계에서 복사한 Notion Integration Secret |
| `NOTION_DATABASE_ID` | 2단계에서 복사한 Notion 데이터베이스 URL 또는 32자리 ID |

### 선택 Secrets / Variables (필요할 때만 추가)
| 위치 | 이름 | 용도 |
| --- | --- | --- |
| Secret | `NOTION_JOBS_DATABASE_ID` | 채용 공고만 별도 비공개 Notion DB에 모으고 싶을 때 |
| Secret | `NOTION_STOCKS_DATABASE_ID` | 주식 요약만 별도 Notion DB로 분리하고 싶을 때 |
| Secret | `NOTION_DAILY_DATABASE_ID` | AI 팁/영어만 별도 Notion DB로 분리하고 싶을 때 |
| Secret | `JOB_TARGETS_JSON` | 맞춤 채용 소스 목록(Greenhouse/Lever/Workday/RSS) 커스텀 JSON |
| Variable | `JOB_PROFILE_PROMPT` | 채용 필터링에 쓸 내 희망 직무·경력 조건 커스텀 텍스트 |
| Variable | `MARKET_WATCHLIST_JSON` | 주식 모닝 요약 관심 종목 커스텀 JSON |

> **중요 보안 주의**: 저장소가 **Public**이라면 개인 이력서, 비공개 지원 회사 리스트 등을 리포지토리에 커밋하지 말고 반드시 **GitHub Secrets** 또는 `.gitignore` 처리된 `config/*.local.json`에만 보관하세요.

---

## 4단계: PR 권한 허용 (주간 논문 초안 PR용)

GitHub 저장소 → **Settings → Actions → General → Workflow permissions**:
* **Read and write permissions** 선택
* **Allow GitHub Actions to create and approve pull requests** 체크 → Save

이제 GitHub **Actions** 탭에서 각 워크플로우를 **`Run workflow`**로 바로 수동 테스트해 보실 수 있습니다.

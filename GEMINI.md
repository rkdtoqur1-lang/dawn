# Project Rules (GEMINI.md)

## 1. 기술 스택 및 환경
- **Language:** Python 3.12+
- **Package Manager:** uv (`pip` 대신 `uv add`, `uv run` 사용)
- **Lint & Format:** ruff
- **Type Check:** mypy (또는 pyright)
- **Test:** pytest

## 2. 디렉토리 구조 (권장)
- `src/`: 핵심 비즈니스 로직 및 애플리케이션 코드
- `tests/`: `pytest` 기반 단위 및 통합 테스트 코드
- `scripts/`: 일회성 실행 스크립트 및 유틸리티

## 3. 코딩 컨벤션
- 모든 함수의 매개변수와 반환값에 Type Hint를 명시한다. (`Any` 사용 최소화)
- 변수·함수명은 `snake_case`, 클래스명은 `PascalCase`, 상수는 `UPPER_SNAKE_CASE`를 따른다.
- 주석과 Docstring(Google 스타일), 커밋 메시지는 한국어로 작성한다.
- 외부 API 호출이나 파일 I/O에는 반드시 예외 처리와 명확한 에러 로그를 남긴다.
- 데이터 구조가 복잡하면 딕셔너리(`dict`) 대신 `dataclass` 또는 `Pydantic` 모델을 사용한다.

## 4. 절대 금지 사항 (Constraints)
- 사용자 승인 없이 새로운 외부 패키지를 설치하지 않는다.
- `.env` 파일이나 민감한 API 키, 비밀번호를 코드에 하드코딩하지 않는다.
- 요청하지 않은 기존 모듈의 대규모 리팩토링이나 파일 구조 변경을 하지 않는다.

## 5. 작업 완료 전 필수 검증 (Verification)
코드를 수정한 뒤에는 반드시 아래 명령어를 순서대로 실행해 오류가 없음을 확인한 후 보고한다.
1. 포맷 및 린트 검사: `uv run ruff check .`
2. 타입 체크: `uv run mypy .`
3. 테스트 실행: `uv run pytest`
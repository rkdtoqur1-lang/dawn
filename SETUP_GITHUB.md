# 평일 아침 7시 자동 강좌 생성 + GitHub Pages 배포 + 이메일 알림 가이드

PC가 꺼져 있어도 **매주 월~금 오전 7:00(KST)**에 다음 작업이 클라우드에서 자동으로 돌아갑니다.
1. Gemini API가 다음 반도체·테스트 시각 강좌(SVG 도식 + 비교표 + 실무 진단 + 퀴즈) 생성
2. GitHub Pages 웹사이트 자동 배포
3. **`rkdtoqur123@naver.com`** 으로 새 강좌 요약 + 바로가기 링크(`?lesson=N`) 자동 발송

---

## 1. GitHub 저장소 생성 및 푸시 (최초 1회)

1. [GitHub](https://github.com/new)에서 새 **Public** 저장소 생성 (예: `semi-study-hub`)
2. 로컬 작업 폴더(`c:\antigrivity`)에서 아래 명령어로 코드 푸시:

```powershell
git init -b main
git add .
git commit -m "feat: 반도체 시각 학습 허브 및 평일 아침 자동화 파이프라인"
git remote add origin https://github.com/<내-GitHub-아이디>/<저장소명>.git
git push -u origin main
```

---

## 2. GitHub Secrets 4개 등록

> API 키와 앱 비밀번호는 절대 코드나 `.env` 파일로 커밋하지 마세요.

GitHub 저장소 → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**에서 아래 4개를 등록합니다.

| Secret 이름 | 입력할 값 | 발급 방법 |
| --- | --- | --- |
| `GEMINI_API_KEY` | Gemini API 키 | [Google AI Studio](https://aistudio.google.com/)에서 발급 |
| `SMTP_USERNAME` | `rkdtoqur1@gmail.com` | 발송용 Gmail 주소 |
| `SMTP_APP_PASSWORD` | Gmail 16자리 앱 비밀번호 | [Google 계정 보안 → 2단계 인증 → 앱 비밀번호](https://myaccount.google.com/apppasswords)에서 생성 |
| `MAIL_TO` | `rkdtoqur123@naver.com` | 매일 아침 메일을 받을 주소 |

---

## 3. GitHub Pages 활성화

1. GitHub 저장소 → **Settings** → **Pages**
2. **Build and deployment → Source**를 **`GitHub Actions`**로 선택

---

## 4. 지금 바로 2강 테스트 실행하기

1. GitHub 저장소 상단 **Actions** 탭 → **`Daily Semi & Test Visual Lesson`** 클릭
2. 오른쪽 **`Run workflow`** → **`Run workflow`** 클릭
3. 약 1~2분 뒤:
   - `https://<내-GitHub-아이디>.github.io/<저장소명>/` 에 **2강**이 자동 추가되고,
   - `rkdtoqur123@naver.com`으로 **2강 요약 + 바로가기 버튼 메일**이 도착합니다!

이후부터는 **매주 월~금 오전 7:00(KST)**마다 자동으로 다음 강좌가 생성·배포·발송됩니다.

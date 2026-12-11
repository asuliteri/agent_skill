# Ground Rules (`agent_skill`)

이 저장소는 AI 에이전트 스킬(`SKILL.md` 및 관련 스크립트/리소스)을 관리하기 위한 공간입니다.  
이 저장소에서 작업하는 모든 사람과 에이전트는 아래 규칙을 반드시 준수해야 합니다.

---

## 1. 디렉토리 구조

프로젝트 HOME(저장소 루트) 아래 구조는 다음과 같이 유지합니다.

```text
.
├── AGENTS.md          # 저장소 Ground Rules
├── .gitignore         # 스킬 외 모든 파일 제외 규칙
├── AutoYoutube/       # AutoYoutube 관련 스킬 모음
├── VideoCut/          # VideoCut 관련 스킬 모음
└── build/             # 스킬 실행 결과물 저장 폴더 (Git 제외)
```

- 각 스킬은 해당 카테고리 디렉토리(`./AutoYoutube/`, `./VideoCut/`) 하위에 독립 폴더로 구성합니다.
  - 예: `./AutoYoutube/<스킬명>/SKILL.md`, `./AutoYoutube/<스킬명>/scripts/...`
- 새로운 최상위 스킬 카테고리를 추가할 경우 `AGENTS.md`와 `.gitignore`를 함께 업데이트합니다.

---

## 2. 산출물(Output) 규칙

- **모든 스킬 실행 결과물은 반드시 프로젝트 HOME(Git 저장소 루트) 아래 `./build/` 폴더 안에 생성해야 합니다.**
  - 하위 폴더(`AutoYoutube/`, `VideoCut/`)를 단독 프로젝트로 열었을 때에도 해당 폴더 내부가 아닌 **상위 저장소 루트의 `../build/`**를 사용합니다.
  - 대상: 최종 결과물(영상, 이미지, 오디오, 자막, 문서 등), 중간 산출물, 임시 파일, 실행 로그 일체
  - 권장 경로 규칙: `./build/<카테고리 또는 스킬명>/<작업명 또는 날짜>/`
- **산출물은 어떠한 경우에도 Git에 커밋(`commit`)하거나 푸시(`push`)해서는 안 됩니다.**
- 스킬 디렉토리(`./AutoYoutube/`, `./VideoCut/`) 내부나 프로젝트 루트 직하에 결과물을 생성하지 않습니다.
- 스킬 작성 및 스크립트 구현 시 기본 출력 경로(output path)는 프로젝트 HOME의 `./build/` 하위를 가리키도록 설계합니다.

---

## 3. Git 관리 규칙 (Exclude 정책)

- **스킬을 제외한 모든 파일과 디렉토리는 Git에서 제외(`exclude`)하며, 산출물은 절대 커밋하지 않습니다.**
- `.gitignore`는 **Allowlist 방식**으로 운영합니다:
  - **추적 대상**: `./AutoYoutube/`, `./VideoCut/`, `.gitignore`, `AGENTS.md`
  - **제외 대상**: `./build/` 및 모든 산출물을 포함한 그 외 모든 파일과 디렉토리
- 커밋 전 `git status`로 산출물이나 임시 파일이 스테이징되지 않았는지 반드시 확인합니다.
- 스킬 디렉토리 내부라도 아래 항목은 절대 커밋하지 않습니다:
  - 생성된 미디어/산출물 파일(`*.mp4`, `*.mov`, `*.mkv`, `*.avi`, `*.webm`, `*.mp3`, `*.wav`, `*.m4a`, `*.srt`, `*.ass`, `*.vtt`, `output/`, `outputs/`, `build/`)
  - Python 캐시(`__pycache__/`, `*.pyc`)
  - 환경 변수 및 비밀 키(`.env`, `.env.*`)
  - OS 메타데이터(`.DS_Store`, `Thumbs.db`)
  - 임시 파일 및 로그(`*.tmp`, `*.log`)

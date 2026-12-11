---
name: TOP5
description: >-
  임의의 주제(예: 연예인 재산 순위, 세계 부자, 자동차, 여행지, 스포츠·역사 랭킹 등)의 TOP 5를 조사하고,
  Wikimedia Commons 자유 라이선스(CC) 인물·실사 이미지 또는 AI 생성 이미지, 듣기 편한 한국어 TTS 내레이션,
  자막, 1위 예고 블러 티저, 1초 간격 "뚜뚜뚜" 카운트다운, 저작권 없는 BGM을 결합한 30~45초(최대 45초)
  세로형(1080x1920) YouTube 쇼츠 영상과 고클릭률 세로형 썸네일(1080x1920)을 자동 제작합니다.
  사용자가 "/TOP5 <주제>" 또는 특정 주제의 TOP 5 쇼츠 영상 제작을 요청할 때 사용하세요.
---

# 범용 TOP 5 YouTube 쇼츠 자동 제작 스킬 (`/TOP5`)

사용자가 요청한 **모든 주제의 TOP 5 랭킹**을 최신 자료로 조사하고, 듣기 편한 말 속도의 **30~45초(최대 45초) 세로형 YouTube 쇼츠 영상(`.mp4`)**, **세로형 YouTube 쇼츠 썸네일(`1080x1920`, `_thumbnail.jpg`)**, 그리고 **유튜브 설명란용 출처·면책 문구**를 자동 제작하는 워크플로우입니다.

---

## 사전 요구사항
- Python 3.10+, `ffmpeg`, `ffprobe`
- Python 패키지: `edge-tts`, `pillow`, `numpy`
  - 미설치 시: `python -m pip install -q edge-tts pillow numpy`
- 한글 폰트: `C:\Windows\Fonts\malgunbd.ttf` / `malgun.ttf`

---

## 실행 절차

### 1단계: 주제별 TOP 5 데이터 조사
`search_web` 등으로 최신 신뢰 자료를 조사하여 **5위 → 1위** 데이터를 정리합니다.
- **추출 항목 (각 순위별):**
  - `name`: 항목명 (인물명, 국가, 제품명 등)
  - `role`: 짧은 부제/설명 (예: `배우 · 부동산 재테크 여왕`)
  - `value`: 핵심 강조 수치/지표 (예: `약 1,200억 원`)
  - `summary`: 한 줄 근거/특징 요약
  - `tts`: 자연스러운 한국어 구어체 내레이션 (영문 약어는 발음용 한글로 표기, 예: `YG` → `와이지`)
  - `subtitle`: 1줄 요약 자막
- 재산·연봉 등 비공개 추정치가 포함된 주제라면 반드시 `source_text`에 추정치 면책 문구를 넣고, 비방·단정 표현은 피합니다.

### 2단계: 저작권 안전한 이미지 6장 확보 (인트로 1장 + 5위~1위 5장)
주제 성격에 따라 아래 두 가지 방식 중 적합한 방식을 선택합니다.

1. **인물·실존 대상 주제 (권장: Wikimedia Commons CC 사진 + `portrait_mode: true`)**
   - 언론사 보도사진·방송 캡처 무단 사용을 금지합니다.
   - Wikipedia API(`prop=pageimages`)로 대상 문서의 공식 대표 파일명을 조회한 뒤, Wikimedia Commons API(`prop=imageinfo&iiprop=url|size|mime|extmetadata`)로 **CC / Public Domain 라이선스 사진**을 다운로드하고 `저작자 · 라이선스 · 파일 URL`을 함께 기록합니다.
   - `portrait_mode: true`를 켜면 블러 배경 위에 **상단 라운드 액자 프레임**(얼굴 상단 가중 크롭)으로 선명하게 배치되어 정보 카드에 얼굴이 가리지 않으며, 사진 하단에 CC 크레딧이 자동 표기됩니다.
   - 인트로 배경 1장은 `image-generator`(9:16 세로 실사, 텍스트·워터마크 없음) 또는 Wikimedia Commons 고해상도 풍경 사진으로 준비합니다.
2. **부동산·장소·사물·일반 개념 주제 (`portrait_mode: false`)**
   - **실제 대상(아파트 단지·지역·건물·명소 등)은 AI 생성보다 저작권 없는 실제 사진 확보를 최우선**으로 합니다. (언론사·포털·블로그 사진 무단 사용 금지)
   - 1순위: **Wikimedia Commons**(`Public domain`, `CC0`, `CC BY`, `CC BY-SA`, `KOGL Type 1`)에서 실제 단지명·지역명·대상명으로 고해상도 실사 사진을 검색·다운로드하고 `저작자 · 라이선스 · URL`을 기록합니다.
   - 2순위: 같은 지역/카테고리의 저작권 프리 실사 사진(Wikimedia Commons, Unsplash/Pexels 등).
   - 3순위(최후 수단): 적합한 자유 라이선스 실사 사진이 전혀 없는 경우에만 `image-generator`를 사용합니다.
   - 내려받은 사진은 렌더링 전 `read_file`로 직접 확인하여 실제 대상·전경 사진인지(지도·표지판·문서·워터마크 제외) 검증합니다.

### 3단계: JSON 설정 파일 작성 및 영상 렌더링
아래 형식의 JSON 설정 파일(예: `shorts_<topic>_config.json`)을 작성한 뒤 [make_top5_shorts.py](./scripts/make_top5_shorts.py)를 실행합니다.

```json
{
  "header_title": "대한민국 연예인 재산 순위 TOP 5",
  "intro_tag": "2026 연예계 초부호 랭킹",
  "intro_lines": ["대한민국 연예인", "재산 순위"],
  "intro_subtitle": "대한민국 연예인 재산 순위 TOP 5!",
  "intro_tts": "대한민국 연예인 재산 순위 탑 파이브!",
  "source_text": "※ 주식·부동산 등 공개 자료 기반 추정치 (2026.12 기준)",
  "metric_label": "추정 재산",
  "teaser_badge": "압도적 1위",
  "teaser_headline": "약 3조 5,000억 원",
  "teaser_subheadline": "유일한 조 단위 자산가!",
  "teaser_sub1": "1위는 무려 약 3조 5,000억 원대! 압도적 1위는 누구일까요?",
  "teaser_sub2": "화면을 두 번 누르면 정답을 공개합니다!",
  "teaser_tts": "1위는 무려 3조 5,000억 원대! 압도적 1위의 주인공은 누구일까요? 화면을 두 번 누르면 정답을 공개합니다!",
  "voice": "ko-KR-SunHiNeural",
  "rate": "+15%",
  "output_video": "c:\\Git\\AutoYoutube\\top5_shorts.mp4",
  "work_dir": "c:\\Git\\AutoYoutube\\assets\\top5_topic",
  "intro_image": "c:\\Git\\AutoYoutube\\assets\\top5_topic\\intro.jpg",
  "items": [
    {
      "rank": 5,
      "name": "항목명",
      "role": "짧은 부제",
      "value": "핵심 수치",
      "summary": "한 줄 핵심 요약",
      "tts": "5위 항목명, 핵심 수치! 한 줄 설명이에요.",
      "subtitle": "5위 항목명 · 핵심 수치!",
      "image": "c:\\Git\\AutoYoutube\\assets\\top5_topic\\rank5.jpg",
      "portrait_mode": true,
      "credit": "사진: Wikimedia Commons (CC BY 4.0)"
    }
  ]
}
```
> `items` 배열은 반드시 **5위, 4위, 3위, 2위, 1위 순서**로 5개 항목을 넣습니다.

실행 명령:
```powershell
python .agents/skills/TOP5/scripts/make_top5_shorts.py --config shorts_<topic>_config.json
```
- 썸네일만 빠르게 단독 생성·재생성할 때:
```powershell
python .agents/skills/TOP5/scripts/make_top5_shorts.py --config shorts_<topic>_config.json --thumbnail-only
```
- 기본 썸네일 출력 경로는 `<output_video 파일명>_thumbnail.jpg`이며, JSON에 `"output_thumbnail"`을 지정해 원하는 경로로 변경할 수 있습니다.

### 4단계: 30~45초 구성 및 썸네일 (자동 생성)
`make_top5_shorts.py`가 아래 구조로 듣기 편한 속도(`rate: "+15%"`, 강제 배속 최소화, 최대 45초)의 1080×1920 영상과 세로형 썸네일을 자동 생성합니다.
- **인트로**: 주제 타이틀 + 상단 강조 태그 + 인트로 내레이션
- **5위~2위**: 순위별 카드 + (인물 모드 시) 상단 라운드 인물 액자 + 자막
- **1위 예고 티저**: 1위 이미지 블러 처리 + `?` 카드 + `"화면을 두 번 누르면 정답을 공개합니다!"`
- **카운트다운 (3초)**: `"뚜- 뚜- 뚜-"` 효과음이 **정확히 1초 간격**으로 울리며 `3 · 2 · 1` 표시
- **1위 정답 공개**: 화이트 플래시 + 차임 효과음 + 선명한 1위 카드 공개
- **BGM**: 자체 합성 저작권 프리 배경음악 자동 믹싱
- **YouTube 쇼츠 썸네일 (`1080×1920`)**: 순위 스포일러 없이 **영상의 첫 타이틀(인트로) 화면** 그대로 선명하게 저장 (`intro_image` + 상단 강조 태그 + 주제 타이틀 + `TOP 5` + 자막 바)

### 5단계: 결과 검증 및 업로드 출처 제공
1. `ffprobe`로 출력 영상이 `1080x1920`, `30fps`, `30~45초`(최대 45초 이하), `h264 + aac`인지 확인합니다.
2. 스크립트가 자동 생성한 `<work_dir>/preview_strip.jpg`와 `<output_video>_thumbnail.jpg`를 `read_file`로 열어 한글 폰트 깨짐, 텍스트 겹침, 인물·대상 잘림 여부를 시각적으로 검증합니다.
3. 완성된 MP4 파일·썸네일·미리보기 이미지 링크와 함께, Wikimedia Commons 사진을 사용한 경우 **유튜브 설명란에 바로 복사해 넣을 수 있는 CC 출처·면책 문구**를 사용자에게 제공합니다.

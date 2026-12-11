---
name: 직업
description: >-
  특정 직업·창업·자영업·커리어의 현실(예: 편의점 창업, 치킨집, 카페 사장, 배달 라이더, 공인중개사, 택시기사 등)을
  실제 통계·법령·사례 기반으로 조사하여, 16:9 가로형 2D 웹툰/애니메이션풍 일러스트(캐릭터 일관성 유지),
  차분한 다큐 톤 한국어 TTS 내레이션, 하단 자막, 챕터 타이틀 카드, 부드러운 디졸브 전환,
  저작권 없는 잔잔한 피아노 BGM을 결합한 YouTube 롱폼 스토리텔링 영상(1920x1080)과
  고클릭률 가로형 썸네일(1920x1080), 유튜브 설명란 챕터 타임라인·출처 문구를 자동 제작합니다.
  사용자가 "/직업 <직업 또는 창업 주제>" 또는 특정 직업·창업 현실 스토리텔링 다큐 영상 제작을 요청할 때 사용하세요.
---

# 직업·창업 현실 스토리텔링 다큐 YouTube 자동 제작 스킬 (`/직업`)

사용자가 요청한 **특정 직업·창업·자영업의 현실**을 실제 통계·법령·사례로 조사한 뒤, 가상의 인물 서사로 재구성하여 **16:9 가로형(1920x1080) 2D 일러스트 스토리텔링 다큐 영상(`.mp4`)**, **고클릭률 가로형 썸네일(`_thumbnail.jpg`)**, **유튜브 CC용 자막(`.srt`)**, 그리고 **자동 계산된 챕터 타임라인·출처/면책 문구(`_youtube_meta.txt`)**를 자동 제작하는 워크플로우입니다.

---

## 사전 요구사항
- Python 3.10+, `ffmpeg` (`libass`, `xfade`, `h264_nvenc` 지원), `ffprobe`
- 기본 로컬 GPU/CPU 패키지: `torch`(CUDA 빌드), `qwen-tts`, `soundfile`, `supertonic`, `opencv-python`, `pillow`, `numpy`
  - GTX 1070 등 Pascal(`sm_61`) GPU 기준: `python -m pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124`
  - TTS 및 영상 패키지: `python -m pip install -q qwen-tts soundfile supertonic opencv-python pillow numpy`
- **선택 클라우드 TTS**:
  - `gemini`: 환경변수 `GEMINI_API_KEY` (Google AI Studio 무료 티어 가능)
  - `elevenlabs`: 환경변수 `ELEVENLABS_API_KEY`
- 한글 폰트: `C:\Windows\Fonts\malgunbd.ttf` / `malgun.ttf`

---

## 실행 절차

### 1단계: 실제 통계·법령·사례 리서치
`search_web`을 사용해 해당 직업·창업의 최신 현실 데이터를 조사합니다.
- **필수 조사 항목:**
  1. **초기 비용·진입 장벽**: 창업 비용, 보증금·권리금, 자격증/교육 기간 등
  2. **매출 및 순수익 구조**: 평균 월매출, 원가율, 임대료, 인건비, 로열티/수수료, 공과금(전기세·관리비 등)을 반영한 실제 손익 계산
  3. **현장의 현실적 고충**: 근무 시간(심야·주말), 폐업률, 중도 해지 위약금, 관련 법령(공정거래위원회 가맹사업법, 근로기준법 등)
  4. **공신력 있는 출처 기록**: 통계청, 공정거래위원회, 국세청, 중소벤처기업부, 고용노동부, 언론 기획 보도 등 기관명과 기준 연도 기록
- 특정 실존 기업·브랜드·개인을 비방하거나 단정하지 않으며, 모든 수치는 공개 통계·사례 기반으로 서술합니다.

### 2단계: 현실적인 가상 인물 설정 및 챕터별 대본 기획
조사한 팩트를 바탕으로 시청자가 몰입할 수 있는 **가상의 주인공(1~2명)**과 **챕터 구조**를 설계합니다.
- **인물 작명 규칙 (필수)**:
  - `철수`, `영희`, `민수`, `지영`, `홍길동` 같은 인위적·교과서적 이름은 **절대 금지**합니다.
  - 주인공의 연령대(예: 50~60대, 30~40대)에 실제로 흔하고 자연스러운 한국인 성+이름을 부여합니다 (예: 50~60대 부부 → `김정만·박미경`, `이성호·최은숙`, `정현철·강선희`, `최병호·김혜숙` 등).
- **분량 모드 선택 (기본값: 10분 이상 롱폼 필수)**
  - **기본 표준 롱폼 (10~15분, 기본값 — 최소 10분 이상)**: 프롤로그 + 5장 + 에필로그, 일러스트 28~38장, 대본 약 120~170문장 (씬당 4~6문장, 20~28초)
  - **풀 다큐 (15~20분)**: 프롤로그 + 6장 + 에필로그, 일러스트 40~55장, 대본 약 180~230문장
  - **단편/샘플 (3~5분)**: 사용자가 명시적으로 "짧게/샘플로" 요청한 경우에만 사용
- **금액·숫자 계산 화면 시각화 필수 (`calc_overlay`)**:
  - 초기 투자비 합산, 월매출→순수익 손익계산, 고정비·폐기율·리뉴얼 누적 비용 등 **금액이나 비율을 계산·설명하는 구간에는 반드시 `"calc_overlay"`를 넣어 화면 위에서 항목별로 순차 공개**하며 설명합니다.
  - 최소 2~3개 이상의 핵심 씬에 계산 보드(예: `초기 창업비용 계산서`, `월 손익계산서`, `연간/5년 누적 비용`)를 배치해 시청자가 숫자를 눈으로 직관적으로 따라올 수 있게 합니다.
  - 계산 보드는 화면 우측(또는 중앙 상단) 반투명 다크 카드에 렌더링되며, 하단 자막 영역과 절대 겹치지 않도록 자동 배치됩니다.
- **스토리 구성 원칙:**
  - **프롤로그 (후킹)**: 통념과 현실의 괴리를 보여주는 결정적 장면/숫자로 시작 (예: *"치킨집보다 낫다더니… 1년 뒤 손에 쥔 통장 잔고는…"*)
  - **본문 챕터 (1장~N장)**: 시간 흐름(준비 → 오픈/첫 달 → 위기/성수기·비수기 → 현실 자각/결정)에 따라 실제 통계·손익·법령을 인물 에피소드와 자연스럽게 결합
  - **에필로그**: 1년의 결론, 현실적 조언, 여운 있는 마무리
- **대본·자막 작성 규칙:**
  - 각 씬(`scene`)은 **일러스트 1장 + 3~6개 내레이션/대사 라인(약 10~25초)**으로 구성합니다.
  - **자막과 음성 스크립트는 반드시 100% 완전히 동일**하게 작성합니다 (`"text"` 단일 필드 사용, `"exact_subtitle_sync": true` 기본 활성화). 요약 자막이나 별도 발음용 텍스트로 분리하지 않습니다.
  - **자연스러운 호흡을 위한 문장부호**: 모든 문장 끝에 마침표(`.`), 물음표(`?`), 말줄임표(`…`)를 정확히 넣고, 숨 쉬는 구간에는 쉼표(`,`)를 배치해 TTS가 평탄하게 읽지 않고 자연스럽게 억양을 맺도록 합니다.
  - **화자별 톤 분리 (전 화자 Qwen3-TTS 통일 · 음성 변조 금지 · 대사별 감정 연기 필수)**:
    - **인공적인 피치 변조(`asetrate`)나 강제 배속(`atempo`)은 절대 사용하지 않습니다** (`speed: 1.0`, `pitch_semitones: 0.0`, 원음 그대로 출력).
    - `narrator` (남자 성우 내레이션): **차분하고 신뢰감 있는 한국어 다큐멘터리 남자 성우 톤**, 보통 속도 (`qwen3_tts`, `speaker: "ryan"`, `speed: 1.0`, `pitch_semitones: 0.0`).
    - `man` (남자 주인공 대사): `qwen3_tts` (`speaker: "uncle_fu"`, `speed: 1.0`, `pitch_semitones: 0.0`). **모든 대사 라인마다 상황에 맞는 감정 연기 지시(`"instruct"`)를 반드시 개별 작성**합니다 (예: 허탈함·한숨, 다짐, 자조·지침 등).
    - `woman` (여자 주인공 대사): `qwen3_tts` (`speaker: "sohee"`, `speed: 1.0`, `pitch_semitones: 0.0`). **모든 대사 라인마다 상황에 맞는 감정 연기 지시(`"instruct"`)를 반드시 개별 작성**합니다 (예: 기대·설렘, 기쁨·흥분, 안타까움, 따뜻한 위로·결의, 안도의 미소 등).

### 3단계: 캐릭터 일관성 유지 16:9 2D 일러스트 생성
`image-generator` 서브에이전트를 사용하여 통일된 화풍의 16:9 일러스트를 생성합니다.
- **공통 화풍 가이드:**
  - 따뜻한 색감의 **한국 2D 웹툰 / 시네마틱 애니메이션풍 디지털 일러스트** (부드러운 선화, 감성적인 조명, 일상 다큐 분위기)
  - **16:9 가로 와이드 구도**
  - **이미지 내 텍스트, 간판 글자, 말풍선, 자막, 워터마크 절대 금지** (간판은 아이콘/심볼 위주로 묘사)
- **캐릭터 일관성 유지 전략:**
  - 먼저 주인공의 고정 외형(연령대, 헤어스타일, 안경, 의상, 체형)을 영어/한글로 고정한 **캐릭터 묘사 블록**을 정의하고, 필요 시 기준 캐릭터 시트(`character_sheet.png`)를 먼저 생성합니다.
  - 모든 씬 프롬프트에 동일한 캐릭터 외형 묘사와 화풍 앵커를 일관되게 포함합니다.
  - 생성된 이미지는 `read_file`로 검수하여 텍스트 깨짐, 어색한 손/얼굴, 화풍 이탈이 있는 컷만 재생성합니다.

### 4단계: JSON 설정 파일 작성 및 영상 렌더링
아래 형식의 JSON 설정 파일(예: `job_<topic>_config.json`)을 작성한 뒤 [make_job_story.py](./scripts/make_job_story.py)를 실행합니다.

```json
{
  "title": "\"치킨집보다 낫다더니\" 60대 부부가 편의점 1년 해보니, 편의점 창업 현실",
  "channel_watermark": "",
  "tts_engine": "qwen3_tts",
  "qwen3_model": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
  "qwen3_batch_size": 3,
  "exact_subtitle_sync": true,
  "narrator_style_prompt": "한국어 다큐멘터리 전문 남자 성우처럼 차분하고 신뢰감 있게 보통 속도로 자연스럽게 읽어주세요.",
  "speaker_voices": {
    "narrator": {
      "engine": "qwen3_tts",
      "speaker": "ryan",
      "instruct": "한국어 다큐멘터리 전문 남자 성우처럼 차분하고 신뢰감 있게 보통 속도로 자연스럽게 읽어주세요.",
      "speed": 1.0,
      "pitch_semitones": 0.0
    },
    "man": {
      "engine": "qwen3_tts",
      "speaker": "uncle_fu",
      "instruct": "50대 한국인 남성이 감정을 담아 진솔하게 말하듯 보통 속도로 자연스럽게 읽어주세요.",
      "speed": 1.0,
      "pitch_semitones": 0.0
    },
    "woman": {
      "engine": "qwen3_tts",
      "speaker": "sohee",
      "instruct": "50대 한국인 여성이 감정을 담아 진솔하게 대화하듯 보통 속도로 자연스럽게 읽어주세요.",
      "speed": 1.0,
      "pitch_semitones": 0.0
    }
  },
  "bgm_mode": "calm_piano",
  "bgm_volume": 0.13,
  "xfade_duration": 0.6,
  "output_video": "c:\\Git\\AutoYoutube\\job_convenience_story.mp4",
  "work_dir": "c:\\Git\\AutoYoutube\\assets\\job_convenience",
  "thumbnail": {
    "image": "c:\\Git\\AutoYoutube\\assets\\job_convenience\\scene_01.png",
    "badge": "편의점 창업 1년 현실",
    "headline_top": "\"치킨집보다 낫다더니\"",
    "headline_bottom": "60대 부부의 1년 결산",
    "sub_text": "매출표 뒤에 숨겨진 진짜 순수익"
  },
  "sources": [
    "공정거래위원회 가맹사업거래 정보공개서 및 실태조사 (2025~2026)",
    "가맹사업거래의 공정화에 관한 법률 (심야영업 단축 관련 조항)"
  ],
  "disclaimer": "※ 본 영상은 실제 공개 통계·법령·사례를 바탕으로 가상의 인물을 설정해 재구성한 스토리텔링 다큐멘터리입니다.",
  "chapters": [
    {
      "id": "ch0",
      "chapter_label": "프롤로그",
      "chapter_title": "퇴직금 1억 원과 편의점 계약서",
      "show_card": false,
      "scenes": [
        {
          "id": "s01",
          "image": "c:\\Git\\AutoYoutube\\assets\\job_convenience\\scene_01.png",
          "motion": "zoom_in",
          "lines": [
            {
              "speaker": "narrator",
              "tts": "삼십 년간 운영하던 인쇄소를 접은 육십 대 부부는, 노후를 위해 편의점 창업을 결심했습니다.",
              "subtitle": "30년간 운영하던 인쇄소를 접고 편의점 창업을 결심한 60대 부부.",
              "pause": 0.45
            },
            {
              "speaker": "woman",
              "text": "“치킨집보단 덜 힘들다잖아요. 둘이 교대하면 할 만할 거예요.”",
              "instruct": "기대와 설렘이 담긴 밝고 따뜻한 목소리로, 50대 아내가 남편을 다독이며 희망차게 말하듯 읽어주세요.",
              "pause": 0.55
            }
          ]
        }
      ]
    },
    {
      "id": "ch1",
      "chapter_label": "1장",
      "chapter_title": "첫 달의 매출표와 사라진 순수익",
      "show_card": true,
      "card_duration": 2.6,
      "scenes": [
        {
          "id": "s02",
          "image": "c:\\Git\\AutoYoutube\\assets\\job_convenience\\scene_02.png",
          "motion": "pan_right",
          "calc_overlay": {
            "title": "월매출 4,500만 원 손익 계산서",
            "subtitle": "편의점 1년 차 평균 기준",
            "position": "right",
            "rows": [
              {"label": "월 매출액", "value": "4,500만 원", "type": "base"},
              {"label": "상품 원가 (70%)", "value": "- 3,150만 원", "type": "minus"},
              {"label": "본사 수수료·배분", "value": "- 470만 원", "type": "minus"},
              {"label": "알바 인건비·임대료·전기세", "value": "- 650만 원", "type": "minus"},
              {"label": "점주 예상 순수익", "value": "약 230만 원", "type": "total", "note": "세금·대출 이자 제외"}
            ]
          },
          "lines": [
            {
              "speaker": "narrator",
              "text": "개점 첫 달 매출은 4,500만 원. 하지만 정산서를 열어본 부부의 표정은 굳어졌습니다.",
              "pause": 0.5
            }
          ]
        }
      ]
    }
  ]
}
```

- **지원 TTS 엔진 (`tts_engine`)**:
  - `"qwen3_tts"` (**기본 무료 로컬 GPU 성우급**): GTX 1070 등 CUDA GPU에서 `Qwen3-TTS-12Hz-1.7B-CustomVoice`로 **내레이션·남자 대사·여자 대사 전체를 통일 생성**합니다. 피치 변조(`asetrate`)와 강제 배속(`atempo`)을 완전히 제거하고(`speed: 1.0`, `pitch_semitones: 0.0`) 자연어 연기 지시(`instruct`)만으로 성우 톤과 보통 읽기 속도를 구현합니다. API 비용 0원!
  - `"supertonic"` (경량 CPU 로컬 백업): GPU가 없을 때 사용.
  - `"gemini"` / `"elevenlabs"` (클라우드 API 선택 지원).
- **GPU 하드웨어 인코딩 (`h264_nvenc`)**: NVIDIA GPU가 있으면 자동으로 `h264_nvenc`로 인코딩해 렌더링 속도를 4~5배 단축합니다.
- **자막·음성 100% 일치 (`exact_subtitle_sync: true`)**: 각 라인의 `"text"`(또는 `"tts"`)가 음성과 화면 하단 자막에 글자 하나 틀림없이 동일하게 출력됩니다.
- **부드러운 모션 (`motion`)**: OpenCV `warpAffine` 기반 **서브픽셀(부동소수점) 보간 + 코사인 이징**으로 픽셀 튐 없는 시네마틱 줌인/줌아웃/팬을 렌더링합니다. 지원 값: `"zoom_in"`, `"zoom_out"`, `"pan_left"`, `"pan_right"`, `"static"` (미지정 시 자동 순환).
- 실행 명령:
```powershell
python .agents/skills/직업/scripts/make_job_story.py --config job_<topic>_config.json
```
- 썸네일만 빠르게 단독 생성·수정할 때:
```powershell
python .agents/skills/직업/scripts/make_job_story.py --config job_<topic>_config.json --thumbnail-only
```

### 5단계: 결과 검증 및 업로드 패키지 제공
1. `ffprobe`로 출력 영상이 `1920x1080`, `30fps`, `h264 + aac` 규격인지, 총 러닝타임이 **기본 10분 이상(600초 이상)** 목표 분량에 맞는지 확인합니다.
2. 스크립트가 자동 생성한 `<work_dir>/preview_strip.jpg`와 `<output_video>_thumbnail.jpg`를 `read_file`로 열어 한글 폰트 깨짐, 자막 가독성, 금액 계산 오버레이(`calc_overlay`)와 자막의 겹침 여부, 썸네일 텍스트 겹침, 일러스트 잘림 여부를 시각 검증합니다.
3. 완성된 **MP4 영상**, **16:9 썸네일(`_thumbnail.jpg`)**, **유튜브 CC 자막 파일(`.srt`)**, 그리고 **자동 생성된 챕터 타임라인·출처/면책 문구(`_youtube_meta.txt`)** 링크를 사용자에게 제공합니다.

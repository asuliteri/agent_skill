---
name: mflux
description: >-
  로컬 네트워크의 mflux 이미지 생성 API 서버(http://192.168.0.223:8765/generate)를 호출해
  텍스트 프롬프트로 이미지를 생성·저장하고, 생성된 이미지를 직접 시각 검수(사람·사물 겹침,
  방향 불일치, 손/팔 개수 오류, 사물 융합 등) 및 재생성으로 보완한 뒤 사용자에게 검수를 요청합니다.
  사용자가 "/mflux <프롬프트 또는 이미지 설명>"을 입력하거나, mflux 서버로 일러스트·썸네일·씬 이미지 생성을 요청할 때 사용하세요.
---

# mflux 이미지 생성 스킬 (`/mflux`)

로컬 네트워크에 구동 중인 `mflux` HTTP 서버(`http://192.168.0.223:8765/generate`)를 호출해 이미지를 생성하고 파일로 저장하는 스킬입니다.

- 클라이언트 호출 스크립트: `./scripts/generate_mflux.py`
- 웹서버 코드 관리 폴더: `./server/` (외부 서버 장비에서 `agent_skill` 저장소를 pull/push해 웹서버 코드를 함께 관리)

## API 사양

- **Endpoint**: `POST http://192.168.0.223:8765/generate` (환경 변수 `MFLUX_API_URL` 또는 `--url`로 변경 가능)
- **Request JSON**:
  ```json
  {
    "prompt": "Korean cafe counter, watercolor illustration",
    "width": 1280,
    "height": 720,
    "steps": 4,
    "format": "base64"
  }
  ```
- **Response JSON**:
  ```json
  {
    "ok": true,
    "mime_type": "image/png",
    "image_base64": "<base64 PNG>",
    "seed": 1946046695,
    "elapsed_sec": 15.47,
    "worker_mode": "generate"
  }
  ```

## 저장 경로 규칙 (필수)

- `agent_skill` 저장소 내부에서 실행할 때는 반드시 저장소 루트의 `build/` 하위(`../build/AutoYoutube/mflux/<작업명 또는 날짜>/<파일명>.png`)에 저장합니다.
- `AutoYoutube/` 또는 `VideoCut/` 스킬 디렉토리 내부에는 생성된 이미지를 저장하지 않습니다.
- 다른 워크스페이스에서 실행할 때는 사용자가 지정한 경로(미지정 시 현재 작업 폴더의 `mflux_output/<날짜>/`)에 저장합니다.

## 실행 절차

### 1. 프롬프트 및 해상도 준비
- 사용자가 한국어로 이미지 설명을 주면, 화풍·구도·조명·디테일이 잘 살아나도록 **자연스러운 영어 프롬프트**로 다듬어 전달합니다. (사용자가 영문 프롬프트를 그대로 쓰길 원하거나 정확히 지정한 경우 원문 그대로 전달합니다.)
- 해상도 기본값은 16:9 가로형 `1280x720`, `steps=4`입니다. 요청에 맞춰 조정합니다:
  - 가로 16:9 (유튜브 롱폼/썸네일): `--width 1280 --height 720`
  - 세로 9:16 (쇼츠): `--width 720 --height 1280`
  - 정사각형 1:1: `--width 1024 --height 1024`

### 2. 단일 이미지 생성

Python 표준 라이브러리만 사용하므로 별도 가상환경 없이 바로 실행할 수 있습니다.

```bash
python3 /Users/asulit/Share/agent_skill/AutoYoutube/mflux/scripts/generate_mflux.py \
  --prompt "Korean cafe counter, watercolor illustration" \
  --width 1280 \
  --height 720 \
  --steps 4 \
  --output ../build/AutoYoutube/mflux/20261219/cafe_counter.png
```

- `--output`을 생략하면 `agent_skill` 내부에서는 `../build/AutoYoutube/mflux/<YYYYMMDD>/<HHMMSS>_<slug>.png`에 자동 저장됩니다.
- 특정 시드를 고정하려면 `--seed <정수>`를 추가합니다.
- 실행이 끝나면 저장 경로, 크기(bytes), `seed`, `elapsed_sec`가 JSON으로 출력됩니다.

### 3. 여러 장 일괄 생성 (`--batch-json`)

장면 이미지 여러 장을 연속 생성할 때는 JSON 배열 파일을 만들어 `--batch-json`으로 실행합니다.

```json
[
  {
    "prompt": "Cozy Korean neighborhood bakery at dawn, warm watercolor illustration",
    "output": "../build/AutoYoutube/mflux/bakery/scene_01.png",
    "width": 1280,
    "height": 720,
    "steps": 4
  },
  {
    "prompt": "Empty cafe counter late at night, soft moody watercolor illustration",
    "output": "../build/AutoYoutube/mflux/bakery/scene_02.png",
    "width": 1280,
    "height": 720,
    "steps": 4
  }
]
```

```bash
python3 /Users/asulit/Share/agent_skill/AutoYoutube/mflux/scripts/generate_mflux.py \
  --batch-json ../build/AutoYoutube/mflux/bakery/jobs.json \
  --skip-existing
```

### 4. 필수 자가 검수 및 수정 루프 (사람 검수 요청 전 반드시 수행)

**mflux로 이미지를 생성한 뒤에는 어떠한 경우에도 검수 없이 바로 완료 보고하거나 다음 단계(영상 제작 등)에 투입하지 않습니다.**  
단일 생성이든 일괄 생성(`--batch-json`)이든 **생성된 모든 이미지를 `read_file`로 직접 열어 육안 검수**한 뒤, 결함이 있으면 먼저 수정·재생성하고 통과한 결과물만 사람에게 검수 요청합니다.

#### 필수 검수 체크리스트
생성된 각 이미지를 열어 아래 항목을 하나씩 확인합니다:

1. **사람과 사물의 비정상적 겹침·관통**
   - 사람의 몸·팔·다리·머리가 테이블, 카운터, 의자, 벽, 도구, 기둥 등을 뚫고 지나가거나 엉켜 붙어 있지 않은지 확인
2. **사물 방향과 사람 방향의 불일치**
   - 사람의 몸·얼굴·시선 방향이 사물(카운터, 의자, 모니터, 책상, 문, 차량 등)의 방향과 자연스럽게 맞는지 확인
   - 예: 의자를 반대로 앉아 있음, 작업 대상이나 상대방을 등지고 있음, 카운터 안쪽/바깥쪽 방향이 뒤바뀜
3. **인체 해부학 오류 (손·팔·다리 개수 및 형태)**
   - 사람의 손이나 팔·다리가 3개 이상(`N`개)이거나 누락되지 않았는지, 손가락 수·관절·자세·얼굴 비율이 기괴하게 일그러지지 않았는지 확인
4. **사물 겹침·융합·물리적 붕괴**
   - 서로 다른 사물이 하나로 녹아 붙거나 겹쳐 보이지 않는지, 공중에 떠 있거나 원근·비율이 무너지지 않았는지 확인
5. **불필요한 깨진 글자·서명·아티팩트**
   - 요청하지 않은 깨진 문자(외계어 간판/메뉴판), 우하단 임의 서명/워터마크, 심한 노이즈가 없는지 확인
6. **사용자 요청과의 일치도**
   - 요청된 주제, 인물 수, 화풍, 분위기, 화면 비율에 부합하는지 확인

#### 결함 발견 시 수정 및 재생성 절차
체크리스트 중 **하나라도 결함이 발견되면 사용자에게 그대로 전달하지 않고 즉시 보완**합니다:

1. **결함 원인 분석**: 무엇이 잘못됐는지 구체적으로 파악합니다(예: 인물과 소품이 너무 밀집됨, 손 동작이 복잡함, 방향 지시가 모호함).
2. **프롬프트·파라미터 수정 후 재생성**:
   - **겹침/융합 해결**: 화면 내 인물·소품 수를 줄이고 공간 분리를 명시 (예: `clean uncluttered composition, clear spatial separation between people and furniture`)
   - **방향 불일치 해결**: 인물과 사물의 상대 위치·방향을 구체적으로 서술 (예: `barista standing behind the counter facing the customer`, `customer seated properly on a stool facing the counter`)
   - **손/팔 N개 및 인체 오류 해결**: 복잡한 손 동작을 피하고 자연스러운 포즈를 명시 (예: `natural anatomy, two hands clearly visible`, 혹은 손이 강조되지 않는 미디엄/와이드 구도 선택)
   - **깨진 글자/서명 제거**: `no text, no signage, no letters, no watermark, no signature` 추가
   - 필요 시 새 시드(미지정 또는 다른 `--seed`)로 변경하거나 `--steps`를 소폭 조정(예: `4` → `6~8`)
3. **재검수 반복 (기본 최대 3회)**:
   - 재생성한 이미지도 반드시 `read_file`로 다시 열어 동일한 체크리스트로 재검수합니다.
   - 검수 통과 전까지는 이전 불량 이미지 파일 위에 덮어쓰거나 `_v2`, `_v3`로 구분해 관리하고, 최종 채택본 경로를 명확히 유지합니다.
   - 최대 3회 재시도 후에도 경미한 결함이 남는다면 가장 품질이 좋은 후보를 고르되, **남아 있는 결함과 시도한 수정 내역을 솔직하게 명시**해 사용자에게 판단을 요청합니다.

### 5. 사람에게 최종 검수 요청 (1장씩 개별 표시 + 스토리 맥락 필수)
자가 검수를 마친 뒤 사용자에게 최종 검수를 요청할 때는 **여러 장을 한 장의 작은 모음 시트(contact sheet)로 묶어 보여주지 않습니다.** 반드시 아래 형식으로 **각 이미지를 1장씩 개별적으로 크게 보여주고, 해당 이미지의 스토리 맥락을 함께 설명**합니다:

1. **1장씩 개별 표시 (아티팩트 활용)**:
   - 여러 장을 검수할 때는 UserFacing 마크다운 아티팩트를 생성합니다.
   - 아티팩트에 이미지를 임베드할 때는 각 이미지 파일을 먼저 아티팩트 디렉토리(`<appDataDir>/brain/<conversation-id>/mflux_review/`)로 복사한 뒤, `![Scene 01](/절대경로/scene_01.png)` 형식으로 **한 장씩 순서대로 크게 표시**합니다. (원본 `build/` 경로의 `file://` 링크도 함께 표기합니다.)
2. **각 이미지마다 스토리 맥락 동시 설명**:
   - **씬/용도**: 챕터명, 씬 번호(또는 썸네일)
   - **스토리 맥락**: 이 장면에서 흐르는 내레이션·대사 내용, 인물 감정, 화면 연출 의도(우측 계산 보드 `calc_overlay` 배치 여부 등)
   - **자가 검수 메모**: 체크리스트 확인 결과 및 수정·재생성 이력(몇 차 시도에서 어떤 결함을 보완했는지)
3. **최종 확인 요청**:
   - 사용자가 각 컷을 스토리와 대조해 보고 승인하거나, 수정이 필요한 씬 번호와 수정 방향을 바로 지시할 수 있도록 명확히 질문합니다.

## 오류 대응
- `Connection refused` 또는 연결 실패 시: `192.168.0.223:8765` mflux 서버가 실행 중인지(및 `0.0.0.0:8765`로 열려 있는지) 확인하도록 안내합니다.
- 타임아웃 발생 시: 고해상도이거나 `steps`가 큰 경우 `--timeout 300`으로 늘려 재시도합니다.

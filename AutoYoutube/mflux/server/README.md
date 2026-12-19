# mflux Web Server (`AutoYoutube/mflux/server`)

`192.168.0.223:8765` 등에서 구동하는 로컬 `mflux` 이미지 생성 HTTP 웹서버 코드를 관리하는 디렉토리입니다.

## 관리 규칙
- 이 폴더에는 **웹서버 소스 코드, 실행 스크립트, 의존성 목록(`requirements.txt` / `pyproject.toml`), 설정 예시**만 커밋합니다.
- 가상환경(`.venv/`, `venv/`), 모델 가중치(`*.safetensors`, `*.ckpt`, `*.gguf`, `*.pt`, `*.pth`, `*.onnx`), 생성된 이미지(`*.png`, `*.jpg`, `*.webp`), 환경 변수(`.env`) 및 로그는 `.gitignore`에 의해 자동 제외됩니다.

## 클라이언트 연동 스펙 (`../scripts/generate_mflux.py`)
- 기본 엔드포인트: `POST /generate`
- 요청 JSON 예시:
  ```json
  {
    "prompt": "Korean cafe counter, watercolor illustration",
    "width": 1280,
    "height": 720,
    "steps": 4,
    "format": "base64"
  }
  ```
- 응답 JSON 예시:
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
- 향후 참조 이미지(img2img / edit / Flux Kontext 등) 기능을 서버에 추가할 경우, 이 폴더에 서버 코드를 함께 커밋하고 `../scripts/generate_mflux.py` 및 `../SKILL.md`를 동기화하세요.

---
name: YoutubeUpload
description: >-
  YouTube Data API v3 OAuth 2.0 토큰을 브라우저 로그인으로 발급·저장하고,
  로컬 영상 파일(.mp4)과 썸네일·제목·설명·태그·공개 설정을 YouTube 채널에 업로드하거나
  이미 업로드된 영상의 제목·설명(타임라인·참고 자료·면책 문구)·태그·썸네일을 수정합니다.
  사용자가 YouTube 인증 토큰 발급, 영상 업로드, 예약 게시, 업로드된 영상 정보 수정/추가를 요청할 때 사용하세요.
---

# YouTube 업로드 스킬 (`YoutubeUpload`)

YouTube Data API v3 OAuth 2.0 인증 토큰(`token.json`)을 발급·갱신하고, 제작된 영상을 YouTube 채널에 업로드하는 스킬입니다.

## 인증 파일 경로 규칙 (필수)

저장소 규칙(`AGENTS.md`)에 따라 민감한 인증 파일과 토큰은 **절대 `AutoYoutube/` 내부에 두지 않고**, Git에서 제외되는 저장소 루트 `../build/` 아래에 저장합니다.

- OAuth 클라이언트 키: `../build/AutoYoutube/youtube_auth/client_secret.json`
- OAuth 토큰: `../build/AutoYoutube/youtube_auth/token.json`

## 사전 요구사항

저장소 공용 가상환경(`../build/.venv`)에 아래 패키지가 설치되어 있어야 합니다.

```bash
../build/.tools/bin/uv pip install --only-binary=:all: --python ../build/.venv/bin/python \
  google-api-python-client google-auth-oauthlib google-auth-httplib2
```

## 1. 브라우저 OAuth 인증 및 토큰 저장

```bash
../build/.venv/bin/python ./YoutubeUpload/scripts/auth_youtube.py
```

- 브라우저가 열리면 Google 계정으로 로그인하고 권한을 허용합니다.
- 완료되면 `../build/AutoYoutube/youtube_auth/token.json`에 `refresh_token`을 포함한 토큰이 자동 저장됩니다.
- 기존 토큰을 무시하고 재인증하려면 `--force` 옵션을 추가합니다.

## 2. 영상 업로드

```bash
../build/.venv/bin/python ./YoutubeUpload/scripts/upload_youtube.py \
  --video ../build/AutoYoutube/<경로>/output.mp4 \
  --title "영상 제목" \
  --description "영상 설명" \
  --tags "쇼츠,TOP5,유튜브" \
  --privacy private \
  --thumbnail ../build/AutoYoutube/<경로>/thumbnail.jpg
```

- 기본 공개 설정은 안전을 위해 `private`(비공개)입니다.
- Google Cloud OAuth 앱이 **테스트(Testing)** 상태인 경우, Google 정책상 API 업로드 영상이 비공개로 제한될 수 있습니다.

## 3. 이미 업로드된 영상 정보 수정 (`videos.update`)

이미 채널에 올라간 영상의 설명란(타임라인·참고 자료·면책 문구), 제목, 태그, 썸네일을 수정할 때 사용합니다.  
(`auth_youtube.py`의 `youtube.force-ssl` 권한이 필요하며, 기존 토큰에 해당 권한이 없으면 자동으로 브라우저 재인증을 진행합니다.)

```bash
../build/.venv/bin/python ./YoutubeUpload/scripts/update_youtube.py \
  --video-id <VIDEO_ID> \
  --description-file ../build/AutoYoutube/<경로>/output_youtube_description.txt \
  --tags "프랜차이즈빵집,베이커리창업,자영업현실"
```

- `--title`, `--privacy`, `--thumbnail` 등은 지정한 항목만 업데이트되며, 미지정 항목은 기존 영상 설정이 그대로 유지됩니다.

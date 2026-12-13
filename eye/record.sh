#!/bin/bash
# 👀 눈 촬영: USB 카메라 영상을 data/videos/ 에 저장한다.
#
# 사용법:  ./record.sh 01        → data/videos/round_01.mp4
#          ./record.sh 02 /dev/video1   (카메라가 video1일 때)
# 멈추기:  q 를 누른다 (Ctrl+C도 됨)

NAME=${1:-01}
DEV=${2:-/dev/video0}
mkdir -p data/videos
OUT="data/videos/round_${NAME}.mp4"

if [ -f "$OUT" ]; then
  echo "이미 $OUT 이 있어요. 다른 번호를 쓰세요. 예: ./record.sh 02"; exit 1
fi
if ! command -v ffmpeg > /dev/null; then
  echo "ffmpeg가 없어요. 먼저: sudo apt install -y ffmpeg"; exit 1
fi

echo "녹화 시작: $OUT   (멈추려면 q)"
echo "시작 시각: $(date '+%H:%M:%S')  ← 기록지에 적어 두세요"
# 1280x720 30fps. 카메라가 지원하지 않으면 640x480으로 바꾸세요.
ffmpeg -hide_banner -loglevel warning -stats \
  -f v4l2 -input_format mjpeg -framerate 30 -video_size 1280x720 -i "$DEV" \
  -c:v libx264 -preset veryfast -crf 23 "$OUT"
echo "저장됨: $OUT"

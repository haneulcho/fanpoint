#!/bin/zsh
set -eu
cd -- "$0:A:h"
if [[ ! -x .venv/bin/python ]]; then
  print '가상환경을 먼저 준비하세요. README.md의 설치 절차를 참고하세요.'
  exit 1
fi
exec .venv/bin/python -m backend.live

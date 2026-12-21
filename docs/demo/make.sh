#!/bin/bash
# Rebuilds the two demo clips behind the screenshot in the README.
# Needs ffmpeg and a Chromium browser: BROWSER=/path/to/browser ./make.sh [output folder]
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
out="$(mkdir -p "${1:-out}" && cd "${1:-out}" && pwd)"
: "${BROWSER:?set BROWSER to a Chromium based browser}"

shot() { "$BROWSER" --headless --disable-gpu --hide-scrollbars --window-size=1080,1920 \
  --screenshot="$out/$2" "file://$here/scene.html$1" >/dev/null 2>&1; }

# A ball that follows the curve drawn in the scene, looping every four seconds.
clip() { # background, audio filter, output
  ffmpeg -v error -y -loop 1 -framerate 30 -t 8 -i "$out/$1" \
    -f lavfi -i "color=0xc0562a:size=44x44:rate=30:duration=8,format=rgba,geq=r='192':g='86':b='42':a='if(lte(hypot(X-22,Y-22),21),255,0)'" \
    -f lavfi -i "sine=frequency=330:sample_rate=48000:duration=8" \
    -filter_complex "[0][1]overlay=x='130+760*mod(t,4)/4-22':y='1270-1960*(mod(t,4)/4)*(1-mod(t,4)/4)-22',format=yuv420p[v];[2]$2[a]" \
    -map "[v]" -map "[a]" -c:v libx264 -crf 18 -c:a aac -movflags +faststart "$out/$3"
}

shot "" final.png
shot "#low" draft.png
clip final.png "volume=8dB" projectile-final.mp4
clip draft.png "volume=-3dB,volume=0:enable='between(t,3,5.6)'" projectile-draft.mp4

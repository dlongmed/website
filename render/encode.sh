#!/bin/sh
# Grade the rendered frames (highlight bloom, vignette, film grain) and encode the hero videos.
# usage: encode.sh FRAMES_DIR OUT_DIR [WIDTHxHEIGHT of the frames]
set -e
IN="$1"; OUT="$2"; SIZE="${3:-1920x1080}"
mkdir -p "$OUT"
W="${SIZE%x*}"
SIGMA=$((W / 90))
GRADE="[0:v]format=gbrp16le,split=2[base][hl];\
[hl]colorlevels=rimin=0.8:gimin=0.8:bimin=0.8,gblur=sigma=${SIGMA}[bloom];\
[base][bloom]blend=all_mode=screen:all_opacity=0.32[lit];\
[lit]vignette=angle=PI/5.2,format=gbrp[v8];\
color=c=0x808080:s=${SIZE}:r=24,format=gray,noise=alls=34:allf=t,gblur=sigma=0.7,format=gbrp[grain];\
[v8][grain]blend=all_mode=softlight:all_opacity=0.45:shortest=1[graded]"
TAGS="-colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv"
YUV="scale=in_range=full:out_range=tv:out_color_matrix=bt709:flags=lanczos,format=yuv420p"

ffmpeg -hide_banner -loglevel error -y -framerate 24 -i "$IN/f_%04d.png" \
  -filter_complex "$GRADE;[graded]$YUV[v]" -map "[v]" \
  -c:v libx264 -preset slow -crf "${CRF:-21}" -profile:v high $TAGS -movflags +faststart -an "$OUT/vessel-1080.mp4"
ffmpeg -hide_banner -loglevel error -y -framerate 24 -i "$IN/f_%04d.png" \
  -filter_complex "$GRADE;[graded]scale=1280:-2:flags=lanczos,$YUV[v]" -map "[v]" \
  -c:v libx264 -preset slow -crf "${CRF:-21}" -profile:v high $TAGS -movflags +faststart -an "$OUT/vessel-720.mp4"
# Poster = first frame; still = the inflated balloon (frame 100), for visitors who ask for reduced motion.
for pair in "0000 vessel-poster" "${STILL:-0100} vessel-still"; do
  set -- $pair
  ffmpeg -hide_banner -loglevel error -y -i "$IN/f_$1.png" -filter_complex "$GRADE" -map "[graded]" \
    -frames:v 1 -q:v 3 -update 1 "$OUT/$2.jpg"
done
ls -la "$OUT"

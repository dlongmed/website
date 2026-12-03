#!/bin/sh
# Join the rendered frames into the loop, grade it (highlight bloom, vignette, film grain) and encode the hero videos.
# usage: encode.sh FRAMES_DIR OUT_DIR [WIDTHxHEIGHT of the frames]
#
# The frames start PRE seconds before the loop does (see vessel.py). The loop is the DUR seconds of frames
# from there on. Over its last PRE seconds it dissolves into the frames ahead of it, so it ends where it starts.
set -e
IN="$1"; OUT="$2"; SIZE="${3:-1920x1080}"
FPS=24; PRE=1; DUR=12
FIRST=$((PRE * FPS))
mkdir -p "$OUT"
W="${SIZE%x*}"
SIGMA=$((W / 90))
LOOP="[0:v]format=gbrp16le,trim=end_frame=$((DUR * FPS)),setpts=PTS-STARTPTS[run];\
[1:v]format=gbrp16le,trim=end_frame=${FIRST},setpts=PTS-STARTPTS[lead];\
[run][lead]xfade=transition=fade:duration=${PRE}:offset=$((DUR - PRE))[loop]"
# grade LABEL: the filters that turn the stream [LABEL] into [graded].
# The glow is laid over the picture as a screen blend at 32%, written out as its formula. ffmpeg's own
# screen mode multiplies two 16-bit values in a 32-bit integer, which overflows. What comes out depends on
# the build, not on the version: the Linux builds of 8.0.1 and 9.1 return grey shadows and false colours,
# without an error, and the Mac build of 9.1 returns the right picture. The formula gives the same pixels
# on both.
grade() {
  echo "[$1]format=gbrp16le,split=2[base][hl];\
[hl]colorlevels=rimin=0.8:gimin=0.8:bimin=0.8,gblur=sigma=${SIGMA}[bloom];\
[base][bloom]blend=all_expr='A+0.32*B*(1-A/65535)'[lit];\
[lit]vignette=angle=PI/5.2,format=gbrp[v8];\
color=c=0x808080:s=${SIZE}:r=${FPS},format=gray,noise=alls=34:allf=t,gblur=sigma=0.7,format=gbrp[grain];\
[v8][grain]blend=all_mode=softlight:all_opacity=0.45:shortest=1[graded]"
}
TAGS="-colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv"
YUV="scale=in_range=full:out_range=tv:out_color_matrix=bt709:flags=lanczos,format=yuv420p"

# encode NAME FILTERS_AFTER_GRADING
encode() {
  ffmpeg -hide_banner -loglevel error -y \
    -framerate $FPS -start_number $FIRST -i "$IN/f_%04d.png" -framerate $FPS -start_number 0 -i "$IN/f_%04d.png" \
    -filter_complex "$LOOP;$(grade loop);[graded]$2[v]" -map "[v]" \
    -c:v libx264 -preset slow -crf "${CRF:-21}" -profile:v high $TAGS -movflags +faststart -an "$OUT/$1"
}
encode vessel-1080.mp4 "$YUV"
encode vessel-720.mp4 "scale=1280:-2:flags=lanczos,$YUV"

# Poster = the first frame of the loop. Still = the inflated balloon with its coating, for visitors who ask
# for reduced motion.
for pair in "$(printf %04d $FIRST) vessel-poster" "${STILL:-0128} vessel-still"; do
  set -- $pair
  ffmpeg -hide_banner -loglevel error -y -i "$IN/f_$1.png" -filter_complex "$(grade 0:v)" -map "[graded]" \
    -frames:v 1 -q:v 3 -update 1 "$OUT/$2.jpg"
done
ls -la "$OUT"

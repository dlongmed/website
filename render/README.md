# Home page render

The loop at the top of the home page is a computer-generated picture, rendered with Blender (Cycles) from one script. Nothing in this folder is needed to build the site: the finished files are in `src/assets/video/`.

## Files

- `vessel.py` builds the scene and renders the frames. Blender runs it; it is not a plain Python script.
- `encode.sh` grades the frames (glow on the highlights, darker corners, film grain) and writes the two videos, the poster and the still.

## Render and encode

Needs Blender 5.2 and ffmpeg 9 on the PATH.

```bash
blender -b --factory-startup -P render/vessel.py -- --out /tmp/vessel-frames --frames 0-239
```

```bash
sh render/encode.sh /tmp/vessel-frames src/assets/video
```

The loop is 240 frames at 24 frames per second, 10 seconds, 1920 × 1080. Every animated value returns to its start at the end, so the video repeats without a jump. A frame takes about 23 seconds on an Apple M5 with nothing else running, the whole loop about 90 minutes. `--resume 1` skips frames that are already in the output folder.

To try a change, render a few frames small first:

```bash
blender -b --factory-startup -P render/vessel.py -- --out /tmp/vessel-test --frames 0,100,132,170 --res 960x540 --samples 48
```

Do not go below 48 samples to judge the balloon. With fewer, the catheter shaft inside the clear balloon comes out as a black line while the balloon deflates (frames 138 to 168): the shaft is lit through several layers of clear film, and a render with few samples misses that light. At 128 samples the shaft is grey and steady from frame to frame.

`encode.sh` writes:

| File | Use |
| --- | --- |
| `vessel-1080.mp4` | the loop on wide windows |
| `vessel-720.mp4` | the loop on windows up to 760 px wide |
| `vessel-poster.jpg` | frame 0, shown until the video starts |
| `vessel-still.jpg` | frame 100, the balloon inflated, shown instead of the video to visitors who ask their device for reduced motion |

## The picture and the page layout depend on each other

The camera keeps the balloon in the right part of the picture, because the home page puts its text on the left. With the default camera (`--dist 11.2 --shift -0.243 --shifty 0.03`) the white coated body of the balloon starts 57% in from the left edge of the frame.

The text column on the home page is sized from that number: `--col` in `src/assets/styles.css` (`.hero-inner`) contains `57vw` and `76.5svh`, where 76.5 = (100 − 57) × 16 / 9. If the camera changes, measure where the white body starts in a rendered frame with the balloon inflated (frame 100) and change both numbers, or the headline will sit on the balloon at some window sizes.

On upright and narrow windows the page shows the picture as a strip above the text, cut from the right side of the frame, so the same rule holds there: keep the balloon on the right.

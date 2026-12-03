# Home page render

The loop at the top of the home page is a computer-generated picture, rendered with Blender (Cycles) from one script. Nothing in this folder is needed to build the site: the finished files are in `src/assets/video/`.

## What the loop shows

Before treatment the vessel is narrowed by plaque, blood cells crowd in front of the narrowing and few get through. The balloon is advanced across the narrowing and inflated: the plaque is pressed back and the white drug coating goes over to the wall. The balloon is deflated and withdrawn: the vessel stays open, the blood runs freely, and the drug moves from the surface into the wall.

The picture shows how the treatment works. It carries no text and no numbers, and it makes no statement about results.

## Files

- `vessel.py` builds the scene and renders the frames. Blender runs it; it is not a plain Python script.
- `encode.sh` joins the frames into the loop, grades it (glow on the highlights, darker corners, film grain) and writes the two videos, the poster and the still.

## Render and encode

Needs Blender 5.2 and ffmpeg 8 or later on the PATH.

```bash
blender -b --factory-startup -P render/vessel.py -- --out /tmp/vessel-frames --frames 0-311
```

```bash
sh render/encode.sh /tmp/vessel-frames src/assets/video
```

The render is 312 frames at 24 frames per second, 1920 × 1080. Frame n shows the time n / 24 − 1 seconds.

The vessel is treated at the end of the loop and untreated at its start, so the loop does not return to its start by itself. Frames 0 to 23 show one second of the untreated vessel before the loop begins. The loop is the 12 seconds from frame 24 on, and `encode.sh` dissolves its last second into frames 0 to 23, so the video ends where it starts. The camera sways with the period of the loop, which keeps the vessel still during the dissolve. These lengths are set at the top of both files (`FPS`, `PRE`, `DUR`) and must be the same in both.

| Machine | One frame | All 312 frames |
| --- | --- | --- |
| NVIDIA RTX 5080 (`OPTIX`) | about 6 seconds | about 25 minutes, with the frames split between two Blender processes that run at the same time |
| Apple M5 (`METAL`) | about 27 seconds | about 2 hours 20 minutes |

`--device` picks how Cycles uses the graphics card: `METAL` (the default on a Mac), `OPTIX` (the default elsewhere, for NVIDIA RTX cards) or `CUDA`. The script asks Blender only for devices of that kind. Asking for the full device list made Blender 5.2.1 crash on a Linux machine with an NVIDIA card, inside the Intel graphics driver it loads for that list.

Every frame depends only on its time, so the frames can be rendered in any order and in several processes. `--resume 1` skips frames that are already in the output folder.

To try a change, render a few frames small first:

```bash
blender -b --factory-startup -P render/vessel.py -- --out /tmp/vessel-test --frames 24,96,128,170,250,311 --res 960x540 --samples 48
```

Do not go below 48 samples to judge the balloon. At 24 samples the catheter shaft inside the clear balloon came out as a black line while the balloon deflated: the shaft is lit through several layers of clear film, and a render with few samples misses that light. At 128 samples the shaft is grey and steady from frame to frame.

`encode.sh` writes:

| File | Use |
| --- | --- |
| `vessel-1080.mp4` | the loop on wide windows |
| `vessel-720.mp4` | the loop on windows up to 760 px wide |
| `vessel-poster.jpg` | frame 24, the first frame of the loop, shown until the video starts |
| `vessel-still.jpg` | frame 128, the balloon inflated with its coating, shown instead of the video to visitors who ask their device for reduced motion |

## The picture and the page layout depend on each other

The camera keeps the balloon in the right part of the picture, because the home page puts its text on the left. With the default camera (`--dist 11.2 --shift -0.243 --shifty 0.03`) the white coated body of the balloon starts 57% in from the left edge of the frame.

The text column on the home page is sized from that number: `--col` in `src/assets/styles.css` (`.hero-inner`) contains `57vw` and `76.5svh`, where 76.5 = (100 − 57) × 16 / 9. If the camera or the place of the balloon changes, measure where the white body starts in a rendered frame with the balloon inflated (frame 128) and change both numbers, or the headline will sit on the balloon at some window sizes.

On upright and narrow windows the page shows the picture as a strip above the text, cut from the right side of the frame, so the same rule holds there: keep the balloon on the right.

"""
Run the pipeline on a local file without the API / DB / queue.

  python -m scripts.clip_file talk.mp4 --style beast --layout auto --clips 3 --seconds 30
  python -m scripts.clip_file talk.mp4 --no-sfx --no-captions
"""
import argparse
import json
import os
import time

from pipeline.captions import STYLES
from pipeline.orchestrator import ClipOptions, process_video


def main() -> None:
    p = argparse.ArgumentParser(description="Turn a long video into short clips.")
    p.add_argument("source")
    p.add_argument("--out", default=None, help="output folder (default: <source>_clips)")
    p.add_argument("--style", default="hormozi", choices=sorted(STYLES))
    p.add_argument("--layout", default="auto", choices=["auto", "crop", "blur"])
    p.add_argument("--clips", type=int, default=3)
    p.add_argument("--seconds", type=int, default=30)
    p.add_argument("--no-captions", action="store_true")
    p.add_argument("--no-hook", action="store_true")
    p.add_argument("--no-sfx", action="store_true")
    p.add_argument("--music", action="store_true")
    p.add_argument("--webcam", action="store_true", help="extract the source webcam separately in crop framing")
    p.add_argument("--webcam-mode", default="floating", choices=["floating", "split"])
    p.add_argument("--webcam-position", default="top", choices=["top", "bottom"],
                   help="streamer section position in split mode")
    p.add_argument("--only", type=int, default=None, help="render only clip N (fast style previews)")
    p.add_argument("--language", default=None, help='spoken language, e.g. "en", "ur" (default: auto)')
    p.add_argument("--llm", default=None, choices=["claude", "codex", "anthropic_api", "builtin"],
                   help="who picks the clips (default: first connected)")
    args = p.parse_args()
    if args.webcam and args.layout != "crop":
        p.error("--webcam requires --layout crop")

    source = os.path.abspath(args.source)
    base = os.path.splitext(source)[0]
    out_dir = os.path.abspath(args.out or f"{base}_clips")
    work_dir = f"{base}_work"

    opts = ClipOptions(
        captions=not args.no_captions, caption_style=args.style, hook_title=not args.no_hook,
        sfx=not args.no_sfx, music=args.music, webcam=args.webcam, layout=args.layout,
        webcam_mode=args.webcam_mode, webcam_position=args.webcam_position,
        max_clips=args.clips, clip_seconds=args.seconds, only=args.only, language=args.language,
        llm=args.llm,
    )
    started = time.time()
    result = process_video(
        source, work_dir, out_dir, opts,
        progress=lambda stage, pct: print(f"[{time.time() - started:6.1f}s] {pct:3d}% {stage}", flush=True),
    )
    for w in result.warnings:
        print("WARNING:", w)
    print("Clips picked by:", result.llm_used)
    print(json.dumps([
        {"file": c.path, "layout": c.layout, "start": c.highlight.start, "end": c.highlight.end,
         "title": c.highlight.title, "score": c.highlight.score, "category": c.highlight.category,
         "emphasis": c.highlight.emphasis_words, "sfx": [s.effect for s in c.highlight.sfx]}
        for c in result.clips
    ], indent=2))


if __name__ == "__main__":
    main()

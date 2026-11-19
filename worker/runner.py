"""Queue job: wraps the plain pipeline with DB status updates and storage."""
import os
import shutil
import time

from app.config import settings
from app.models import Clip, Job, SessionLocal
from pipeline.orchestrator import ClipOptions, process_video
from storage.base import get_storage


class JobStopped(Exception):
    """A user requested cancellation between pipeline stages."""


def run_job(job_id: str, api_key: str | None = None) -> None:
    storage = get_storage()
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        if job is None or job.status in ("cancelled", "cancelling") or getattr(job, "cancel_requested", False):
            return

        def ensure_active() -> None:
            db.refresh(job, attribute_names=["cancel_requested"])
            if job.cancel_requested:
                raise JobStopped()

        def progress(stage: str, pct: int) -> None:
            ensure_active()
            if job.status != stage:
                job.step_current = job.step_total = job.step_unit = job.step_detail = None
            job.status, job.progress = ("saving", 95) if stage == "done" else (stage, pct)
            db.commit()

        last_update = 0.0
        last_percent = -1
        last_detail = None
        ranges = {
            "downloading": (2, 3), "extracting_audio": (5, 5),
            "transcribing": (10, 25), "analysing_audio": (35, 5),
            "rendering": (45, 50), "saving": (95, 4),
        }

        def metrics(stage: str, current: float, total: float | None, unit: str, detail: str) -> None:
            nonlocal last_update, last_percent, last_detail
            fraction = min(1.0, max(0.0, current / total)) if total and total > 0 else None
            percent = int(100 * fraction) if fraction is not None else -1
            now = time.monotonic()
            if job.status == stage and now - last_update < 1 and percent == last_percent and detail == last_detail:
                return
            ensure_active()
            if job.status != stage:
                job.status = stage
            job.step_current, job.step_total = current, total if total and total > 0 else None
            job.step_unit, job.step_detail = unit, detail
            if fraction is not None and stage in ranges:
                base, span = ranges[stage]
                job.progress = base + int(span * fraction)
            db.commit()
            last_update, last_percent, last_detail = now, percent, detail

        try:
            if job.api_key_required and not api_key:
                raise RuntimeError("Claude API key expired before this job started; submit it again")
            work_dir = storage.path_for(f"work/{job.id}/.keep").rsplit("/", 1)[0]
            out_dir = os.path.join(work_dir, "out")

            if job.source_key:
                source = storage.path_for(job.source_key)
            else:
                progress("downloading", 2)
                source = _download(job.source_url, work_dir, metrics=metrics)

            opts = ClipOptions(
                captions=job.want_captions, caption_style=job.caption_style, hook_title=job.hook_title,
                sfx=job.want_sfx, music=job.want_music, layout=job.layout,
                webcam=bool(job.want_webcam), webcam_mode=job.webcam_mode or "floating",
                webcam_position=job.webcam_position or "top",
                max_clips=job.max_clips, clip_seconds=job.clip_seconds, language=job.language, llm=job.llm,
                api_key=api_key,
            )
            result = process_video(source, work_dir, out_dir, opts, progress, metrics=metrics)
            ensure_active()

            db.query(Clip).filter(Clip.job_id == job.id).delete()
            for saved, c in enumerate(result.clips):
                metrics("saving", saved, len(result.clips), "clips", "Saving clips")
                ensure_active()
                key = f"outputs/{job.id}/clip_{c.index:02d}.mp4"
                storage.save(key, c.path)
                h = c.highlight
                db.add(Clip(
                    job_id=job.id, index=c.index, start_seconds=h.start, end_seconds=h.end,
                    title=h.title, category=h.category, score=h.score, reason=h.reason,
                    layout=c.layout, sfx=",".join(s.effect for s in h.sfx), output_key=key,
                ))
                metrics("saving", saved + 1, len(result.clips), "clips", "Saving clips")
            shutil.rmtree(out_dir, ignore_errors=True)
            job.warnings = "\n".join(result.warnings) or None
            job.llm_used = result.llm_used
            ensure_active()
            job.status, job.progress, job.error = "done", 100, None
            db.commit()
        except JobStopped:
            db.rollback()
            job.status = "cancelled"
            db.commit()
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            db.refresh(job, attribute_names=["cancel_requested"])
            if job.cancel_requested:
                job.status = "cancelled"
                db.commit()
                return
            job.status = "failed"
            job.error = (str(exc).replace(api_key, "[redacted]") if api_key else str(exc))[:2000]
            db.commit()
            raise RuntimeError(job.error) from None


def _download(url: str, work_dir: str, metrics=None) -> str:
    import yt_dlp

    template = os.path.join(work_dir, "source.%(ext)s")
    opts = {
        "outtmpl": template,
        "format": "bv*[vcodec^=avc1][height<=1080]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b",
        "merge_output_format": "mp4",
        "quiet": True,
        "noplaylist": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        sizes, labels, downloaded = {}, {}, {}
        if metrics:
            # Extract size metadata without downloading; the actual download is
            # still a single attempt, using the same format selection as before.
            try:
                info = ydl.extract_info(url, download=False) or {}
                for fmt in info.get("requested_formats") or [info]:
                    key = str(fmt.get("format_id") or "source")
                    sizes[key] = fmt.get("filesize") or fmt.get("filesize_approx") or 0
                    labels[key] = "Downloading audio" if fmt.get("vcodec") == "none" else "Downloading video"
            except Exception:  # no size metadata should not prevent the real download
                pass

            def on_progress(event):
                if event.get("status") not in ("downloading", "finished"):
                    return
                fmt = event.get("info_dict") or {}
                key = str(fmt.get("format_id") or "source")
                size = event.get("total_bytes") or event.get("total_bytes_estimate") or sizes.get(key) or 0
                sizes[key] = size
                amount = event.get("downloaded_bytes") or (size if event["status"] == "finished" else 0)
                downloaded[key] = max(downloaded.get(key, 0), amount)
                total = sum(sizes.values()) or None
                current = sum(downloaded.values())
                metrics("downloading", current, total, "bytes", labels.get(key) or
                        ("Downloading audio" if fmt.get("vcodec") == "none" else "Downloading video"))

            ydl.add_progress_hook(on_progress)
        info = ydl.extract_info(url, download=True)
        path = ydl.prepare_filename(info)
    mp4 = os.path.splitext(path)[0] + ".mp4"
    return mp4 if os.path.exists(mp4) else path


__all__ = ["run_job", "settings"]

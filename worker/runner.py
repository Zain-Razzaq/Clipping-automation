"""Queue job: wraps the plain pipeline with DB status updates and storage."""
import os
import shutil

from app.config import settings
from app.models import Clip, Job, SessionLocal
from pipeline.orchestrator import ClipOptions, process_video
from storage.base import get_storage


def run_job(job_id: str, api_key: str | None = None) -> None:
    storage = get_storage()
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        if job is None:
            return

        def progress(stage: str, pct: int) -> None:
            job.status, job.progress = stage, pct
            db.commit()

        try:
            if job.api_key_required and not api_key:
                raise RuntimeError("Claude API key expired before this job started; submit it again")
            work_dir = storage.path_for(f"work/{job.id}/.keep").rsplit("/", 1)[0]
            out_dir = os.path.join(work_dir, "out")

            if job.source_key:
                source = storage.path_for(job.source_key)
            else:
                progress("downloading", 2)
                source = _download(job.source_url, work_dir)

            opts = ClipOptions(
                captions=job.want_captions, caption_style=job.caption_style, hook_title=job.hook_title,
                sfx=job.want_sfx, music=job.want_music, layout=job.layout,
                max_clips=job.max_clips, clip_seconds=job.clip_seconds, language=job.language, llm=job.llm,
                api_key=api_key,
            )
            result = process_video(source, work_dir, out_dir, opts, progress)

            db.query(Clip).filter(Clip.job_id == job.id).delete()
            for c in result.clips:
                key = f"outputs/{job.id}/clip_{c.index:02d}.mp4"
                storage.save(key, c.path)
                h = c.highlight
                db.add(Clip(
                    job_id=job.id, index=c.index, start_seconds=h.start, end_seconds=h.end,
                    title=h.title, category=h.category, score=h.score, reason=h.reason,
                    layout=c.layout, sfx=",".join(s.effect for s in h.sfx), output_key=key,
                ))
            shutil.rmtree(out_dir, ignore_errors=True)
            job.warnings = "\n".join(result.warnings) or None
            job.llm_used = result.llm_used
            job.status, job.progress, job.error = "done", 100, None
            db.commit()
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            job.status = "failed"
            job.error = (str(exc).replace(api_key, "[redacted]") if api_key else str(exc))[:2000]
            db.commit()
            raise RuntimeError(job.error) from None


def _download(url: str, work_dir: str) -> str:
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
        info = ydl.extract_info(url, download=True)
        path = ydl.prepare_filename(info)
    mp4 = os.path.splitext(path)[0] + ".mp4"
    return mp4 if os.path.exists(mp4) else path


__all__ = ["run_job", "settings"]

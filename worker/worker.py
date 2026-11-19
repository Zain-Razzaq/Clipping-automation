"""ARQ schedules independent child processes, so stopping one video also stops its ffmpeg/Whisper work."""
import asyncio
import os
import signal
import sys

from arq.connections import RedisSettings

from app.config import settings
from app.models import Job, SessionLocal, init_db


def _job_state(job_id: str) -> tuple[str | None, bool]:
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        return (job.status, bool(job.cancel_requested)) if job else (None, False)


def _mark_cancelled(job_id: str) -> None:
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        if job and (job.cancel_requested or job.status in ("queued", "cancelling")):
            job.status = "cancelled"
            db.commit()


def _mark_failed(job_id: str, message: str) -> None:
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        if job and job.status not in ("done", "failed", "cancelled"):
            job.status = "cancelled" if job.cancel_requested or job.status == "cancelling" else "failed"
            if job.status == "failed":
                job.error = message
            db.commit()


def _job_command(job_id: str) -> list[str]:
    # Never put a user's API key in arguments or the environment.
    return [sys.executable, "-m", "worker.job_process", job_id]


async def _stop_process(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    # The whole process group contains yt-dlp's ffmpeg and any other subprocesses.
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        await asyncio.wait_for(proc.wait(), timeout=5)
    except asyncio.TimeoutError:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        await proc.wait()


async def process_job(ctx, job_id: str) -> None:
    # Each video has its own process, DB session, model and ffmpeg descendants.
    status, cancelled = await asyncio.to_thread(_job_state, job_id)
    if cancelled or status in ("cancelled", "cancelling"):
        await asyncio.to_thread(_mark_cancelled, job_id)
        return
    if status != "queued":
        return

    proc = await asyncio.create_subprocess_exec(*_job_command(job_id), start_new_session=True)
    try:
        while True:
            status, cancelled = await asyncio.to_thread(_job_state, job_id)
            if cancelled or status in ("cancelled", "cancelling"):
                await _stop_process(proc)
                await asyncio.to_thread(_mark_cancelled, job_id)
                return
            try:
                exit_code = await asyncio.wait_for(proc.wait(), timeout=0.5)
                break
            except asyncio.TimeoutError:
                continue
        status, cancelled = await asyncio.to_thread(_job_state, job_id)
        if cancelled or status == "cancelling":
            await asyncio.to_thread(_mark_cancelled, job_id)
        elif status not in ("done", "failed", "cancelled"):
            await asyncio.to_thread(_mark_failed, job_id, "Worker exited unexpectedly" if exit_code else "Worker exited without completing the job")
    finally:
        if proc.returncode is None:
            await _stop_process(proc)
            await asyncio.to_thread(_mark_failed, job_id, "Worker interrupted")


async def startup(ctx) -> None:
    init_db()


class WorkerSettings:
    functions = [process_job]
    on_startup = startup
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    job_timeout = 4 * 60 * 60
    max_jobs = 2  # two independent videos; further submissions wait in the queue
    max_tries = 1  # do not retry a failed video automatically

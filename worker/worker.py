import asyncio

from arq.connections import RedisSettings

from app.claude_keys import redis_key
from app.config import settings
from app.models import init_db
from worker.runner import run_job


async def process_job(ctx, job_id: str) -> None:
    # The pipeline is CPU-heavy blocking code: run it off the event loop so the
    # worker keeps heart-beating to Redis while a long video renders.
    key_name = redis_key(job_id)
    api_key = await ctx["redis"].get(key_name)
    if api_key:
        await ctx["redis"].delete(key_name)  # never retain after the worker claims the job
    await asyncio.to_thread(run_job, job_id, api_key.decode() if api_key else None)


async def startup(ctx) -> None:
    init_db()


class WorkerSettings:
    functions = [process_job]
    on_startup = startup
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    job_timeout = 4 * 60 * 60  # a 2 h source can take a while on CPU; default (300 s) would kill it
    max_jobs = 1  # one video at a time: whisper + x264 already use every core
    max_tries = 1  # failures are recorded on the job; don't silently re-run a 30-min render

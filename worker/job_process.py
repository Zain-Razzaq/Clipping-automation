"""One video per process; launched by the ARQ worker with only its job ID."""
import sys

from redis import Redis

from app.claude_keys import redis_key
from app.config import settings
from worker.runner import run_job


def main(job_id: str) -> None:
    # Atomic consume prevents a cancelled queued job from retaining its key.
    with Redis.from_url(settings.redis_url) as redis:
        key = redis.getdel(redis_key(job_id))
    run_job(job_id, key.decode() if key else None)


if __name__ == "__main__":
    main(sys.argv[1])

import os
import re
import shutil

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from app.claude_keys import KEY_TTL_SECONDS, redis_key, require_secure_transport, verify_api_key

from app.config import settings
from app.models import Clip, Job, SessionLocal
from app.schemas import ClipOut, JobCreateResponse, JobOut
from pipeline.captions import STYLES
from pipeline.captions.styles import style_previews
from pipeline.highlights.providers import connected_ids, default_provider, list_providers
from storage.base import get_storage

router = APIRouter(tags=["jobs"])
LAYOUTS = {"auto", "crop", "blur"}


class ClaudeKeyRequest(BaseModel):
    api_key: str


@router.post("/claude/verify")
def verify_claude(body: ClaudeKeyRequest, request: Request):
    require_secure_transport(request)
    verify_api_key(body.api_key.strip())
    return JSONResponse({"connected": True}, headers={"Cache-Control": "no-store"})


@router.get("/options")
def options(refresh: bool = False):
    providers = list_providers(refresh=refresh)
    return {"caption_styles": sorted(STYLES), "style_previews": style_previews(),
            "layouts": sorted(LAYOUTS),
            "llms": [p.to_dict() for p in providers],
            "defaults": {"caption_style": settings.caption_style, "layout": settings.layout,
                         "max_clips": settings.max_clips_per_job, "clip_seconds": settings.clip_duration_seconds,
                         "llm": default_provider()}}


@router.post("/jobs", response_model=JobCreateResponse)
async def create_job(
    request: Request,
    source_url: str | None = Form(None),
    file: UploadFile | None = File(None),
    captions: bool = Form(True),
    caption_style: str = Form(settings.caption_style),
    hook_title: bool = Form(True),
    sfx: bool = Form(True),
    music: bool = Form(False),
    webcam: bool = Form(False),
    webcam_mode: str = Form("floating"),
    webcam_position: str = Form("top"),
    layout: str = Form(settings.layout),
    max_clips: int = Form(settings.max_clips_per_job),
    clip_seconds: int = Form(settings.clip_duration_seconds),
    language: str | None = Form(None),
    llm: str | None = Form(None),
    anthropic_api_key: str | None = Form(None),
):
    key = (anthropic_api_key or "").strip()
    if key:
        require_secure_transport(request)
        if llm not in (None, "anthropic_api"):
            raise HTTPException(400, "Select Claude API to use your own key")
        verify_api_key(key)
        llm = "anthropic_api"
    has_file = file is not None and bool(file.filename)
    if not source_url and not has_file:
        raise HTTPException(400, "Provide a source_url or upload a file")
    if caption_style not in STYLES:
        raise HTTPException(400, f"caption_style must be one of {sorted(STYLES)}")
    if layout not in LAYOUTS:
        raise HTTPException(400, f"layout must be one of {sorted(LAYOUTS)}")
    if webcam and layout != "crop":
        raise HTTPException(400, "Streamer webcam is available only with crop framing")
    if webcam_mode not in {"floating", "split"}:
        raise HTTPException(400, "webcam_mode must be floating or split")
    if webcam_position not in {"top", "bottom"}:
        raise HTTPException(400, "webcam_position must be top or bottom")
    llm = llm or None
    if llm and llm not in connected_ids() and not (llm == "anthropic_api" and key):
        raise HTTPException(400, f"llm '{llm}' is not connected. Connected: {connected_ids()}")

    job = Job(
        source_url=source_url or None, want_captions=captions, caption_style=caption_style,
        hook_title=hook_title, want_sfx=sfx, want_music=music, want_webcam=webcam,
        webcam_mode=webcam_mode, webcam_position=webcam_position, layout=layout,
        max_clips=max(1, min(max_clips, 15)), clip_seconds=max(10, min(clip_seconds, 90)),
        language=(language or "").strip().lower()[:5] or None, llm=llm,
        api_key_required=bool(key),
    )
    with SessionLocal() as db:
        db.add(job)
        db.commit()
        if file is not None and file.filename:
            safe = re.sub(r"[^A-Za-z0-9._-]", "_", file.filename)[-80:]
            storage_key = f"uploads/{job.id}/{safe}"
            dest = get_storage().path_for(storage_key)
            with open(dest, "wb") as out:
                shutil.copyfileobj(file.file, out, length=8 * 1024 * 1024)
            job.source_key = storage_key
            db.commit()

    if key:
        await request.app.state.arq.set(redis_key(job.id), key, ex=KEY_TTL_SECONDS)
    try:
        await request.app.state.arq.enqueue_job("process_job", job.id)
    except Exception:
        if key:
            await request.app.state.arq.delete(redis_key(job.id))
        raise
    return JobCreateResponse(job_id=job.id, status=job.status)


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(limit: int = 50, offset: int = 0):
    with SessionLocal() as db:
        return (db.query(Job).order_by(Job.created_at.desc(), Job.id.desc())
                .offset(max(0, offset)).limit(max(1, min(limit, 100))).all())

@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
async def cancel_job(job_id: str, request: Request):
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        if job is None:
            raise HTTPException(404, "Job not found")
        if job.status in ("done", "failed"):
            raise HTTPException(409, "This job has already finished")
        if job.status not in ("cancelled", "cancelling"):
            job.cancel_requested = True
            job.status = "cancelled" if job.status == "queued" else "cancelling"
            db.commit()
        status = JobOut.model_validate(job)
    # Discard a per-job Claude key if the worker has not claimed it yet.
    await request.app.state.arq.delete(redis_key(job_id))
    return status


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: str):
    with SessionLocal() as db:
        job = db.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@router.get("/jobs/{job_id}/clips", response_model=list[ClipOut])
def list_clips(job_id: str):
    with SessionLocal() as db:
        if not db.get(Job, job_id):
            raise HTTPException(404, "Job not found")
        clips = db.query(Clip).filter(Clip.job_id == job_id).order_by(Clip.index).all()
    out = []
    for c in clips:
        item = ClipOut.model_validate(c)
        item.url = f"/clips/{c.id}/file"
        out.append(item)
    return out


@router.get("/clips/{clip_id}/file")
def clip_file(clip_id: str, download: bool = False):
    with SessionLocal() as db:
        clip = db.get(Clip, clip_id)
    if not clip:
        raise HTTPException(404, "Clip not found")
    path = get_storage().path_for(clip.output_key)
    if not os.path.exists(path):
        raise HTTPException(404, "Clip file missing")
    name = f"clip_{clip.index:02d}.mp4"
    return FileResponse(path, media_type="video/mp4", filename=name if download else None)

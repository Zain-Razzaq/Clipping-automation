// /job/:id loads exactly one job; its clips never render on the home page.
const jobId = decodeURIComponent(location.pathname.split('/').filter(Boolean).pop() || '');
const el = id => document.getElementById(id);
let currentJob = null;
let clipsLoaded = false;

function setting(label, value) {
  return `<div class="rounded-xl border border-neutral-800 bg-neutral-900/60 p-4">
    <p class="text-xs uppercase tracking-widest text-neutral-500">${jobUi.escapeHtml(label)}</p>
    <p class="mt-1 text-sm font-semibold text-neutral-200">${jobUi.escapeHtml(value)}</p>
  </div>`;
}

function showSettings(job) {
  el('job-settings').innerHTML = [
    setting('Framing', ({ crop: 'Crop', blur: 'Full frame + blur', auto: 'Auto speaker tracking' })[job.layout] || job.layout),
    setting('Streamer webcam', job.want_webcam ?
      (job.webcam_mode === 'split' ? `Split · ${job.webcam_position}` : 'Floating corner') : 'Off'),
    setting('Captions', job.want_captions ? job.caption_style : 'Off'),
    setting('Hook title', job.hook_title ? 'On' : 'Off'),
    setting('Sound effects', job.want_sfx ? 'On' : 'Off'),
    setting('Background music', job.want_music ? 'On' : 'Off'),
    setting('Clip target', `${job.max_clips} clips · ${job.clip_seconds}s each`),
    setting('Picker', job.llm_used || job.llm || 'Automatic'),
    setting('Language', job.language || 'Auto-detect'),
  ].join('');
}

function showJob(job) {
  currentJob = job;
  el('job-source').textContent = job.source_url || 'Uploaded video';
  el('job-identity').textContent = `${jobUi.date(job.created_at)} · ${job.id}`;
  el('job-status').textContent = jobUi.status(job);
  const active = jobUi.isActive(job);
  const badge = el('job-status');
  badge.className = `rounded-full border px-3 py-1 text-xs font-bold uppercase tracking-wider ${
    job.status === 'done' ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300' :
      job.status === 'failed' ? 'border-red-500/40 bg-red-500/10 text-red-300' :
        active ? 'border-yellow-300/40 bg-yellow-300/10 text-yellow-300' :
          'border-neutral-700 bg-neutral-800 text-neutral-300'}`;
  const step = formatStepProgress(job);
  el('job-stage').textContent = jobUi.status(job);
  el('job-percent').textContent = job.status === 'done' ? '100%' :
    job.status === 'queued' ? 'Waiting' : active ? (step.percent === null ? 'Working…' : `${step.percent}%`) : '';
  const bar = el('job-bar');
  bar.style.width = job.status === 'done' ? '100%' : !active || job.status === 'queued' ? '0%' :
    step.percent === null ? '100%' : `${step.percent}%`;
  bar.classList.toggle('animate-pulse', active && step.percent === null && job.status !== 'queued');
  bar.classList.toggle('opacity-50', active && step.percent === null && job.status !== 'queued');
  el('job-step').textContent = job.step_detail || (job.status === 'queued' ? 'Waiting for a worker' : '');
  el('job-overall').textContent = active && job.status !== 'queued'
    ? `${step.amount || 'Current step running'} · Overall job about ${job.progress}%` : '';
  const message = el('job-message');
  message.textContent = job.error || job.warnings || (job.status === 'cancelled' ? 'Stopped by user.' : '');
  message.classList.toggle('hidden', !message.textContent);
  message.classList.toggle('border-red-500/30', !!job.error);
  message.classList.toggle('text-red-300', !!job.error);
  message.classList.toggle('border-amber-500/30', !job.error);
  message.classList.toggle('text-amber-300', !job.error);
  const stop = el('stop-job');
  stop.classList.toggle('hidden', !active || !!job.cancel_requested);
  stop.disabled = !active || !!job.cancel_requested;
  showSettings(job);
  if (!active && !clipsLoaded) loadClips();
}

async function loadJob() {
  try {
    const response = await fetch(`/jobs/${encodeURIComponent(jobId)}`, { cache: 'no-store' });
    if (!response.ok) throw new Error(response.status === 404 ? 'Job not found' : 'Could not load this job');
    showJob(await response.json());
  } catch (error) {
    if (!currentJob) {
      el('job-source').textContent = error.message;
      el('job-status').textContent = 'Unavailable';
      el('job-settings').innerHTML = '';
      el('job-videos').innerHTML = '<p class="text-sm text-neutral-500">No clips to show.</p>';
    } else {
      el('job-step').textContent = `${error.message}. Retrying…`;
    }
  }
}

function seconds(value) {
  const num = Number(value);
  return Number.isFinite(num) ? `${num.toFixed(1)}s` : '—';
}

async function loadClips() {
  try {
    const response = await fetch(`/jobs/${encodeURIComponent(jobId)}/clips`);
    if (!response.ok) throw new Error('Could not load clips');
    const clips = await response.json();
    el('job-clips-count').textContent = `${clips.length} ${clips.length === 1 ? 'clip' : 'clips'}`;
    el('job-videos').innerHTML = clips.length ? clips.map(clip => `<article class="overflow-hidden rounded-2xl border border-neutral-800 bg-neutral-900">
      <video src="${jobUi.escapeHtml(clip.url)}" controls playsinline preload="metadata" class="aspect-[9/16] w-full bg-black"></video>
      <div class="space-y-2 p-4">
        <div class="flex flex-wrap items-center justify-between gap-2 text-xs text-neutral-400"><span class="rounded-full bg-neutral-800 px-2 py-1 uppercase tracking-wider">${jobUi.escapeHtml(clip.category || 'Clip')} #${jobUi.escapeHtml(clip.index)}</span><span>${seconds(clip.start_seconds)}–${seconds(clip.end_seconds)}</span></div>
        <h3 class="font-semibold leading-snug">${jobUi.escapeHtml(clip.title || `Clip ${clip.index}`)}</h3>
        ${clip.reason ? `<p class="text-sm text-neutral-400">${jobUi.escapeHtml(clip.reason)}</p>` : ''}
        <div class="flex items-center justify-between gap-2 pt-2 text-xs"><span class="text-neutral-500">${jobUi.escapeHtml(clip.layout || '')}${clip.score == null ? '' : ` · ${jobUi.escapeHtml(clip.score)}/10`}</span><a href="${jobUi.escapeHtml(clip.url)}?download=true" class="font-semibold text-yellow-300 hover:underline">Download MP4 ↗</a></div>
      </div>
    </article>`).join('') : `<p class="text-sm text-neutral-500">${currentJob?.status === 'done'
      ? 'No clips were saved for this job.' : 'No clips were created.'}</p>`;
    clipsLoaded = true;
  } catch (error) {
    el('job-videos').textContent = `${error.message}. Retrying…`;
  }
}

el('stop-job').addEventListener('click', async () => {
  if (!confirm('Stop processing this video?')) return;
  el('stop-job').disabled = true;
  try {
    const response = await fetch(`/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST' });
    const body = await response.json();
    if (!response.ok) throw new Error(body.detail || 'Could not stop job');
    await loadJob(); // verify the persisted status, not just the POST response
  } catch (error) {
    el('job-step').textContent = error.message;
    el('stop-job').disabled = false;
  }
});

loadJob();
setInterval(() => {
  if (document.hidden) return;
  if (!currentJob || jobUi.isActive(currentJob)) loadJob();
  else if (!clipsLoaded) loadClips();
}, 3000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) loadJob(); });

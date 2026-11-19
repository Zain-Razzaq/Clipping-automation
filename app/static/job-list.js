// The home page is a compact index. Clips and full progress live on /job/:id.
let jobsCache = [];
let jobsRefreshing = false;
let jobsFilter = new URLSearchParams(location.search).get('filter') === 'active' ? 'active' : 'all';

function renderJobList() {
  const activeCount = jobsCache.filter(jobUi.isActive).length;
  $('job-all-count').textContent = jobsCache.length;
  $('job-active-count').textContent = activeCount;
  for (const filter of ['all', 'active']) {
    const button = $(`job-filter-${filter}`);
    const selected = jobsFilter === filter;
    button.setAttribute('aria-pressed', String(selected));
    button.classList.toggle('border-yellow-300', selected);
    button.classList.toggle('bg-yellow-300/10', selected);
    button.classList.toggle('text-yellow-300', selected);
    button.classList.toggle('border-neutral-700', !selected);
    button.classList.toggle('text-neutral-400', !selected);
  }
  const visible = jobUi.visibleJobs(jobsCache, jobsFilter);
  if (!visible.length) {
    $('job-list').innerHTML = `<p class="rounded-xl border border-neutral-800 p-5 text-sm text-neutral-400">${jobsFilter === 'active'
      ? 'No active jobs right now. Switch to All to see completed jobs.'
      : 'No jobs yet. Submit a video above to get started.'}</p>`;
    return;
  }
  $('job-list').innerHTML = visible.map(job => {
    const active = jobUi.isActive(job);
    const step = active ? formatStepProgress(job) : null;
    const label = jobUi.status(job);
    const badge = job.status === 'done' ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
      : job.status === 'failed' ? 'border-red-500/40 bg-red-500/10 text-red-300'
      : active ? 'border-yellow-300/40 bg-yellow-300/10 text-yellow-300'
      : 'border-neutral-700 bg-neutral-800 text-neutral-300';
    const progress = job.status === 'queued' ? 'Waiting' :
      !active ? '' : step.percent === null ? 'Working…' : `${step.percent}%`;
    const detail = job.status === 'failed' ? job.error :
      active ? (job.step_detail || (job.status === 'queued' ? 'Waiting for a worker' : 'Processing video')) :
        job.status === 'done' ? 'Clips ready to watch' : '';
    return `<a href="${jobUi.escapeHtml(jobUi.jobPath(job.id))}"
      class="group block rounded-xl border border-neutral-800 bg-neutral-900/60 px-4 py-4 transition hover:border-yellow-300/50 hover:bg-neutral-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-yellow-300 sm:px-5"
      aria-label="View job ${jobUi.escapeHtml(job.id)}">
      <div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div class="min-w-0 flex-1">
          <h3 class="truncate font-semibold text-neutral-100 group-hover:text-yellow-300" title="${jobUi.escapeHtml(job.source_url || 'Uploaded video')}">${jobUi.source(job)}</h3>
          <p class="mt-1 text-xs text-neutral-500">${jobUi.escapeHtml(jobUi.date(job.created_at))} · ${jobUi.escapeHtml(job.id.slice(0, 8))}</p>
        </div>
        <span class="rounded-full border px-3 py-1 text-xs font-semibold ${badge}">${jobUi.escapeHtml(label)}</span>
      </div>
      <div class="mt-3 flex items-center justify-between gap-3 text-xs text-neutral-400">
        <span class="min-w-0 truncate">${jobUi.escapeHtml(detail || 'View details')}</span>
        <span class="shrink-0 font-semibold tabular-nums text-neutral-300">${progress || (job.status === 'done' ? 'View clips' : 'View details')} <span class="text-yellow-300">→</span></span>
      </div>
      ${active && job.status !== 'queued' ? `<div class="mt-3 h-1 overflow-hidden rounded-full bg-neutral-800"><div class="h-full bg-yellow-300 ${step.percent === null ? 'w-full animate-pulse opacity-50' : ''}" style="${step.percent === null ? '' : `width:${Math.max(0, Math.min(100, step.percent))}%`}"></div></div>` : ''}
    </a>`;
  }).join('');
}

async function refreshJobs() {
  if (jobsRefreshing) return;
  jobsRefreshing = true;
  try {
    const jobs = [];
    let offset = 0;
    while (true) {
      const response = await fetch(`/jobs?limit=100&offset=${offset}`, { cache: 'no-store' });
      if (!response.ok) throw new Error('Could not load jobs');
      const page = await response.json();
      if (!Array.isArray(page)) throw new Error('Invalid jobs response');
      jobs.push(...page);
      if (page.length < 100) break;
      offset += page.length;
    }
    jobsCache = [...new Map(jobs.map(job => [job.id, job])).values()];
    renderJobList();
    if ($('jobs-message').textContent === 'Could not load jobs') $('jobs-message').textContent = '';
  } catch (error) {
    $('jobs-message').textContent = error.message;
    if (!jobsCache.length) $('job-list').innerHTML = '<p class="text-sm text-neutral-500">Could not load jobs. Retrying…</p>';
  } finally {
    jobsRefreshing = false;
  }
}

for (const filter of ['all', 'active']) {
  $(`job-filter-${filter}`).addEventListener('click', () => {
    jobsFilter = filter;
    const url = new URL(location.href);
    if (filter === 'active') url.searchParams.set('filter', 'active');
    else url.searchParams.delete('filter');
    history.replaceState(null, '', url);
    renderJobList();
  });
}
refreshJobs();
setInterval(() => { if (!document.hidden) refreshJobs(); }, 5000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshJobs(); });

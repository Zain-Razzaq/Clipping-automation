// Shared, presentation-only job helpers. API remains the source of truth.
const jobUi = (() => {
  const finished = new Set(['done', 'failed', 'cancelled']);
  const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[char]));
  const isActive = job => !finished.has(job.status);
  const visibleJobs = (jobs, filter) => filter === 'active' ? jobs.filter(isActive) : jobs;
  const jobPath = id => `/job/${encodeURIComponent(id)}`;
  function source(job) {
    const original = job.source_url || 'Uploaded video';
    try {
      const url = new URL(original);
      const host = url.hostname.replace(/^www\./, '');
      const id = host === 'youtu.be' ? url.pathname.slice(1).split('/')[0] :
        host === 'youtube.com' && url.pathname === '/watch' ? url.searchParams.get('v') : null;
      if (id) return escapeHtml(`YouTube · ${id}`);
    } catch { /* Uploaded video or non-URL source. */ }
    return escapeHtml(original);
  }
  function date(value) {
    if (!value) return 'Unknown date';
    const parsed = new Date(value + (/[zZ]|[+-]\d\d:?\d\d$/.test(value) ? '' : 'Z'));
    return Number.isNaN(parsed.getTime()) ? 'Unknown date' : parsed.toLocaleString();
  }
  function status(job) {
    if (job.cancel_requested && isActive(job)) return 'Stopping';
    return ({ done: 'Completed', failed: 'Failed', cancelled: 'Stopped',
      queued: 'Queued', cancelling: 'Stopping' }[job.status] || job.status.replaceAll('_', ' '));
  }
  return { escapeHtml, isActive, visibleJobs, jobPath, source, date, status };
})();
if (typeof module !== 'undefined') module.exports = jobUi;

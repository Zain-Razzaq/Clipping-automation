/* Measured per-stage progress. Unknown totals stay indeterminate. */
function formatBytes(value) {
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let size = Math.max(0, value || 0);
  let unit = 0;
  while (size >= 1000 && unit < units.length - 1) { size /= 1000; unit++; }
  return `${size.toFixed(unit === 0 || size >= 10 ? 0 : 1)} ${units[unit]}`;
}

function formatTime(value) {
  const seconds = Math.max(0, Math.floor(value || 0));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

function formatStepProgress(job) {
  const current = Number.isFinite(job.step_current) ? Math.max(0, job.step_current) : 0;
  const total = Number.isFinite(job.step_total) && job.step_total > 0 ? job.step_total : null;
  const percent = total ? Math.min(100, Math.round(current / total * 100)) : null;
  let amount = 'Working…';
  if (job.step_unit === 'bytes')
    amount = total ? `${formatBytes(current)} / ${formatBytes(total)}`
      : `${formatBytes(current)} downloaded · total unknown`;
  else if (total && job.step_unit === 'seconds')
    amount = `${formatTime(current)} / ${formatTime(total)} of audio`;
  else if (total && job.step_unit === 'clips')
    amount = `${current.toFixed(1).replace(/\.0$/, '')} / ${total} clips`;
  else if (total && job.step_unit === 'windows')
    amount = `${Math.floor(current).toLocaleString()} / ${Math.floor(total).toLocaleString()} audio windows`;
  return { percent, amount };
}

if (typeof module !== 'undefined') module.exports = { formatStepProgress };

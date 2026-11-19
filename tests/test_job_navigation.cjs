const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.join(__dirname, '..', 'app', 'static');
const ui = require(path.join(root, 'job-ui.js'));

test('Active shows queued and in-progress jobs but excludes finished jobs', () => {
  const jobs = ['queued', 'downloading', 'rendering', 'cancelling', 'done', 'failed', 'cancelled']
    .map((status, index) => ({ id: String(index), status }));
  assert.deepEqual(ui.visibleJobs(jobs, 'active').map(j => j.status),
    ['queued', 'downloading', 'rendering', 'cancelling']);
  assert.deepEqual(ui.visibleJobs(jobs, 'all'), jobs);
});

test('job details have a direct URL and source text is escaped', () => {
  assert.equal(ui.jobPath('abc/def'), '/job/abc%2Fdef');
  assert.equal(ui.source({ source_url: '<script>alert(1)</script>' }),
    '&lt;script&gt;alert(1)&lt;/script&gt;');
  assert.equal(ui.source({ source_url: null }), 'Uploaded video');
});

test('YouTube jobs show a recognizable video ID instead of an indistinguishable truncated URL', () => {
  assert.equal(ui.source({ source_url: 'https://www.youtube.com/watch?v=iPPPIkvP2sA&t=24' }),
    'YouTube · iPPPIkvP2sA');
  assert.equal(ui.source({ source_url: 'https://youtu.be/1GtrjKhSwzM?si=shared' }),
    'YouTube · 1GtrjKhSwzM');
});

test('home opens on the job list while creation stays behind New job', () => {
  const home = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
  const app = fs.readFileSync(path.join(root, 'app.js'), 'utf8');
  assert.ok(home.indexOf('<section id="jobs"') < home.indexOf('<form id="form"'));
  assert.match(home, /id="new-job-panel" class="hidden/);
  assert.match(home, /id="new-job-button"/);
  assert.match(app, /new-job-button.*addEventListener\('click'/);
});

test('main page uses only compact job rows and detail page owns clip videos', () => {
  const home = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
  const list = fs.readFileSync(path.join(root, 'job-list.js'), 'utf8');
  const detail = fs.readFileSync(path.join(root, 'job.html'), 'utf8');
  const detailScript = fs.readFileSync(path.join(root, 'job-detail.js'), 'utf8');
  assert.match(home, /id="job-filter-active"/);
  assert.match(home, /id="job-filter-all"/);
  assert.doesNotMatch(list, /<video\b/);
  assert.match(list, /jobUi\.jobPath\(job\.id\)/);
  assert.match(detail, /id="job-videos"/);
  assert.match(detailScript, /<video\b/);
  assert.match(detailScript, /\/jobs\/\$\{encodeURIComponent\(jobId\)\}\/clips/);
});

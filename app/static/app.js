const $ = (id) => document.getElementById(id);
const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
}[c]));
let llmNames = {};
let optionsData = null;
let claudeKey = ''; // tab memory only: never localStorage, URL, cookie, or job database

function renderStyles(options) {
  const examples = {
    hormozi: ['THIS CHANGES', 'EVERYTHING', 'Big, punchy words'],
    beast: ['WAIT FOR', 'THIS!', 'Playful bounce'],
    neon: ['THE BIG', 'REVEAL', 'Tall neon glow'],
    karaoke: ['SING IT', 'WITH ME', 'Colour follows speech'],
    minimal: ['A moment', 'to remember', 'Quiet and clean'],
    cinematic: ['THE FINAL', 'MOMENT', 'Bold film-title type'],
    editorial: ['A story', 'worth telling', 'Warm serif type'],
    marker: ['YOU WON’T', 'BELIEVE IT', 'Hand-drawn energy'],
    terminal: ['SYSTEM', 'ONLINE_', 'Tech / gaming'],
  };
  $('style-cards').innerHTML = options.caption_styles.map((name) => {
    const s = options.style_previews[name];
    const [first, second, description] = examples[name];
    return `<label class="block cursor-pointer">
      <input type="radio" class="peer sr-only" name="caption_style" value="${escapeHtml(name)}" ${name === options.defaults.caption_style ? 'checked' : ''} />
      <div class="overflow-hidden rounded-xl border border-neutral-700 bg-neutral-900 transition peer-checked:border-yellow-300 peer-checked:ring-2 peer-checked:ring-yellow-300/60 peer-focus-visible:ring-2 peer-focus-visible:ring-yellow-200 hover:border-neutral-400">
        <div class="flex h-32 flex-col items-center justify-center bg-gradient-to-b from-slate-800 via-neutral-800 to-neutral-950 px-2 text-center leading-tight">
          <span class="text-[25px] text-white [text-shadow:2px_3px_0_#000]" style="font-family: '${escapeHtml(s.font)}'">${first}</span>
          <span class="text-[26px] [text-shadow:2px_3px_0_#000]" style="font-family: '${escapeHtml(s.font)}'; color: ${escapeHtml(s.highlight)}">${second}</span>
        </div>
        <div class="flex items-center justify-between gap-1 px-3 py-2 text-xs"><b class="capitalize">${escapeHtml(name)}</b><span class="text-[10px] text-neutral-400">${description}</span></div>
      </div>
    </label>`;
  }).join('');
}

async function loadOptions(refresh = false) {
  try {
    const response = await fetch('/options' + (refresh ? '?refresh=true' : ''));
    if (!response.ok) throw new Error('Could not load options');
    const options = await response.json();
    const previous = document.querySelector('[name="llm"]')?.value;
    optionsData = options;
    renderStyles(options);
    renderAI(options.llms, previous || options.defaults.llm);
  } catch (error) {
    $('ai-list').textContent = error.message;
  }
}

function renderAI(llms, preferred) {
  const providers = llms.map(p => {
    if (p.id === 'anthropic_api' && claudeKey)
      return { ...p, connected: true, detail: 'Your Console API key · pay-as-you-go' };
    if (p.id === 'claude')
      return { ...p, name: 'Claude (server)', detail: p.connected ? 'Operator account · not an end-user login' : 'Operator setup only · connect your Console key below' };
    if (p.id === 'codex')
      return { ...p, name: 'Codex (server)', detail: p.detail + ' · operator account' };
    return p;
  });
  llmNames = Object.fromEntries(providers.map(p => [p.id, p.name]));
  $('ai-list').innerHTML = providers.filter(p => p.is_ai).map(p => `
    <div class="rounded-lg border ${p.connected ? 'border-emerald-500/40 bg-emerald-500/5' : 'border-neutral-800'} px-3 py-2">
      <div class="flex items-center gap-2 font-semibold">
        <span class="h-2 w-2 rounded-full ${p.connected ? 'bg-emerald-400' : 'bg-neutral-600'}"></span>${escapeHtml(p.name)}
        <span class="ml-auto text-[10px] uppercase tracking-widest ${p.connected ? 'text-emerald-300' : 'text-neutral-500'}">${p.connected ? 'connected' : 'off'}</span>
      </div>
      <p class="mt-1 text-xs text-neutral-400">${escapeHtml(p.detail)}</p>
    </div>`).join('');

  const usable = providers.filter(p => p.connected);
  const usableAI = usable.filter(p => p.is_ai);
  if (usableAI.length >= 2) {
    $('ai-choice').innerHTML = `<label class="text-xs text-neutral-400">Clip picker
      <select name="llm" class="mt-1 w-full rounded-lg border border-neutral-700 bg-neutral-950 px-3 py-2 text-sm text-neutral-100">
        ${usable.map(p => `<option value="${p.id}" ${p.id === preferred ? 'selected' : ''}>${escapeHtml(p.name)}: ${escapeHtml(p.detail)}</option>`).join('')}
      </select></label>`;
  } else if (usableAI.length === 1) {
    $('ai-choice').innerHTML = `<input type="hidden" name="llm" value="${usableAI[0].id}" />
      <p class="text-xs text-emerald-300">Clips will be picked by <b>${escapeHtml(usableAI[0].name)}</b>.</p>`;
  } else {
    $('ai-choice').innerHTML = `<input type="hidden" name="llm" value="builtin" />
      <p class="text-xs text-amber-300">No AI connected. Using the built-in picker.</p>`;
  }
  $('disconnect-claude').classList.toggle('hidden', !claudeKey);
  $('connect-claude').textContent = claudeKey ? 'Claude API connected · manage' : 'Connect your Claude API key';
}

$('connect-claude').addEventListener('click', () => $('claude-panel').classList.toggle('hidden'));
$('verify-claude').addEventListener('click', async () => {
  const input = $('claude-key');
  const key = input.value.trim();
  const button = $('verify-claude');
  if (!key) { $('claude-message').textContent = 'Enter a Claude Console API key first.'; return; }
  if (location.protocol !== 'https:' && !['localhost', '127.0.0.1', '::1'].includes(location.hostname)) {
    $('claude-message').textContent = 'Open this site over HTTPS before entering an API key.';
    return;
  }
  button.disabled = true;
  $('claude-message').textContent = 'Checking key with Anthropic…';
  try {
    const response = await fetch('/claude/verify', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ api_key: key }), cache: 'no-store',
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body.detail || 'Could not connect');
    claudeKey = key;
    input.value = '';
    $('claude-message').textContent = 'Connected for this tab. Claude API is now selectable below.';
    if (optionsData) renderAI(optionsData.llms, 'anthropic_api');
  } catch (error) {
    $('claude-message').textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
$('disconnect-claude').addEventListener('click', () => {
  claudeKey = '';
  $('claude-key').value = '';
  $('claude-message').textContent = 'Key removed from this tab.';
  if (optionsData) renderAI(optionsData.llms, optionsData.defaults.llm);
});
$('refresh-ai').addEventListener('click', () => loadOptions(true));
loadOptions();

$('form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.target;
  const data = new FormData(form);
  ['captions', 'hook_title', 'sfx', 'music'].forEach(k => data.set(k, form.elements.namedItem(k).checked));
  if (!form.elements.namedItem('file').files.length) data.delete('file');
  if (!data.get('language')) data.delete('language');
  if (claudeKey && data.get('llm') === 'anthropic_api') data.set('anthropic_api_key', claudeKey);
  $('go').disabled = true;
  $('clips').innerHTML = '';
  $('msg').textContent = '';
  $('status').classList.remove('hidden');
  try {
    const response = await fetch('/jobs', { method: 'POST', body: data });
    const body = await response.json();
    if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'Could not start job');
    poll(body.job_id);
  } catch (error) {
    $('msg').textContent = error.message;
    $('go').disabled = false;
  }
});

async function poll(id) {
  try {
    const job = await (await fetch(`/jobs/${id}`)).json();
    $('stage').textContent = job.status.replace('_', ' ');
    $('pct').textContent = job.progress + '%';
    $('bar').style.width = job.progress + '%';
    if (job.status === 'failed') { $('msg').textContent = job.error; $('go').disabled = false; return; }
    if (job.status === 'done') {
      $('stage').textContent = `done · picked by ${llmNames[job.llm_used] ?? job.llm_used}`;
      if (job.warnings) { $('msg').classList.replace('text-red-400', 'text-amber-300'); $('msg').textContent = job.warnings; }
      return showClips(id);
    }
    setTimeout(() => poll(id), 2000);
  } catch (error) {
    $('msg').textContent = error.message;
    $('go').disabled = false;
  }
}

async function showClips(id) {
  const clips = await (await fetch(`/jobs/${id}/clips`)).json();
  $('clips').innerHTML = clips.map(c => `
    <article class="overflow-hidden rounded-2xl border border-neutral-800 bg-neutral-900">
      <video src="${escapeHtml(c.url)}" controls playsinline class="aspect-[9/16] w-full bg-black"></video>
      <div class="space-y-1 p-4">
        <div class="flex items-center justify-between">
          <span class="rounded-full bg-neutral-800 px-2 py-0.5 text-[10px] uppercase tracking-widest text-neutral-300">${escapeHtml(c.category)}</span>
          <span class="text-xs font-bold text-yellow-300">${escapeHtml(c.score)}/10</span>
        </div>
        <h3 class="font-bold leading-snug">${escapeHtml(c.title)}</h3>
        <p class="text-xs text-neutral-400">${escapeHtml(c.reason)}</p>
        <a href="${escapeHtml(c.url)}?download=true" class="inline-block pt-2 text-xs font-semibold text-yellow-300 hover:underline">Download</a>
      </div>
    </article>`).join('');
  $('go').disabled = false;
}

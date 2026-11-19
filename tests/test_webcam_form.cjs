const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.join(__dirname, '..', 'app', 'static');
const html = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
const script = fs.readFileSync(path.join(root, 'app.js'), 'utf8');
const controls = fs.existsSync(path.join(root, 'webcam-controls.js'))
  ? fs.readFileSync(path.join(root, 'webcam-controls.js'), 'utf8') : '';

test('webcam has its own unchecked toggle beside the other options', () => {
  assert.match(html, /<input[^>]*type="checkbox"[^>]*name="webcam"[^>]*>\s*Streamer webcam/);
  assert.doesNotMatch(html, /name="webcam"[^>]*checked/);
  assert.match(html, /<option value="auto">Auto \(speaker tracking\)<\/option>/);
});

test('form submits explicit webcam true or false only for crop framing', () => {
  assert.match(script, /\['captions', 'hook_title', 'sfx', 'music'\]\.forEach/);
  assert.match(script, /data\.set\('webcam', .*layout.*crop/);
});

test('webcam control is hidden and reset outside crop framing', () => {
  assert.match(html, /id="webcam-option"[^>]*hidden/);
  assert.match(script, /function updateWebcamVisibility\(/);
  assert.match(script, /webcam\.checked = false/);
  assert.match(script, /webcam\.disabled = !isCrop/);
  assert.match(script, /namedItem\('layout'\)\.addEventListener\('change', updateWebcamVisibility\)/);
});

test('Crop webcam offers floating and split layouts with top or bottom placement', () => {
  assert.match(html, /id="webcam-settings"[^>]*hidden/);
  assert.match(html, /name="webcam_mode" value="floating" checked/);
  assert.match(html, /name="webcam_mode" value="split"/);
  assert.match(html, /name="webcam_position"/);
  assert.match(html, /<option value="top">Top<\/option>/);
  assert.match(html, /<option value="bottom">Bottom<\/option>/);
  assert.match(script, /data\.set\('webcam_mode'/);
  assert.match(script, /data\.set\('webcam_position'/);
  assert.match(controls, /function updateWebcamModeVisibility\(/);
  assert.match(script, /webcam-option/);
  assert.match(controls, /webcam-position/);
});

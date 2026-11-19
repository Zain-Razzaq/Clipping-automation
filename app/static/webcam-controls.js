// The two compositions are only relevant when Crop + Streamer webcam are on.
function updateWebcamModeVisibility() {
  const form = document.getElementById('form');
  const webcam = form.elements.namedItem('webcam');
  const enabled = form.elements.namedItem('layout').value === 'crop' && webcam.checked;
  const split = form.elements.namedItem('webcam_mode').value === 'split';
  const settings = document.getElementById('webcam-settings');
  const position = document.getElementById('webcam-position');
  settings.classList.toggle('hidden', !enabled);
  position.classList.toggle('hidden', !enabled || !split);
  position.classList.toggle('flex', enabled && split);
  form.elements.namedItem('webcam_position').disabled = !enabled || !split;
}

document.getElementById('form').elements.namedItem('webcam').addEventListener('change', updateWebcamModeVisibility);
document.querySelectorAll('input[name="webcam_mode"]').forEach(input =>
  input.addEventListener('change', updateWebcamModeVisibility));
updateWebcamModeVisibility();

const field = name => document.getElementById('goal-' + name);
const modal = document.getElementById('research-goal');
const buttons = [...modal.querySelectorAll('[data-action]')];
let goal, timer, pending = false;

function render(data) {
  goal = data;
  const active = ['running', 'paused'].includes(data.status);
  const paused = data.status === 'paused';
  field('state').textContent = data.id
    ? [data.status, data.calls + ' calls used', data.remaining + ' left', data.interval + 's interval', data.daily && active ? 'Daily renewal on' : ''].filter(Boolean).join(' · ')
    : 'Ready to start';
  field('objective').textContent = [data.objective, data.steering].filter(Boolean).join(' — ');
  field('result').textContent = data.checkpoint?.summary || '';
  field('citations').replaceChildren(...(data.checkpoint?.sources || []).map(id => {
    const a = document.createElement('a');
    a.href = '/docs/' + id;
    a.textContent = 'Document ' + id;
    return a;
  }));
  field('error').textContent = data.error || '';
  field('budget').hidden = active && !paused;
  for (const button of buttons) {
    button.hidden = !({
      start: !active, steer: active, pause: active && !paused,
      resume: paused && data.remaining > 0, renew: paused, stop: active,
    })[button.dataset.action];
  }
}

async function command(action) {
  if (pending) return;
  for (const button of buttons) button.disabled = true;
  pending = true;
  clearTimeout(timer);
  const body = { action, goal_id: goal?.id };
  if (['start', 'steer'].includes(action)) body.instruction = field('text').value.trim();
  if (['start', 'renew'].includes(action)) {
    body.daily = field('daily').checked;
    body.calls = field('calls').valueAsNumber;
    body.interval = field('delay').valueAsNumber;
  }
  try {
    const response = await fetch('/api/research/goal', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Thoth-Goal': '1' },
      body: JSON.stringify(body), signal: AbortSignal.timeout(10000),
    });
    const data = await response.json();
    if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : 'Check the model call and interval limits.');
    if (['start', 'renew'].includes(action)) field('daily').checked = false;
    if (body.instruction) field('text').value = '';
    render(data);
  } catch (error) {
    field('error').textContent = error.message;
  } finally {
    pending = false;
    for (const button of buttons) button.disabled = false;
    if (modal.open && !document.hidden && goal?.status === 'running') {
      timer = setTimeout(() => command('status'), 5000);
    }
  }
}
for (const button of buttons) {
  button.hidden = true;
  button.onclick = () => command(button.dataset.action);
}
document.getElementById('open-goal').onclick = () => {
  modal.showModal();
  command('status');
};
modal.onclose = () => clearTimeout(timer);
document.addEventListener('visibilitychange', () => {
  clearTimeout(timer);
  if (!document.hidden && modal.open) command('status');
});

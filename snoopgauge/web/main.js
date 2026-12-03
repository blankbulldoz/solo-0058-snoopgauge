import {download, request, requestText} from './api.js';
import {el, get, notice} from './dom.js';
import {configureEditor} from './editor.js';
import {inspect} from './inspector.js';
import {listedIds, stream} from './stream.js';

const state = {tab: 'frames', policy: 'left', lane: '', selected: null, input: null, study: null};
let loading = false;

function render() {
  if (!state.study) return;
  const {recording} = state.input;
  const totals = state.study[state.policy].totals;
  get('title').textContent = state.study.title;
  get('context').textContent = `刻度 0 至 ${recording.ticks - 1} · ${recording.vlans.length} 个 VLAN · ${recording.ports.length} 个端口`;
  const differences = (totals.evidence.missing ?? 0) + (totals.evidence.unexpected ?? 0) + (totals.evidence.duplicated ?? 0);
  get('summary').replaceChildren(...[
    ['数据报', totals.frames], ['策略变更', state.study.changes.length], ['镜像不符', differences],
    ['副本区间', `${totals.observed.min}–${totals.observed.max}`],
    ['无覆盖端口判定', totals.evidence.uncovered ?? 0],
    ['可能超出', totals.relation.maybe ?? 0],
  ].map(([label, value]) => {
    const item = el('div');
    item.append(el('dt', label), el('dd', value));
    return item;
  }));
  const ids = listedIds(state.study, state);
  if (!ids.includes(state.selected)) state.selected = ids[0] ?? null;
  get('stream').replaceChildren(stream(state.study, state, choose));
  get('inspector').replaceChildren(inspect(state.study, state));
}

function choose(id) {
  state.selected = id;
  const streamBox = get('stream');
  const offset = streamBox.scrollTop;
  render();
  streamBox.scrollTop = offset;
  streamBox.querySelector('tr.selected .row-link')?.focus({preventScroll: true});
}

async function apply(input) {
  const normalized = typeof input === 'string' ? await requestText('normalize', input) : await request('normalize', input);
  const study = await request('study', normalized);
  Object.assign(state, {input: normalized, study, selected: null, lane: ''});
  get('lane').replaceChildren(new Option('全部', ''), ...normalized.recording.vlans.map(lane => new Option(lane.id, lane.id)));
  get('seal').disabled = false;
  notice(get('status'));
  render();
}

async function sample() {
  if (loading) return;
  const select = get('sample');
  const oldValue = select.dataset.active;
  loading = true;
  select.disabled = true;
  get('edit').disabled = true;
  get('seal').disabled = true;
  try {
    await apply(await request(`sample/${select.value}`));
    select.dataset.active = select.value;
  } catch (error) {
    if (oldValue) select.value = oldValue;
    notice(get('status'), error.message);
  } finally {
    select.disabled = false;
    get('edit').disabled = false;
    get('seal').disabled = !state.input;
    loading = false;
  }
}

for (const button of document.querySelectorAll('[data-tab]')) {
  button.addEventListener('click', () => {
    state.tab = button.dataset.tab;
    for (const tab of document.querySelectorAll('[data-tab]')) tab.setAttribute('aria-pressed', String(tab === button));
    render();
  });
}
for (const id of ['lane', 'policy']) get(id).addEventListener('change', event => {
  state[id] = event.target.value;
  render();
});
get('sample').addEventListener('change', sample);
get('seal').addEventListener('click', async event => {
  const button = event.currentTarget;
  button.disabled = true;
  try { download('snoopgauge-receipt.json', await request('receipt', state.input)); }
  catch (error) { notice(get('status'), error.message); }
  finally { button.disabled = loading; }
});
configureEditor(apply, () => state.input);
sample();

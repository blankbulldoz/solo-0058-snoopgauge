import {download, requestText} from './api.js';
import {el, get, notice, rowButton, table} from './dom.js';
import {behavior, evidence, position} from './labels.js';

const HANDOFF_API = '/api/handoff';
const CATEGORY = {
  'handoff-supported': {label: '证据支持交接', cls: 'supported'},
  'not-found-covered': {label: '采全可比时段未见交接', cls: 'not-found-covered'},
  'upstream-not-uplinked': {label: '上游未预测从上联发出', cls: 'upstream-not-uplinked'},
  'inconclusive': {label: '偏移或覆盖不足，不能定论', cls: 'inconclusive'},
};
const STATUS_TEXT = {paired: ['认领', 'ok'], competed: ['竞争未认领', 'wait'], none: ['无候选', 'no']};

const state = {
  doc: null, report: null, tab: 'verdicts', catFilter: '',
  selectedUp: null, selectedDown: null, chosenOffset: null, loading: false,
};

async function postHandoff(doc) {
  const response = await fetch(HANDOFF_API, {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(doc),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error ?? '交接核对服务未能处理此请求');
  return data;
}

function categoryBadge(code) {
  const meta = CATEGORY[code] ?? {label: code, cls: 'neutral'};
  return el('span', meta.label, `badge ${meta.cls}`);
}

function portCard(port, focus) {
  const card = el('section', undefined, `port${focus ? ' uplink-focus' : ''}`);
  const name = el('div');
  name.append(el('strong', port.port, 'mono'), ' ',
    el('span', port.forward ? '转发' : '未转发', port.forward ? 'state forward' : 'state'));
  card.append(name, el('div', evidence[port.evidence?.status] ?? '证据未知',
    `evidence ${port.evidence?.status ?? 'uncovered'}`));
  const facts = [behavior[port.reason] ?? port.reason];
  if (port.member) facts.push(`报告 ${port.member.report} · 监听到期 ${port.member.deadline}`);
  if (port.member?.withdrawal) facts.push(`离开 ${port.member.withdrawal}`);
  if (port.router?.discovered) facts.push(`查询 ${port.router.discovered.query} · 路由器到期 ${port.router.discovered.deadline}`);
  if (port.router?.static) facts.push('静态路由器端口');
  if (port.link?.event) facts.push(`链路 ${port.link.event} · 代次 ${port.link.generation}`);
  if (port.evidence?.windows?.length) facts.push(`镜像 ${port.evidence.windows.join('、')}`);
  card.append(el('p', facts.join(' / '), 'detail'));
  return card;
}

function citedEvents(sideRun, portRow) {
  const ids = new Set();
  if (portRow?.member?.report) ids.add(portRow.member.report);
  if (portRow?.member?.withdrawal) ids.add(portRow.member.withdrawal);
  if (portRow?.router?.discovered?.query) ids.add(portRow.router.discovered.query);
  if (portRow?.link?.event) ids.add(portRow.link.event);
  const steps = sideRun.journal.filter(step => ids.has(step.id));
  if (!steps.length) return null;
  const list = el('ul', undefined, 'note-list');
  for (const step of steps) {
    list.append(el('li', `${position(step)} · ${step.kind} · ${step.id}（${behavior[step.effect] ?? step.effect}）`));
  }
  return list;
}

function evidenceSide(tag, tagClass, frame, focusPort, run) {
  const box = el('section', undefined, 'evidence-side');
  const head = el('h4');
  head.append(el('span', tag, `side-tag ${tagClass}`),
    el('span', `${frame.id} · ${position(frame)} · 入口 ${frame.port}`, 'mono'));
  box.append(head,
    el('p', `VLAN ${frame.vlan} · ${frame.group} · 源 ${frame.source} · ${frame.octets} 字节 · 回放方式「${behavior[frame.mode] ?? frame.mode}」`, 'detail'));
  const focusRow = frame.ports.find(row => row.port === focusPort);
  if (focusRow) {
    box.append(el('p', `标出端口 ${focusPort} 的逐端口裁决：`, 'detail'), portCard(focusRow, true));
    const cited = citedEvents(run, focusRow);
    if (cited) {
      box.append(el('p', '回查控制事件：', 'detail'), cited);
    }
  }
  const all = el('div', undefined, 'ports');
  all.append(...frame.ports.map(row => portCard(row, row.port === focusPort)));
  box.append(el('p', '该数据报全部端口证据：', 'detail'), all);
  return box;
}

/* ---------------- 参数面板 ---------------- */

function portOptions(recording, selected) {
  const frag = document.createDocumentFragment();
  for (const port of recording.ports) {
    const option = new Option(`${port.id}${port.up ? '' : '（初态断开）'}`, port.id);
    option.selected = port.id === selected;
    frag.append(option);
  }
  return frag;
}

function vlanOptions(vlans, selected) {
  const frag = document.createDocumentFragment();
  for (const lane of vlans) {
    const option = new Option(`VLAN ${lane.id}（${lane.ports.length} 端口）`, String(lane.id));
    option.selected = String(lane.id) === String(selected);
    frag.append(option);
  }
  return frag;
}

function renderParameterControls() {
  const {doc} = state;
  const a = doc.alignment;
  get('a-up-port').replaceChildren(portOptions(doc.upstream.recording, a.upstream_port));
  get('a-down-port').replaceChildren(portOptions(doc.downstream.recording, a.downstream_port));
  get('off-lo').value = a.offset_range[0];
  get('off-hi').value = a.offset_range[1];
  get('max-delay').value = a.max_delay;

  const vlanRows = get('vlan-rows');
  vlanRows.replaceChildren();
  for (const [vu, vd] of Object.entries(a.vlan_map)) {
    vlanRows.append(mapRow(vu, vd));
  }
  const capRows = get('cap-rows');
  capRows.replaceChildren();
  for (const win of a.capture_windows ?? []) {
    capRows.append(capRow(win.start, win.end));
  }
}

function mapRow(upVlan, downVlan) {
  const row = el('div', undefined, 'map-row');
  const up = el('select');
  up.append(vlanOptions(state.doc.upstream.recording.vlans, upVlan));
  const arrow = el('span', '→', 'arrow');
  const down = el('select');
  down.append(vlanOptions(state.doc.downstream.recording.vlans, downVlan));
  const remove = el('button', '×', 'icon-btn');
  remove.type = 'button';
  remove.setAttribute('aria-label', '删除 VLAN 对应');
  remove.addEventListener('click', () => row.remove());
  row.append(up, arrow, down, remove);
  return row;
}

function capRow(start = 0, end = 10) {
  const row = el('div', undefined, 'map-row');
  const s = el('input');
  s.type = 'number'; s.min = '0'; s.step = '1'; s.value = start; s.setAttribute('aria-label', '采全时段起点');
  const arrow = el('span', '至', 'arrow');
  const e = el('input');
  e.type = 'number'; e.min = '1'; e.step = '1'; e.value = end; e.setAttribute('aria-label', '采全时段终点');
  const remove = el('button', '×', 'icon-btn');
  remove.type = 'button';
  remove.setAttribute('aria-label', '删除采全时段');
  remove.addEventListener('click', () => row.remove());
  row.append(s, arrow, e, remove);
  return row;
}

function collectDoc() {
  const doc = state.doc;
  doc.alignment.upstream_port = get('a-up-port').value;
  doc.alignment.downstream_port = get('a-down-port').value;
  const vlanMap = {};
  for (const row of get('vlan-rows').children) {
    const selects = row.querySelectorAll('select');
    vlanMap[selects[0].value] = Number(selects[1].value);
  }
  if (!Object.keys(vlanMap).length) throw new Error('至少保留一条 VLAN 对应关系');
  doc.alignment.vlan_map = vlanMap;
  doc.alignment.offset_range = [Number(get('off-lo').value), Number(get('off-hi').value)];
  doc.alignment.max_delay = Number(get('max-delay').value);
  const windows = [];
  for (const row of get('cap-rows').children) {
    const inputs = row.querySelectorAll('input');
    windows.push({start: Number(inputs[0].value), end: Number(inputs[1].value)});
  }
  doc.alignment.capture_windows = windows;
  return doc;
}

/* ---------------- 结果渲染 ---------------- */

function renderSummary() {
  const r = state.report;
  const s = r.summary;
  get('title').textContent = r.title;
  get('context').textContent =
    `上游《${r.upstream.title}》→ 下游《${r.downstream.title}》 · 偏移 ${r.alignment.offset_range[0]}..${r.alignment.offset_range[1]}（${s.offsets} 个整刻）· 单跳延时 ≤ ${r.alignment.max_delay} · 采全时段 ${r.alignment.capture_windows.length} 段`;
  const items = [
    ['上游数据报', s.upstream_frames],
    ['证据支持交接', s.categories['handoff-supported']],
    ['采全未见交接', s.categories['not-found-covered']],
    ['上游未预测上联', s.categories['upstream-not-uplinked']],
    ['不能定论', s.categories['inconclusive']],
    ['结论一致性', s.all_conclusive ? '全部可定论' : `${s.unresolved} 项存疑`],
  ];
  get('summary').replaceChildren(...items.map(([label, value]) => {
    const item = el('div');
    item.append(el('dt', label), el('dd', String(value)));
    return item;
  }));
  const filter = get('category');
  const previous = state.catFilter;
  filter.replaceChildren(new Option('全部结论', ''));
  for (const code of Object.keys(CATEGORY)) {
    filter.append(new Option(`${CATEGORY[code].label}（${s.categories[code]}）`, code));
  }
  filter.value = previous;
  get('category-filters').hidden = state.tab !== 'verdicts';
  get('export-result').disabled = false;
  get('run-meta').textContent =
    `最优偏移 ${s.best_offset} 下最多解释 ${s.best_max_pairs} 对 · 配对轮换情形 ${s.partner_change_cases} 项`;
}

function claimCell(v) {
  const box = el('div', 'claim-cell');
  const total = state.report.alignment.offsets.length;
  if (v.category === 'upstream-not-uplinked') {
    box.append(el('span', '不进入配对（上联口未转发）'));
    return box;
  }
  if (v.category === 'inconclusive' && v.reason === 'vlan-unmapped') {
    box.append(el('span', 'VLAN 对应缺失，未枚举'));
    return box;
  }
  const paired = v.paired_offsets ?? [];
  box.append(el('div', `${paired.length}/${total} 个偏移认领`));
  const seq = el('div', 'mono-pair');
  seq.textContent = state.report.alignment.offsets
    .map(o => {
      const p = v.partner_by_offset?.[String(o)];
      return `[${o}] ${p ?? '—'}`;
    }).join('  ');
  box.append(seq);
  if (v.partner_changes) box.append(el('span', 'badge supported', '配对对象随偏移变化 · 结论不变'));
  if (v.reason === 'one-to-one-claim') box.append(el('span', 'badge inconclusive', '重复副本竞争名额'));
  return box;
}

function keyCell(v) {
  const box = el('div', 'key-cell');
  box.append(el('div', v.group, 'key-main'),
    el('div', `源 ${v.source} · ${v.octets}B`, 'key-sub'));
  return box;
}

function uplinkCell(v) {
  const row = v.uplink;
  const box = el('div');
  box.append(el('span', row.forward ? '发出' : '不发出', `state ${row.forward ? 'forward' : ''}`),
    el('div', behavior[row.reason] ?? row.reason, 'key-sub'));
  return box;
}

function renderVerdictsStream() {
  let rows = state.report.verdicts;
  if (state.catFilter) rows = rows.filter(v => v.category === state.catFilter);
  return table(['刻度.序', '上游数据报', 'VLAN 对应', '结论', '上游上联裁决', '跨偏移一对一认领', '组 / 源 / 长度'],
    rows.map(v => ({
      selected: v.upstream === state.selectedUp,
      cells: [
        el('span', position(v), 'mono'),
        rowButton(v.upstream, () => chooseVerdict(v.upstream), v.upstream === state.selectedUp),
        el('span', `${v.vlan} → ${v.vlan_mapped ?? '?'}`, 'mono'),
        categoryBadge(v.category),
        uplinkCell(v),
        claimCell(v),
        keyCell(v),
      ],
    })));
}

function pairButton(pair, onClick) {
  const btn = el('button', `${pair.up} → ${pair.down}`, 'row-link mono');
  btn.title = `偏移 ${pair.offset} · 延时 ${pair.delay} 刻度 · VLAN ${pair.vlan_up}→${pair.vlan_down}`;
  btn.addEventListener('click', onClick);
  return btn;
}

function renderRunsStream() {
  const frag = document.createDocumentFragment();
  const rows = state.report.offset_runs;
  frag.append(table(['偏移', '候选边', '最大配对', '基数最大的一对一配对', '同基数替代'],
    rows.map(run => ({
      cells: [
        el('span', String(run.offset), 'mono'),
        String(run.candidate_edges),
        el('strong', String(run.max_pairs), 'mono'),
        (() => {
          const box = el('div', 'pair-line');
          for (const pair of run.pairs) {
            box.append(pairButton(pair, () => chooseVerdict(pair.up, pair.down, pair.offset)), ' ');
          }
          return box;
        })(),
        run.pairing_varies
          ? (() => { const box = el('div', 'claim-cell'); box.append(el('span', '反向次序得到不同最优配对', 'badge neutral'));
              for (const p of run.alternative_pairs) box.append(el('div', `${p.up}→${p.down}`, 'mono-pair'));
              return box; })()
          : el('span', '唯一规范次序', 'key-sub'),
      ],
    }))));
  frag.append(el('p', '每个偏移先在满足身份键与延时窗口的候选边上求最大基数匹配；一份副本在同一偏移内只出现一次。', 'empty'));
  return frag;
}

function renderDownstreamStream() {
  return table(['刻度.序', '下游上联帧', 'VLAN', '组 / 源 / 长度', '各偏移认领（上游 → 延时）', '核对状态'],
    state.report.downstream_uplink.map(d => ({
      selected: state.selectedDown === d.downstream && !state.selectedUp,
      cells: [
        el('span', position(d), 'mono'),
        rowButton(d.downstream, () => chooseDownstream(d.downstream), state.selectedDown === d.downstream),
        el('span', String(d.vlan), 'mono'),
        keyCell(d),
        (() => {
          const box = el('div', 'pair-line');
          if (!d.matches.length) box.append(el('span', '所有偏移均未进入配对', 'key-sub'));
          for (const m of d.matches) {
            const btn = el('button', `${m.offset}: ${m.upstream}(${m.delay})`, 'row-link mono');
            btn.addEventListener('click', () => chooseVerdict(m.upstream, d.downstream, m.offset));
            box.append(btn, ' ');
          }
          return box;
        })(),
        d.ever_matched
          ? el('span', '有偏移支持交接', 'badge supported')
          : el('span', ({
            'upstream-not-uplinked': '上游未预测上联发出 · 不认领',
            'no-timing-or-claim': '无满足偏移/配对的上游',
            'no-key-match': '上游无同键报文',
          })[d.unclaimed_reason] ?? '未被认领', `badge ${d.unclaimed_reason === 'upstream-not-uplinked' ? 'upstream-not-uplinked' : 'inconclusive'}`),
      ],
    })));
}

/* ---------------- 检查器 ---------------- */

function scenarioTable(v) {
  const tableEl = el('table', undefined, 'scenario-table');
  const head = tableEl.createTHead().insertRow();
  for (const h of ['偏移', '匹配状态', '认领的下游副本', '实际延时', '采全覆盖']) {
    const th = el('th', h); th.scope = 'col'; head.append(th);
  }
  const body = tableEl.createTBody();
  for (const s of v.scenarios) {
    const tr = body.insertRow();
    if (state.chosenOffset === s.offset && s.partner === state.selectedDown) tr.className = 'chosen';
    const [statusText, statusCls] = STATUS_TEXT[s.status] ?? [s.status, ''];
    const statusCell = el('td');
    statusCell.append(el('span', statusText, statusCls));
    tr.append(el('td', String(s.offset)), statusCell);
    const partnerCell = tr.insertCell();
    if (s.partner) {
      const btn = el('button', s.partner, 'mini-link mono');
      btn.addEventListener('click', () => {
        state.selectedDown = s.partner; state.chosenOffset = s.offset;
        render();
      });
      partnerCell.append(btn);
    } else partnerCell.append('—');
    tr.insertCell().append(s.delay === null ? '—' : String(s.delay));
    const cov = s.coverage;
    tr.insertCell().append(el('span', cov.covered ? `完整 ${cov.windows.join('、')}`
      : (cov.overlapping.length ? `部分（${cov.overlapping.join('、')}）` : '无覆盖'),
      cov.covered ? 'coverage-yes' : 'coverage-no'));
  }
  return tableEl;
}

function verdictInspector(v) {
  const part = document.createDocumentFragment();
  const head = el('h3', v.upstream, 'mono');
  head.append(categoryBadge(v.category));
  if (v.partner_changes) head.append(el('span', '配对对象随偏移变化 · 交接结论不变', 'badge supported'));
  part.append(head,
    el('p', `${position(v)} · 上游入口 ${v.ingress} · VLAN ${v.vlan} → ${v.vlan_mapped ?? '?'}`, 'detail'));
  const noteCls = v.category === 'handoff-supported' ? 'trace-note'
    : v.category === 'not-found-covered' ? 'trace-note bad'
      : v.category === 'upstream-not-uplinked' ? 'trace-note warn' : 'trace-note warn';
  part.append(el('p', v.basis, noteCls));
  if (v.scenarios.length) {
    part.append(el('h3', '逐偏移的最优配对与覆盖', 'subhead'), scenarioTable(v));
  }
  const upFrame = state.report.upstream.frames[v.upstream];
  part.append(evidenceSide('上游侧事件与端口', '', upFrame, state.report.alignment.upstream_port, state.report.upstream));

  let downId = state.selectedDown;
  if (!downId || !state.report.downstream.frames[downId]) {
    downId = v.representative?.down ?? v.partner_by_offset?.[String(state.chosenOffset ?? '')]
      ?? Object.values(v.partner_by_offset ?? {})[0] ?? null;
  }
  if (downId && state.report.downstream.frames[downId]) {
    state.selectedDown = downId;
    const dFrame = state.report.downstream.frames[downId];
    part.append(evidenceSide('下游侧事件与端口', 'down', dFrame, state.report.alignment.downstream_port, state.report.downstream));
    const dRow = state.report.downstream_uplink.find(d => d.downstream === downId);
    if (dRow) {
      part.append(el('p', '该下游上联帧在各偏移下的认领记录：', 'detail'),
        el('p', dRow.matches.map(m => `偏移 ${m.offset} ← 上游 ${m.upstream}（延时 ${m.delay}）`).join('；') || '无任何偏移认领', 'trace-note'));
    }
  } else if (v.same_key_downstream?.length) {
    part.append(el('h3', '同身份键的下游上联副本（不得被本帧认领）', 'subhead'));
    for (const did of v.same_key_downstream) {
      const btn = el('button', did, 'row-link mono');
      btn.addEventListener('click', () => chooseDownstream(did));
      part.append(el('p', '相同组、源、长度；但上游裁决未预测从上联发出，一对一规则下不能与本帧配对。', 'detail'), btn);
    }
  } else if (v.category === 'not-found-covered') {
    part.append(el('p', '下游采全时段内没有该身份键的上联入口帧；可切换到「下游上联帧」页签查看全部实际到达。', 'trace-note'));
  }
  return part;
}

function downstreamInspector(d) {
  const part = document.createDocumentFragment();
  const head = el('h3', d.downstream, 'mono');
  head.append(el('span', d.ever_matched ? '有偏移认领' : '未被任何偏移认领',
    d.ever_matched ? 'badge supported' : 'badge inconclusive'));
  part.append(head, el('p', `${position(d)} · 下游入口 ${d.port} · VLAN ${d.vlan}`, 'detail'));
  if (d.unclaimed_reason) {
    part.append(el('p', `未认领原因：${({
      'upstream-not-uplinked': '存在同键上游帧，但上游逐端口裁决不经过标出的上联口。',
      'no-timing-or-claim': '存在同键上游帧，但在允许偏移与延时下不构成候选或配对名额被占。',
      'no-key-match': '上游录制中没有同组、同源、同长度的数据报。',
    })[d.unclaimed_reason] ?? d.unclaimed_reason}`, 'trace-note warn'));
  }
  if (d.matches.length) {
    part.append(el('p', d.matches.map(m => `偏移 ${m.offset} ← ${m.upstream}，延时 ${m.delay}`).join('；'), 'trace-note'));
  }
  const frame = state.report.downstream.frames[d.downstream];
  part.append(evidenceSide('下游侧事件与端口', 'down', frame, state.report.alignment.downstream_port, state.report.downstream));
  if (d.same_key_upstream.length) {
    part.append(el('h3', '同身份键的上游帧', 'subhead'));
    for (const u of d.same_key_upstream) {
      const btn = el('button', u.upstream, 'row-link mono');
      btn.append(categoryBadge(u.category));
      btn.addEventListener('click', () => chooseVerdict(u.upstream, d.downstream));
      const wrap = el('p'); wrap.append(btn, ' ', el('span', CATEGORY[u.category]?.label ?? u.category, 'detail'));
      part.append(wrap);
    }
  }
  return part;
}

function renderInspector() {
  if (state.selectedUp && state.report.verdicts.some(v => v.upstream === state.selectedUp)) {
    const v = state.report.verdicts.find(item => item.upstream === state.selectedUp);
    return verdictInspector(v);
  }
  if (state.selectedDown) {
    const d = state.report.downstream_uplink.find(item => item.downstream === state.selectedDown);
    if (d) return downstreamInspector(d);
  }
  return el('p', '选择一条上游裁决或下游上联帧，查看两边事件与端口证据', 'empty');
}

function render() {
  if (!state.report) return;
  renderSummary();
  for (const button of document.querySelectorAll('[data-tab]')) {
    button.setAttribute('aria-pressed', String(button.dataset.tab === state.tab));
  }
  const streamBox = get('cross-stream');
  const scrollTop = streamBox.scrollTop;
  if (state.tab === 'verdicts') streamBox.replaceChildren(renderVerdictsStream());
  else if (state.tab === 'runs') streamBox.replaceChildren(renderRunsStream());
  else streamBox.replaceChildren(renderDownstreamStream());
  get('cross-inspector').replaceChildren(renderInspector());
  streamBox.scrollTop = scrollTop;
}

function chooseVerdict(uid, downId = null, offset = null) {
  state.tab = 'verdicts';
  state.catFilter = '';
  state.selectedUp = uid;
  const v = state.report.verdicts.find(item => item.upstream === uid);
  state.selectedDown = downId ?? v?.representative?.down ?? null;
  state.chosenOffset = offset ?? v?.representative?.offset ?? null;
  render();
  get('cross-stream').querySelector('tr.selected .row-link')?.focus({preventScroll: true});
}

function chooseDownstream(did) {
  const d = state.report.downstream_uplink.find(item => item.downstream === did);
  if (d?.matches.length) {
    const first = d.matches[0];
    chooseVerdict(first.upstream, did, first.offset);
    return;
  }
  state.selectedUp = null;
  state.selectedDown = did;
  state.chosenOffset = null;
  render();
}

/* ---------------- 载入与运行 ---------------- */

async function runAnalysis() {
  if (state.loading || !state.doc) return;
  state.loading = true;
  get('run').disabled = true;
  notice(get('status'), '正在枚举偏移并求一对一配对…');
  try {
    collectDoc();
    state.report = await postHandoff(state.doc);
    const first = state.report.verdicts[0];
    state.selectedUp = first?.upstream ?? null;
    state.selectedDown = first?.representative?.down ?? null;
    state.chosenOffset = first?.representative?.offset ?? null;
    state.catFilter = '';
    render();
    notice(get('status'));
  } catch (error) {
    notice(get('status'), error.message);
  } finally {
    state.loading = false;
    get('run').disabled = false;
  }
}

function loadDoc(doc, autoRun = true) {
  state.doc = doc;
  state.report = null;
  state.selectedUp = null;
  state.selectedDown = null;
  renderParameterControls();
  get('title').textContent = doc.title ?? '双录交接记录';
  get('context').textContent = '参数已载入，点击「运行交接核对」开始';
  get('summary').replaceChildren();
  get('cross-stream').replaceChildren(el('p', '正在准备核对…', 'empty'));
  get('cross-inspector').replaceChildren(el('p', '运行后在此回查两边证据', 'empty'));
  if (autoRun) runAnalysis();
}

async function loadSample() {
  try {
    const doc = await requestText('sample/handoff');
    loadDoc(doc);
  } catch (error) {
    notice(get('status'), error.message);
  }
}

/* ---------------- 事件绑定 ---------------- */

document.querySelectorAll('[data-tab]').forEach(button => {
  button.addEventListener('click', () => {
    state.tab = button.dataset.tab;
    render();
  });
});
get('category').addEventListener('change', event => {
  state.catFilter = event.target.value;
  render();
});
get('run').addEventListener('click', runAnalysis);
get('add-vlan').addEventListener('click', () => {
  const up = state.doc.upstream.recording.vlans[0].id;
  const down = state.doc.downstream.recording.vlans[0].id;
  get('vlan-rows').append(mapRow(up, down));
});
get('add-cap').addEventListener('click', () => get('cap-rows').append(capRow()));
get('sample').addEventListener('change', event => {
  if (event.target.value === 'handoff') loadSample();
});
get('export-result').addEventListener('click', () => {
  if (state.report) download('snoopgauge-handoff-result.json', state.report);
});

const editor = get('h-editor');
const editorField = get('h-document');
const editorStatus = get('h-editor-status');
get('edit').addEventListener('click', () => {
  editorField.value = state.doc ? JSON.stringify(state.doc, null, 2) : '';
  notice(editorStatus);
  editor.showModal();
});
get('close-editor').addEventListener('click', () => editor.close());
editor.addEventListener('cancel', event => event.preventDefault());
get('h-export-input').addEventListener('click', () => {
  try { download('snoopgauge-handoff-case.json', JSON.parse(editorField.value)); }
  catch { notice(editorStatus, '当前编辑内容不是有效 JSON'); }
});
get('h-load').addEventListener('change', async () => {
  const file = get('h-load').files[0];
  if (!file) return;
  try {
    if (file.size > 2 * 1024 * 1024) throw new Error('输入最多为 2 MiB');
    editorField.value = await file.text();
    notice(editorStatus, '交接记录已读入，可运行核对');
  } catch (error) {
    notice(editorStatus, error.message);
  } finally {
    get('h-load').value = '';
  }
});
get('h-editor-form').addEventListener('submit', async event => {
  event.preventDefault();
  try {
    const doc = JSON.parse(editorField.value);
    editor.close();
    loadDoc(doc);
  } catch (error) {
    notice(editorStatus, error instanceof SyntaxError ? '载入的内容不是有效 JSON' : error.message);
  }
});

loadSample();

import {request} from './api.js';
import {el, get, notice, table} from './dom.js';
import {blockerReason, outletState, planStatus} from './labels.js';

let cachedPanel = null;

export function plannerPanel() {
  if (!cachedPanel) {
    cachedPanel = el('div', undefined, 'planner');
    cachedPanel.append(buildForm(), el('p', '', 'status'), buildResult());
    configurePlanner(cachedPanel);
  }
  return cachedPanel;
}

function buildForm() {
  const form = el('form', undefined, 'planner-form');
  const budgetLabel = el('label');
  budgetLabel.append('补采总额度 ', budget());
  const actions = el('div', undefined, 'planner-actions');
  actions.append(prefillButton(), addButton(), runButton());
  form.append(budgetLabel, targetTable(), actions);
  return form;
}

function budget() {
  const input = el('input');
  input.id = 'plan-budget';
  input.type = 'number';
  input.min = '1';
  input.max = '100000';
  input.value = '5';
  input.className = 'mono';
  return input;
}

function targetTable() {
  const wrap = el('div', undefined, 'table-scroll');
  wrap.id = 'plan-targets';
  const tableNode = el('table', undefined, 'records');
  const head = tableNode.createTHead().insertRow();
  ['目标编号', '数据报', '权重', '核验出口（VLAN:端口，逗号分隔）', ''].forEach(text => {
    const th = el('th', text);
    th.scope = 'col';
    head.append(th);
  });
  const body = tableNode.createTBody();
  body.id = 'plan-rows';
  wrap.append(tableNode);
  return wrap;
}

function prefillButton() {
  const button = el('button', '按策略分歧填入', 'bright');
  button.type = 'button';
  button.id = 'plan-prefill';
  button.addEventListener('click', prefill);
  return button;
}

function addButton() {
  const button = el('button', '加一项目标');
  button.type = 'button';
  button.id = 'plan-add';
  button.addEventListener('click', () => addRow());
  return button;
}

function runButton() {
  const button = el('button', '生成补采安排', 'bright');
  button.type = 'submit';
  button.id = 'plan-run';
  return button;
}

function addRow(id = '', frame = '', weight = 1, outlets = '') {
  const body = get('plan-rows');
  const row = body.insertRow();
  const cells = ['id', 'frame', 'weight', 'outlets'].map(key => {
    const input = el('input');
    input.dataset.field = key;
    input.className = 'mono';
    if (key === 'weight') {
      input.type = 'number';
      input.min = '1';
      input.max = '1000';
      input.value = String(weight);
    } else {
      input.type = 'text';
      input.value = key === 'id' ? id : key === 'frame' ? frame : outlets;
      if (key === 'id') input.placeholder = 'g1';
      if (key === 'frame') input.placeholder = 'c-f1';
      if (key === 'outlets') input.placeholder = '110:desk, 110:leaf';
    }
    const cell = row.insertCell();
    cell.append(input);
    return cell;
  });
  const remove = el('button', '删除');
  remove.type = 'button';
  remove.addEventListener('click', () => row.remove());
  row.insertCell().append(remove);
  return cells;
}

function prefill() {
  const state = window.__snoopgaugeState;
  if (!state?.study) return;
  const changes = state.study.changes;
  get('plan-rows').replaceChildren();
  if (!changes.length) {
    notice(get('plan-status'), '两套策略在本录制没有出口分歧，可手动添加目标');
    return;
  }
  const seen = new Set();
  let number = 1;
  for (const change of changes) {
    const added = change.edits.filter(edit => edit.added).map(edit => `${change.vlan}:${edit.port}`);
    const key = change.frame + '|' + added.join(',');
    if (seen.has(key) || !added.length) continue;
    seen.add(key);
    addRow(`g${number++}`, change.frame, 5, added.join(', '));
  }
  notice(get('plan-status'), `已按 ${changes.length} 条策略分歧预填，请核对后生成安排`);
}

function readTargets() {
  const targets = [];
  const ids = new Set();
  for (const row of get('plan-rows').querySelectorAll('tr')) {
    const fields = Object.fromEntries([...row.querySelectorAll('input')].map(input => [input.dataset.field, input.value.trim()]));
    if (!fields.id && !fields.frame && !fields.outlets) continue;
    if (!fields.id || !fields.frame || !fields.outlets) {
      throw new Error('每个目标都要填写编号、数据报和至少一个核验出口');
    }
    if (ids.has(fields.id)) throw new Error(`目标编号 ${fields.id} 重复`);
    ids.add(fields.id);
    const outlets = fields.outlets.split(',').map(text => text.trim()).filter(Boolean).map(text => {
      const parts = text.split(':');
      if (parts.length !== 2 || !/^\d+$/.test(parts[0].trim()) || !parts[1].trim()) {
        throw new Error(`出口 ${text} 需写成 VLAN:端口，例如 110:desk`);
      }
      return {vlan: Number(parts[0].trim()), port: parts[1].trim()};
    });
    if (!outlets.length) throw new Error(`目标 ${fields.id} 至少需要一个核验出口`);
    const weight = Number(fields.weight);
    if (!Number.isInteger(weight) || weight < 1) throw new Error(`目标 ${fields.id} 权重必须是正整数`);
    targets.push({id: fields.id, frame: fields.frame, weight, outlets});
  }
  if (!targets.length) throw new Error('请至少添加一项目标');
  return targets;
}

function buildResult() {
  const box = el('div', undefined, 'plan-result');
  box.id = 'plan-result';
  return box;
}

function summaryCards(plan) {
  const totals = plan.totals;
  const dl = el('dl', undefined, 'totals');
  const cards = [
    ['最优总分', `${totals.score} / ${totals.full_score}`],
    ['额度消耗', `${totals.spent} / ${totals.budget}`],
    ['补采窗口', String(totals.sessions)],
    ['同刻峰值', `${totals.peak_channels} / ${totals.max_channels} 路`],
    ['不限额度可达', String(totals.unlimited_score)],
    ['仍缺证据', String(totals.missing_needs)],
  ];
  for (const [label, value] of cards) {
    const item = el('div');
    item.append(el('dt', label), el('dd', value));
    dl.append(item);
  }
  return dl;
}

function sessionTable(plan) {
  const fragment = document.createDocumentFragment();
  fragment.append(el('h3', '每段窗口消耗（首刻预热，后续刻度才有证据）', 'subhead'));
  if (!plan.sessions.length) {
    fragment.append(el('p', '无需开启补采窗口：现有镜像已覆盖全部入选目标', 'empty'));
    return fragment;
  }
  fragment.append(table(['窗口', 'VLAN', '端口', '代次', '预热刻度', '证据刻度', '消耗', '服务目标', '数据报'],
    plan.sessions.map(session => ({
      cells: [session.id, String(session.vlan), session.port, String(session.generation),
        String(session.warmup), session.evidence_ticks.join('、'), String(session.spend),
        session.serves.join('、'), session.frames.join('、')],
    }))));
  return fragment;
}

function itemTable(plan) {
  const fragment = document.createDocumentFragment();
  fragment.append(el('h3', '每项得分与仍缺证据', 'subhead'));
  fragment.append(table(['目标', '数据报', '刻度', '权重', '状态', '出口核验', '仍缺证据'],
    plan.items.map(item => {
      const outlets = item.outlets.map(row => {
        const text = `${row.vlan}:${row.port} · ${outletState[row.state] ?? row.state}`;
        return row.reason ? `${text}（${blockerReason[row.reason] ?? row.reason}）` : text;
      }).join('；');
      const missing = item.missing.map(row => `${row.vlan}:${row.port}@${row.tick} · ${blockerReason[row.reason] ?? row.reason}`).join('；');
      const status = el('span', planStatus[item.status] ?? item.status, `plan-badge ${item.status}`);
      const detail = item.status === 'budget'
        ? `需额度 ${item.required_quota}，还差 ${item.shortfall}`
        : item.status === 'contention'
          ? item.conflicts.map(conflict => `刻度 ${conflict.tick} 同刻 ${conflict.channels.length} 路：${conflict.channels.join('、')}`).join('；')
          : '';
      return {cells: [item.id, item.frame, String(item.tick), String(item.weight), status,
        outlets, missing || detail || '—']};
    })));
  return fragment;
}

function proofBox(plan) {
  const proof = plan.proof;
  const lines = [
    `规则版本 ${proof.ruleset} · 分支定界访问 ${proof.branch_nodes} 个节点、实算 ${proof.evaluated_masks} 个目标子集`,
    `不限额度对照访问 ${proof.unlimited_nodes} 个节点，可达总分 ${plan.totals.unlimited_score}`,
  ];
  if (proof.exhaustive) {
    lines.push(`交接复核：全枚举 ${proof.exhaustive.subsets} 个子集，最优总分 ${proof.exhaustive.score}、消耗 ${proof.exhaustive.cost}，`
      + (proof.exhaustive.matches ? '与分支定界完全一致' : '结果不一致，请人工排查'));
  }
  const box = el('div', undefined, 'plan-proof');
  box.append(el('h3', '值班交接复核', 'subhead'));
  for (const line of lines) box.append(el('p', line, 'detail'));
  return box;
}

export function resetPlanner() {
  const rows = document.getElementById('plan-rows');
  if (rows) rows.replaceChildren();
  const result = document.getElementById('plan-result');
  if (result) result.replaceChildren();
  const status = document.getElementById('plan-status');
  if (status) notice(status);
}

export function configurePlanner(panel = document) {
  const form = panel.querySelector('.planner-form');
  if (!form || form.dataset.bound === 'true') return;
  form.dataset.bound = 'true';
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const status = panel.querySelector('#plan-status');
    const result = panel.querySelector('#plan-result');
    const button = panel.querySelector('#plan-run');
    try {
      const state = window.__snoopgaugeState;
      const targets = readTargets();
      const budget = Number(panel.querySelector('#plan-budget').value);
      if (!Number.isInteger(budget) || budget < 1) throw new Error('补采总额度必须是正整数');
      button.disabled = true;
      const plan = await request('plan', {workbench: state.input, budget, targets});
      notice(status);
      result.replaceChildren(summaryCards(plan), sessionTable(plan), itemTable(plan), proofBox(plan));
    } catch (error) {
      notice(status, error.message);
    } finally {
      button.disabled = false;
    }
  });
}

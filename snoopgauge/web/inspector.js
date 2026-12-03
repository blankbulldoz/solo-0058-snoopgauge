import {el} from './dom.js';
import {behavior, events, evidence, position, ruleFields, sourceName, unknownName} from './labels.js';

function sourceLine(label, value, source) {
  return `${label} ${value} · 生效来源 ${sourceName(source)}`;
}

function effectiveCard(frame) {
  const effective = frame.effective;
  if (!effective) return null;
  const sources = effective.sources;
  const card = el('section', undefined, 'port basis');
  card.append(el('h4', `VLAN ${effective.vlan} · 刻度 ${effective.tick} 的生效规则`));
  const lines = [
    sourceLine(ruleFields.member_ttl, effective.member_ttl, sources.member_ttl),
    sourceLine(ruleFields.router_ttl, effective.router_ttl, sources.router_ttl),
    sourceLine(ruleFields.withdraw_wait, effective.withdraw_wait, sources.withdraw_wait),
    sourceLine(ruleFields.unknown, unknownName(effective.unknown), sources.unknown),
    sourceLine(ruleFields.pinned, effective.pinned.length ? effective.pinned.map(row => row.port).join('、') : '∅', sources.pinned),
  ];
  const list = el('ul', undefined, 'note-list');
  for (const line of lines) list.append(el('li', line));
  card.append(list);
  if (sources.windows.length) {
    card.append(el('p', `当时叠加的窗口：${sources.windows.map(id => `窗口 ${id}`).join('、')}`, 'detail'));
  } else {
    card.append(el('p', '该刻度与 VLAN 无窗口覆盖，全部来自基线', 'detail'));
  }
  return card;
}

function basisCard(step) {
  if (!step.basis) return null;
  const card = el('section', undefined, 'port basis');
  card.append(el('h4', `本事件采用的参数（VLAN ${step.basis.vlan} · 刻度 ${step.basis.tick}）`));
  const list = el('ul', undefined, 'note-list');
  for (const field of ['member_ttl', 'router_ttl', 'withdraw_wait', 'unknown', 'pinned']) {
    list.append(el('li', `${ruleFields[field]} · 来源 ${sourceName(step.basis[field])}`));
  }
  card.append(list);
  if (step.basis.windows.length) card.append(el('p', `叠加窗口：${step.basis.windows.join('、')}`, 'detail'));
  return card;
}

function portCard(port) {
  const card = el('section', undefined, 'port');
  const name = el('div');
  name.append(el('strong', port.port, 'mono'), ' ', el('span', port.forward ? '转发' : '未转发', port.forward ? 'state forward' : 'state'));
  card.append(name, el('div', evidence[port.evidence.status], `evidence ${port.evidence.status}`));
  const facts = [behavior[port.reason]];
  if (port.member) {
    facts.push(`报告 ${port.member.report} · 监听到期 ${port.member.deadline} · 期限来源 ${sourceName(port.member.ttl_source)}`);
  }
  if (port.member?.withdrawal) facts.push(`离开 ${port.member.withdrawal}`);
  if (port.router?.discovered) {
    facts.push(`查询 ${port.router.discovered.query} · 路由器到期 ${port.router.discovered.deadline} · 期限来源 ${sourceName(port.router.discovered.ttl_source)}`);
  }
  if (port.router?.static) facts.push(`静态路由器端口 · 资格来源 ${sourceName(port.router.static_source)}`);
  if (port.link.event) facts.push(`链路 ${port.link.event} · 代次 ${port.link.generation}`);
  if (port.evidence.windows.length) facts.push(`镜像 ${port.evidence.windows.join('、')}`);
  card.append(el('p', facts.join(' / '), 'detail'));
  return card;
}

function retiredList(rows) {
  if (!rows.length) return el('p', '没有到期或链路清除记录', 'detail');
  const list = el('ul', undefined, 'note-list');
  for (const row of rows) {
    const why = row.cause === 'timeout' ? `刻度 ${row.deadline} 老化` : `链路事件 ${row.trigger} 清除`;
    const source = row.ttl_source ? ` · 期限来源 ${sourceName(row.ttl_source)}` : '';
    list.append(el('li', `VLAN ${row.vlan} · ${row.port} · ${row.group ?? '路由器端口'} · ${why}${source}`));
  }
  return list;
}

export function inspect(study, state) {
  const part = document.createDocumentFragment();
  const run = study[state.policy];
  if (state.tab === 'windows') {
    const windows = study.policy_windows[state.policy];
    part.append(el('h3', '策略窗口与生效范围'));
    if (!windows.length) {
      part.append(el('p', '该侧是整套候选策略，没有叠加窗口', 'empty'));
    } else {
      const list = el('ul', undefined, 'note-list');
      for (const win of windows) {
        const changes = ['member_ttl', 'router_ttl', 'withdraw_wait', 'unknown', 'pinned']
          .filter(field => field in win)
          .map(field => ruleFields[field]).join('、');
        list.append(el('li', `窗口 ${win.id} · VLAN ${win.vlan} · 刻度 [${win.start}, ${win.end}) · 优先级 ${win.priority} · 调整 ${changes}`));
      }
      part.append(list);
    }
    part.append(el('p', '在数据报视图选择任一数据报，可查看该刻度、该 VLAN 每项设置的生效来源；窗口结束后的差异仍可从数据报卡片追溯窗口内事件与当时规则。', 'detail'));
    return part;
  }
  if (state.tab === 'closing') {
    const path = run.closing.links.map(link => `${link.port} ${link.up ? '已启用' : '已断开'}`);
    part.append(el('h3', '窗口结束时的链路'), el('p', path.join(' / '), 'detail'),
      el('h3', '最后一条事件后到期的表项'), retiredList(run.closing.retired));
    return part;
  }
  const step = run.journal.find(item => item.id === state.selected);
  if (!step) return el('p', '选择一条记录查看证据', 'empty');
  const frame = run.frames[step.id];
  part.append(el('h3', step.id, 'mono'), el('p', [position(step), events[step.kind], `入口 ${step.port}`, step.group,
    frame?.source, behavior[step.effect]].filter(Boolean).join(' / '), 'detail'));
  if (state.tab === 'changes') {
    const changed = study.changes.find(item => item.frame === step.id);
    if (changed) part.append(el('p', changed.edits.map(edit => `${edit.port} ${edit.added ? '新增' : '移除'} · ${behavior[edit.left]} → ${behavior[edit.right]}`).join(' / '), 'detail'));
  }
  if (frame) {
    const basis = effectiveCard(frame);
    if (basis) part.append(basis);
    const ports = el('div', undefined, 'ports');
    ports.append(...frame.ports.map(portCard));
    part.append(ports);
  } else {
    const basis = basisCard(step);
    if (basis) part.append(basis);
  }
  if (!frame || step.retired.length) part.append(el('h3', '本事件处理前后的清表记录'), retiredList(step.retired));
  return part;
}

import {el} from './dom.js';
import {behavior, events, evidence, position} from './labels.js';

function subscriptionLines(rows) {
  return rows.map(row => {
    const mode = behavior[row.mode] ?? row.mode;
    const sources = row.sources.join('、');
    const tail = row.withdrawal ? `，离开 ${row.withdrawal}` : '';
    return `听众 ${row.listener} · ${mode}：${sources} · 到期 ${row.deadline}${tail}`;
  });
}

function portCard(port) {
  const card = el('section', undefined, 'port');
  const name = el('div');
  name.append(el('strong', port.port, 'mono'), ' ', el('span', port.forward ? '转发' : '未转发', port.forward ? 'state forward' : 'state'));
  card.append(name, el('div', evidence[port.evidence.status], `evidence ${port.evidence.status}`));
  const facts = [behavior[port.reason]];
  if (port.member) facts.push(`报告 ${port.member.report} · 监听到期 ${port.member.deadline}`);
  if (port.member?.withdrawal) facts.push(`离开 ${port.member.withdrawal}`);
  for (const line of subscriptionLines(port.subscriptions ?? [])) facts.push(line);
  if (port.router?.discovered) facts.push(`查询 ${port.router.discovered.query} · 路由器到期 ${port.router.discovered.deadline}`);
  if (port.router?.static) facts.push('静态路由器端口');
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
    const target = row.table === 'subscription'
      ? `${row.group} · 听众 ${row.listener}`
      : `${row.group ?? '路由器端口'}`;
    list.append(el('li', `VLAN ${row.vlan} · ${row.port} · ${target} · ${why}`));
  }
  return list;
}

export function inspect(study, state) {
  const part = document.createDocumentFragment();
  const run = study[state.policy];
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
    const ports = el('div', undefined, 'ports');
    ports.append(...frame.ports.map(portCard));
    part.append(ports);
  }
  if (!frame || step.retired.length) part.append(el('h3', '本事件处理前后的清表记录'), retiredList(step.retired));
  return part;
}

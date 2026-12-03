import {el, rowButton, table} from './dom.js';
import {behavior, events, position, sourceName} from './labels.js';

const entries = (rows, state) => rows.filter(row => !state.lane || Number(row.vlan) === Number(state.lane) || row.vlan === undefined);
const ordered = frames => Object.values(frames).sort((a, b) => a.tick - b.tick || a.seq - b.seq);

export function stream(study, state, choose) {
  const run = study[state.policy];
  const active = row => row.id === state.selected;
  const button = row => rowButton(row.id, () => choose(row.id), active(row));
  if (state.tab === 'frames') {
    return table(['刻度.序号', '数据报', 'VLAN', '目的组', '出口数', '转发方式'], entries(ordered(run.frames), state).map(row => ({
      selected: active(row), cells: [position(row), button(row), String(row.vlan), row.group, String(row.egress.length), behavior[row.mode]],
    })));
  }
  if (state.tab === 'journal') {
    return table(['刻度.序号', '事件', '端口', '类型', 'VLAN', '处理'], entries(run.journal, state).map(row => ({
      selected: active(row), cells: [position(row), button(row), row.port, events[row.kind], row.vlan ? String(row.vlan) : '—', behavior[row.effect]],
    })));
  }
  if (state.tab === 'changes') {
    return table(['刻度.序号', '数据报', 'VLAN', '基线出口', '候选出口'], entries(study.changes, state).map(change => {
      const row = run.frames[change.frame];
      return {selected: active(row), cells: [position(change), button(row), String(change.vlan), change.left.join('、') || '∅', change.right.join('、') || '∅']};
    }));
  }
  if (state.tab === 'windows') {
    const windows = entries(study.policy_windows[state.policy], state);
    if (!windows.length) return el('p', '该侧没有叠加窗口，使用整套策略', 'empty');
    return table(['窗口', 'VLAN', '刻度区间', '优先级', '调整属性'], windows.map(win => ({
      cells: [win.id, String(win.vlan), `[${win.start}, ${win.end})`, String(win.priority),
        ['member_ttl', 'router_ttl', 'withdraw_wait', 'unknown', 'pinned'].filter(field => field in win).join('、')],
    })));
  }
  const result = document.createDocumentFragment();
  result.append(el('h3', `刻度 ${run.closing.tick} · 监听表`, 'subhead'),
    table(['VLAN', '目的组', '端口', '状态', '到期刻度', '期限来源'], entries(run.closing.listeners, state).map(row => ({
      cells: [String(row.vlan), row.group, row.port, behavior[row.state], String(row.deadline), sourceName(row.ttl_source)],
    }))), el('h3', '路由器端口', 'subhead'), table(['VLAN', '端口', '来源', '动态到期', '资格来源'], entries(run.closing.routers, state).map(row => ({
      cells: [String(row.vlan), row.port, row.static ? (row.discovered ? '静态和动态' : '静态') : '动态',
        String(row.discovered?.deadline ?? '—'), sourceName(row.static ? row.static_source : (row.discovered?.ttl_source ?? 'base'))],
    }))));
  return result;
}

export function listedIds(study, state) {
  const run = study[state.policy];
  if (state.tab === 'frames') return entries(ordered(run.frames), state).map(row => row.id);
  if (state.tab === 'journal') return entries(run.journal, state).map(row => row.id);
  if (state.tab === 'changes') return entries(study.changes, state).map(row => row.frame);
  return [];
}
import {el, rowButton, table} from './dom.js';
import {behavior, events, position} from './labels.js';

const entries = (rows, state) => rows.filter(row => !state.lane || row.vlan === Number(state.lane) || row.vlan === undefined);
const ordered = frames => Object.values(frames).sort((a, b) => a.tick - b.tick || a.seq - b.seq);

function laneSummary(hardware, state) {
  const rows = hardware.lane_gross.filter(row => !state.lane || row.vlan === Number(state.lane));
  if (!rows.length) return el('p', '当前 VLAN 筛选下没有出口变化', 'empty');
  return table(['VLAN', '变化数据报', '新增副本', '新增字节', '减少副本', '减少字节'], rows.map(row => ({
    cells: [String(row.vlan), String(row.frames), `+${row.added_copies}`, `+${row.added_octets}`,
      `−${row.removed_copies}`, `−${row.removed_octets}`],
  })));
}

function foldingTable(hardware, state) {
  const rows = hardware.folding.filter(row => !state.lane || row.vlan === Number(state.lane));
  if (!rows.length) return null;
  return [el('h3', '折叠到同一组播 MAC 的仍登记组（含碰撞但出口不变）', 'subhead'),
    table(['VLAN', '组播目的 MAC', '折叠的 IP 组', '命中数据报（是否变化）'], rows.map(row => ({
      cells: [String(row.vlan), row.mac, row.groups.join('、'),
        row.frames.map(item => `${item.frame}${item.changed ? '（变化）' : '（不变）'}`).join('、')],
    })))];
}

export function stream(study, state, choose) {
  const run = study[state.policy];
  const active = row => row.id === state.selected;
  const button = row => rowButton(row.id, () => choose(row.id), active(row));
  if (state.tab === 'hardware') {
    const hardware = study.hardware[state.policy];
    const result = document.createDocumentFragment();
    result.append(el('h3', `按 VLAN 汇总新增 / 减少（策略侧：${state.policy === 'left' ? '基线' : '候选'}）`, 'subhead'),
      laneSummary(hardware, state));
    const folded = foldingTable(hardware, state);
    if (folded) result.append(...folded);
    result.append(el('h3', '出口发生变化的数据报（左：按 IP 组 / 右：按 VLAN 内组播 MAC）', 'subhead'),
      table(['刻度.序号', '数据报', 'VLAN', '组播 MAC', '按组出口', '硬件出口', '多发 / 少发'],
        entries(hardware.changes, state).map(change => {
          const adds = change.edits.filter(edit => edit.added).map(edit => edit.port);
          const drops = change.edits.filter(edit => !edit.added).map(edit => edit.port);
          const row = {id: change.frame};
          return {
            selected: active(row),
            cells: [position(change), button(row), String(change.vlan), change.mac,
              change.group_egress.join('、') || '∅', change.mac_egress.join('、') || '∅',
              `+${adds.join('、') || '∅'} / −${drops.join('、') || '∅'}`],
          };
        })));
    return result;
  }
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
  const result = document.createDocumentFragment();
  result.append(el('h3', `刻度 ${run.closing.tick} · 监听表`, 'subhead'),
    table(['VLAN', '目的组', '端口', '状态', '到期刻度'], entries(run.closing.listeners, state).map(row => ({
      cells: [String(row.vlan), row.group, row.port, behavior[row.state], String(row.deadline)],
    }))), el('h3', '路由器端口', 'subhead'), table(['VLAN', '端口', '来源', '动态到期'], entries(run.closing.routers, state).map(row => ({
      cells: [String(row.vlan), row.port, row.static ? (row.discovered ? '静态和动态' : '静态') : '动态', String(row.discovered?.deadline ?? '—')],
    }))));
  return result;
}

export function listedIds(study, state) {
  const run = study[state.policy];
  if (state.tab === 'frames') return entries(ordered(run.frames), state).map(row => row.id);
  if (state.tab === 'journal') return entries(run.journal, state).map(row => row.id);
  if (state.tab === 'changes') return entries(study.changes, state).map(row => row.frame);
  if (state.tab === 'hardware') return entries(study.hardware[state.policy].changes, state).map(row => row.frame);
  return [];
}

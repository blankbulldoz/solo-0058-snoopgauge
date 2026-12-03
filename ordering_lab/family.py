"""碰撞换序族的派生定义与合法顺序空间声明。

族的每一份录制都从 ``examples/boundary.json`` 派生：
- 原样继承拓扑（6 端口、VLAN 110 与 220；物理口 ``desk`` 同时属于两个 VLAN，
  正是题目所指“一个物理口跨两个 VLAN”）和策略信封（member/router TTL=4、
  withdraw_wait=2、unknown=routers、无静态端口）；
- 固定刻度 4 之前的状态建立事件（tick 0/2/3），所有顺序变体完全相同；
- 固定刻度 4 的同刻事件集合 ``CORE_IDS``（报告、查询×2、断开、恢复、
  两个 VLAN 各一个数据报），只通过给这些事件分配不同的 ``seq`` 实现换序；
- tick 5 放置两个固定的“落定探针”数据报，用于读取碰撞后的稳定状态。

录制规则要求 ``(tick, seq)`` 唯一且归一化后按位置升序处理，因此
``CORE_IDS`` 的每一种排列（7! = 5040）都是**合法顺序**，本族全部枚举。
"""

import json
from copy import deepcopy
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BOUNDARY_PATH = REPO_ROOT / 'examples' / 'boundary.json'
RECORDINGS_DIR = Path(__file__).resolve().parent / 'recordings'

FAMILY_NAME = 'boundary-collision'
CORE_TICK = 4
TICKS = 9

#: 刻度 4 的固定同刻事件集合；列表的规范次序即勾选录制 oc-collision.json 的次序（顺序 A）。
CORE_IDS = (
    'oc-f-110',      # 110 VLAN 碰撞数据报（G1=239.4.10.9，inject 入口）
    'oc-f-220',      # 220 VLAN 碰撞数据报（G2=239.4.20.9，inject 入口）
    'oc-r110',       # desk 在 110/G1 的同刻报告（到期后重新获取动态资格）
    'oc-q110',       # route 在 110 的同刻查询（重新发现路由器端口）
    'oc-q220',       # aux 在 220 的同刻查询（第二个 VLAN 的路由器路径）
    'oc-down',       # desk 断开（清除 desk 在所有 VLAN 的动态表项）
    'oc-up',         # desk 恢复（推进代次；动态表项不自动恢复）
)

#: 题目要求的“末态相同、中途读数不同”代表对：
#: A = 规范边界式顺序（两个碰撞包都排在最前，先看到失效后空表）；
#: B = 同一末态，但 oc-f-110 排在报告与 110 查询之后、断开之前。
ORDER_A = CORE_IDS
ORDER_B = (
    'oc-f-220', 'oc-r110', 'oc-q110', 'oc-f-110', 'oc-q220', 'oc-down', 'oc-up',
)

RECORDING_FILES = {
    'collision': RECORDINGS_DIR / 'oc-collision.json',   # 顺序 A 的完整工作记录
    'pair-b': RECORDINGS_DIR / 'oc-pair-b.json',         # 顺序 B 的完整工作记录
    'gap': RECORDINGS_DIR / 'oc-gap.json',                # 无事件间隔 + 到期/挂载刻度
}

GAP_TICKS = 10


def load_boundary():
    with BOUNDARY_PATH.open('r', encoding='utf-8') as handle:
        return json.load(handle)


def _frame(event_id, tick, seq, port, vlan, group):
    return dict(id=event_id, tick=tick, seq=seq, kind='frame', port=port, vlan=vlan,
                group=group, source='192.0.2.31', octets=164)


def fixed_events():
    """刻度 4 之前与刻度 5 的固定事件（不参与换序）。"""
    return [
        # ---- tick 0：建立恰好于 tick 4 到期的固定前态（TTL=4）----
        dict(id='oc-r110-init', tick=0, seq=0, kind='report', port='desk',
             vlan=110, group='239.4.10.9'),
        dict(id='oc-q110-init', tick=0, seq=1, kind='query', port='route', vlan=110),
        dict(id='oc-r220-init', tick=0, seq=2, kind='report', port='desk',
             vlan=220, group='239.4.20.9'),
        dict(id='oc-q220-init', tick=0, seq=3, kind='query', port='aux', vlan=220),
        # ---- tick 2：110 监听进入离开等待，期限缩到 min(4, 2+2)=4（不延长）----
        dict(id='oc-w110', tick=2, seq=0, kind='withdraw', port='desk',
             vlan=110, group='239.4.10.9'),
        # ---- tick 3：碰撞前的正向读数，两个 VLAN 各一份（每个变体都相同）----
        _frame('oc-f-pre-110', 3, 0, 'inject', 110, '239.4.10.9'),
        _frame('oc-f-pre-220', 3, 1, 'inject', 220, '239.4.20.9'),
        # ---- tick 5：碰撞落定后的固定探针（读取换序后的稳定状态）----
        _frame('oc-f-end-110', 5, 0, 'inject', 110, '239.4.10.9'),
        _frame('oc-f-end-220', 5, 1, 'inject', 220, '239.4.20.9'),
    ]


def core_event_templates():
    """刻度 4 事件集合的内容；seq 由顺序排列在装配时分配。"""
    return [
        _frame('oc-f-110', CORE_TICK, 0, 'inject', 110, '239.4.10.9'),
        _frame('oc-f-220', CORE_TICK, 1, 'inject', 220, '239.4.20.9'),
        dict(id='oc-r110', tick=CORE_TICK, seq=2, kind='report', port='desk',
             vlan=110, group='239.4.10.9'),
        dict(id='oc-q110', tick=CORE_TICK, seq=3, kind='query', port='route', vlan=110),
        dict(id='oc-q220', tick=CORE_TICK, seq=4, kind='query', port='aux', vlan=220),
        dict(id='oc-down', tick=CORE_TICK, seq=5, kind='down', port='desk'),
        dict(id='oc-up', tick=CORE_TICK, seq=6, kind='up', port='desk'),
    ]


def build_collision_doc(order=ORDER_A):
    """按给定同刻顺序装配完整工作记录（order 为 CORE_IDS 的一个排列）。"""
    if tuple(sorted(order)) != tuple(sorted(CORE_IDS)) or len(order) != len(CORE_IDS):
        raise ValueError('order 必须是 CORE_IDS 的一个排列')
    base = load_boundary()
    doc = deepcopy(base)
    recording = doc['recording']
    recording['title'] = 'ordering-lab · 同刻换序碰撞族（派生自 boundary，顺序 %s）' % '-'.join(
        e.replace('oc-', '') for e in order)[:80]
    recording['ticks'] = TICKS
    seq_of = {event_id: seq for seq, event_id in enumerate(order)}
    core = []
    for event in core_event_templates():
        event = deepcopy(event)
        event['seq'] = seq_of[event['id']]
        core.append(event)
    events = fixed_events() + core
    events.sort(key=lambda e: (e['tick'], e['seq'], e['id']))
    recording['events'] = events
    # 换序族不挂镜像窗口；镜像证据由仓库自带 --check=observation 覆盖。
    doc['observation'] = {'windows': [], 'seen': []}
    # left/right 沿用 boundary 的同构策略（两侧一致，便于单独核对转发/清退）。
    return doc


def build_gap_doc():
    """无事件间隔录制：真实到期刻度落在空窗内，日志在之后首个事件刻度挂载。"""
    base = load_boundary()
    doc = deepcopy(base)
    recording = doc['recording']
    recording['title'] = 'ordering-lab · 无事件间隔：真实到期刻度与日志挂载刻度'
    recording['ticks'] = GAP_TICKS
    recording['events'] = [
        dict(id='g-r110', tick=0, seq=0, kind='report', port='desk', vlan=110,
             group='239.4.10.9'),                       # deadline = 0+4 = 4
        dict(id='g-q110', tick=0, seq=1, kind='query', port='route', vlan=110),  # dl 4
        dict(id='g-r220', tick=0, seq=2, kind='report', port='desk', vlan=220,
             group='239.4.20.9'),                       # deadline = 4
        dict(id='g-q220', tick=0, seq=3, kind='query', port='aux', vlan=220),   # dl 4
        _frame('g-f-mid-110', 2, 0, 'inject', 110, '239.4.10.9'),  # 碰撞前正向 [desk,route]
        # tick 3..6 没有任何事件：真实到期刻度 4 落在空窗中央。
        _frame('g-wake-110', 7, 0, 'inject', 110, '239.4.10.9'),  # 首个唤醒事件：挂载四条 timeout
        _frame('g-wake-220', 7, 1, 'inject', 220, '239.4.20.9'),  # 同刻第二包：自身步骤无清退行
    ]
    doc['observation'] = {'windows': [], 'seen': []}
    return doc


def write_recordings():
    RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
    specs = [
        (RECORDING_FILES['collision'], build_collision_doc(ORDER_A)),
        (RECORDING_FILES['pair-b'], build_collision_doc(ORDER_B)),
        (RECORDING_FILES['gap'], build_gap_doc()),
    ]
    for path, doc in specs:
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return [str(path) for path, _ in specs]


if __name__ == '__main__':
    for path in write_recordings():
        print('written', path)

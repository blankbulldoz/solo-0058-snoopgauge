"""Generate examples/sources.json — per-listener source selection demo.

阶段：
  2  三种来源并存，核对同口 include/exclude 合并
  3  同口排除与明确订阅共存，端口仍收一份
  4  部分离开：每个听众只更新自己的贡献
  5  最后一个接收 S3 的听众退出，同组仍有其他监听：未知策略不接管
  6  等待贡献老化后按源裁决继续按源剪枝
  9  最后一条按源贡献到期，未知策略才接管（基线仅路由器 / 候选 VLAN 泛洪），
     随后旧式无源报告与新的按源记录并存，各自独立贡献
  10 物理口断开重连，旧贡献清除后重新获取
"""
import json
from pathlib import Path

S1, S2, S3 = '192.0.2.10', '192.0.2.20', '192.0.2.30'
G = '239.77.4.4'

events = [
    dict(id='q-router', tick=0, seq=0, kind='query', port='route', vlan=110),
    # tick1：三路按源听众
    dict(id='ls-h1-a', tick=1, seq=0, kind='listen', port='leaf1', vlan=110, group=G,
         listener='host-a', mode='include', sources=[S1, S3]),
    dict(id='ls-h2-b', tick=1, seq=1, kind='listen', port='leaf2', vlan=110, group=G,
         listener='host-b', mode='exclude', sources=[S2]),
    dict(id='ls-h2-c', tick=1, seq=2, kind='listen', port='leaf2', vlan=110, group=G,
         listener='host-c', mode='include', sources=[S1, S2]),
    # tick2：三种源各一份
    dict(id='f-s1-2', tick=2, seq=0, kind='frame', port='inject', vlan=110, group=G, source=S1, octets=140),
    dict(id='f-s2-2', tick=2, seq=1, kind='frame', port='inject', vlan=110, group=G, source=S2, octets=140),
    dict(id='f-s3-2', tick=2, seq=2, kind='frame', port='inject', vlan=110, group=G, source=S3, octets=140),
    # tick3：leaf2 上 host-b 改为明确订阅 S2，与 host-c 对 S2 的订阅共存
    dict(id='ls-h2-b2', tick=3, seq=0, kind='listen', port='leaf2', vlan=110, group=G,
         listener='host-b', mode='include', sources=[S2]),
    dict(id='f-s2-3', tick=3, seq=1, kind='frame', port='inject', vlan=110, group=G, source=S2, octets=140),
    # tick4：两路部分离开，只更新各自贡献
    dict(id='lw-h1-a3', tick=4, seq=0, kind='withdraw', port='leaf1', vlan=110, group=G,
         listener='host-a', sources=[S3]),
    dict(id='lw-h2-c2', tick=4, seq=1, kind='withdraw', port='leaf2', vlan=110, group=G,
         listener='host-c', sources=[S2]),
    dict(id='f-s1-4', tick=4, seq=2, kind='frame', port='inject', vlan=110, group=G, source=S1, octets=140),
    dict(id='f-s2-4', tick=4, seq=3, kind='frame', port='inject', vlan=110, group=G, source=S2, octets=140),
    # tick5：host-a 重复离开 S1，期限不延长；S3 已无听众但组在 leaf2 仍被监听
    dict(id='lw-h1-a1', tick=5, seq=0, kind='withdraw', port='leaf1', vlan=110, group=G,
         listener='host-a', sources=[S1]),
    dict(id='f-s3-5', tick=5, seq=1, kind='frame', port='inject', vlan=110, group=G, source=S3, octets=140),
    dict(id='f-s1-5', tick=5, seq=2, kind='frame', port='inject', vlan=110, group=G, source=S1, octets=140),
    # tick6：host-a、host-c 的等待贡献在本刻首事件前老化；host-b 仍订阅 S2，组保持登记
    dict(id='f-s1-6', tick=6, seq=0, kind='frame', port='inject', vlan=110, group=G, source=S1, octets=140),
    # tick7：host-b 离开，等待至 tick9
    dict(id='lw-h2-b', tick=7, seq=0, kind='withdraw', port='leaf2', vlan=110, group=G,
         listener='host-b', sources=[S2]),
    # tick9：host-b 在本刻首事件前到期，按源贡献全部消失，未知策略接管；随后建立并存的新旧记录
    dict(id='f-s1-9', tick=9, seq=0, kind='frame', port='inject', vlan=110, group=G, source=S1, octets=140),
    dict(id='f-s2-9', tick=9, seq=1, kind='frame', port='inject', vlan=110, group=G, source=S2, octets=140),
    dict(id='r-legacy', tick=9, seq=2, kind='report', port='leaf1', vlan=110, group=G),
    dict(id='ls-h2-d', tick=9, seq=3, kind='listen', port='leaf2', vlan=110, group=G,
         listener='host-d', mode='include', sources=[S2]),
    # tick10：leaf2 物理口断开重连，host-d 贡献清除；重连后重新获取为排除 S1 的 host-e
    dict(id='down-leaf2', tick=10, seq=0, kind='down', port='leaf2'),
    dict(id='up-leaf2', tick=10, seq=1, kind='up', port='leaf2'),
    dict(id='ls-h2-e', tick=10, seq=2, kind='listen', port='leaf2', vlan=110, group=G,
         listener='host-e', mode='exclude', sources=[S1]),
    dict(id='f-s1-10', tick=10, seq=3, kind='frame', port='inject', vlan=110, group=G, source=S1, octets=140),
    dict(id='f-s2-10', tick=10, seq=4, kind='frame', port='inject', vlan=110, group=G, source=S2, octets=140),
]

doc = {
    'recording': {
        'title': '汐塔汇 · 按听众源选择与未知组边界',
        'ticks': 12,
        'ports': [
            dict(id='inject', up=True),
            dict(id='leaf1', up=True),
            dict(id='leaf2', up=True),
            dict(id='route', up=True),
            dict(id='spare', up=True),
        ],
        'vlans': [dict(id=110, ports=['inject', 'leaf1', 'leaf2', 'route', 'spare'])],
        'events': events,
    },
    'left': dict(member_ttl=6, router_ttl=12, withdraw_wait=2, unknown='routers', pinned=[]),
    'right': dict(member_ttl=6, router_ttl=12, withdraw_wait=2, unknown='flood', pinned=[]),
    'observation': {
        'windows': [
            dict(id='tap-leaf1', vlan=110, port='leaf1', start=0, end=12),
            dict(id='tap-leaf2', vlan=110, port='leaf2', start=0, end=12),
            dict(id='tap-route', vlan=110, port='route', start=0, end=12),
            dict(id='tap-spare', vlan=110, port='spare', start=0, end=12),
        ],
        'seen': [],
    },
}

# 依据基线（unknown=routers）填入与预测一致的目击
expected = {
    'f-s1-2': ['leaf1', 'leaf2', 'route'],
    'f-s2-2': ['leaf2', 'route'],
    'f-s3-2': ['leaf1', 'leaf2', 'route'],
    'f-s2-3': ['leaf2', 'route'],
    'f-s1-4': ['leaf1', 'leaf2', 'route'],
    'f-s2-4': ['leaf2', 'route'],
    'f-s3-5': ['route'],
    'f-s1-5': ['leaf1', 'leaf2', 'route'],
    'f-s1-6': ['route'],
    'f-s1-9': ['route'],
    'f-s2-9': ['route'],
    'f-s1-10': ['leaf1', 'route'],
    'f-s2-10': ['leaf1', 'leaf2', 'route'],
}
doc['observation']['seen'] = [dict(frame=frame, port=port)
                              for frame, ports in expected.items() for port in ports]

out = Path(__file__).resolve().parents[1] / 'examples' / 'sources.json'
out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print('wrote', out)

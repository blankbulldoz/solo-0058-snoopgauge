"""独立规则预言机（ordering_lab）。

本模块只依据仓库文档记载的录制规则实现（README.md「时间、身份与状态」
「数据报及证据」以及 PROJECT_SPEC 的运行约定），**不导入 snoopgauge 包**，
因此它与被核对的服务实现是两条独立推导路径。

规则要点（与 README 一致）：
1. 录制按 (tick, seq) 升序处理；seq 是同刻顺序的唯一决定者。
2. 进入一个出现事件的新刻度时，先失效所有 deadline <= tick 的表项；
   失效行保留真实 deadline，cause='timeout'，并挂载在该刻度第一条事件的
   journal 步骤上（无论第一条事件是哪一种）。
3. up/down 与当前链路状态相同时为 unchanged，不推进代次；真正的 down
   推进代次并清除该端口在所有 VLAN 的动态监听与路由器发现，cause='link-down'。
4. 链路断开期间忽略 report/withdraw/query（effect='ignored-down'）；
   恢复后动态表项必须重新获取，静态资格除外（本族无 pinned）。
5. report 续期为 tick + member_ttl 并清除离开等待；withdraw 把期限缩到
   min(原期限, tick + withdraw_wait)，重复离开不延长期限。
6. query 学习 (VLAN, 端口) 路由器期限 tick + router_ttl。
7. 数据报在其被处理的位置按当时状态裁决：入口链路须 up；224.0.0.0/24
   本地组本 VLAN 泛洪；有监听走 registered；否则按 unknown 策略
   （本族为 routers）；出口同 VLAN、链路 up、排除入口，每端口最多一份。
8. 窗口末态 closing 在 ticks-1 再做一次 deadline <= ticks-1 的失效，
   其清退行进入 closing.retired 而不进入 journal。
"""

from copy import deepcopy


def is_link_local(group):
    parts = group.split('.')
    return len(parts) == 4 and parts[0] == '224' and parts[1] == '0' and parts[2] == '0'


class RuleOracle:
    def __init__(self, workbench):
        rec = workbench['recording']
        self.ticks = rec['ticks']
        self.initial_links = {p['id']: bool(p['up']) for p in rec['ports']}
        self.lanes = {v['id']: frozenset(v['ports']) for v in rec['vlans']}
        pol = workbench['left']
        self.member_ttl = pol['member_ttl']
        self.router_ttl = pol['router_ttl']
        self.withdraw_wait = pol['withdraw_wait']
        self.unknown = pol['unknown']
        self.pinned = {(item['vlan'], item['port']) for item in pol.get('pinned', [])}
        self.template_events = deepcopy(rec['events'])

    def predict(self, seq_overrides=None):
        """返回与 /api/study 的 left 结果可逐字段比较的预期读数。

        seq_overrides: {event_id: seq}，用于把同刻事件集合实例化为某个合法顺序；
        不传则使用录制文件自身的 seq。
        """
        seq_overrides = seq_overrides or {}
        links = {port: {'up': up, 'generation': 0, 'event': None}
                 for port, up in self.initial_links.items()}
        # (vlan, group, port) -> dict(deadline, report, withdrawal)
        members = {}
        # (vlan, port) -> dict(deadline, query, group)
        routers = {}
        steps = []
        frames = {}
        previous_tick = -1

        def expire(tick):
            rows = []
            for key in sorted(members):
                entry = members[key]
                if entry['deadline'] <= tick:
                    members.pop(key)
                    vlan, group, port = key
                    rows.append(dict(table='member', cause='timeout', vlan=vlan, group=group,
                                     port=port, deadline=entry['deadline'], report=entry['report'],
                                     withdrawal=entry['withdrawal'],
                                     state='waiting' if entry['withdrawal'] is not None else 'listening'))
            for key in sorted(routers):
                entry = routers[key]
                if entry['deadline'] <= tick:
                    routers.pop(key)
                    vlan, port = key
                    rows.append(dict(table='router', cause='timeout', vlan=vlan, port=port,
                                     deadline=entry['deadline'], query=entry['query'], group=entry['group']))
            rows.sort(key=lambda r: (r['deadline'], r['table'], r['vlan'], r['port'],
                                     r.get('group') or ''))
            return rows

        events = []
        for raw in self.template_events:
            event = deepcopy(raw)
            if event['id'] in seq_overrides:
                event['seq'] = seq_overrides[event['id']]
            events.append(event)
        events.sort(key=lambda e: (e['tick'], e['seq']))

        for event in events:
            retired = []
            if event['tick'] != previous_tick:
                retired.extend(expire(event['tick']))
                previous_tick = event['tick']
            effect = self.apply(event, links, members, routers, retired)
            step = dict(id=event['id'], tick=event['tick'], seq=event['seq'],
                        kind=event['kind'], port=event['port'], effect=effect,
                        retired=retired)
            steps.append(step)
            if event['kind'] == 'frame':
                verdict = self.decide(event, links, members, routers)
                step['effect'] = verdict['mode']
                frames[event['id']] = verdict

        end_tick = self.ticks - 1
        closing_retired = expire(end_tick)
        closing = dict(
            tick=end_tick,
            retired=closing_retired,
            links=[dict(port=port, **links[port]) for port in sorted(links)],
            listeners=[dict(vlan=vlan, group=group, port=port, **entry)
                       for (vlan, group, port), entry in sorted(members.items())],
            routers=[dict(vlan=vlan, port=port, deadline=entry['deadline'],
                          query=entry['query'], group=entry['group'])
                     for (vlan, port), entry in sorted(routers.items())],
        )
        return dict(frames=frames, steps=steps, closing=closing)

    def apply(self, event, links, members, routers, retired):
        port = event['port']
        link = links[port]
        if event['kind'] in ('up', 'down'):
            want_up = event['kind'] == 'up'
            if link['up'] == want_up:
                return 'unchanged'
            link['up'] = want_up
            link['generation'] += 1
            link['event'] = event['id']
            if event['kind'] == 'down':
                for key in sorted(k for k in members if k[2] == port):
                    entry = members.pop(key)
                    vlan, group, _ = key
                    retired.append(dict(table='member', cause='link-down', vlan=vlan, group=group,
                                       port=port, deadline=entry['deadline'], report=entry['report'],
                                       withdrawal=entry['withdrawal'],
                                       state='waiting' if entry['withdrawal'] is not None else 'listening',
                                       at=event['tick'], trigger=event['id']))
                for key in sorted(k for k in routers if k[1] == port):
                    entry = routers.pop(key)
                    vlan, _ = key
                    retired.append(dict(table='router', cause='link-down', vlan=vlan, port=port,
                                        deadline=entry['deadline'], query=entry['query'],
                                        group=entry['group'], at=event['tick'], trigger=event['id']))
            return event['kind']
        if event['kind'] == 'frame':
            return None
        if not link['up']:
            return 'ignored-down'
        tick = event['tick']
        if event['kind'] == 'query':
            routers[(event['vlan'], port)] = dict(deadline=tick + self.router_ttl,
                                                 query=event['id'], group=event.get('group'))
            return 'router-learned'
        key = (event['vlan'], event['group'], port)
        previous = members.get(key)
        if event['kind'] == 'report':
            members[key] = dict(deadline=tick + self.member_ttl, report=event['id'], withdrawal=None)
            return 'renewed' if previous is not None else 'learned'
        if previous is None:
            return 'absent'
        deadline = min(previous['deadline'], tick + self.withdraw_wait)
        if previous['withdrawal'] is not None and deadline == previous['deadline']:
            return 'already-waiting'
        members[key] = dict(deadline=deadline, report=previous['report'], withdrawal=event['id'])
        return 'waiting'

    def decide(self, event, links, members, routers):
        vlan, group, source_port = event['vlan'], event['group'], event['port']
        lanes = self.lanes
        listeners = {port: entry for (v, g, port), entry in members.items()
                     if (v, g) == (vlan, group)}
        ingress_up = links[source_port]['up']
        if not ingress_up:
            mode = 'ingress-down'
        elif is_link_local(group):
            mode = 'link-local'
        elif listeners:
            mode = 'registered'
        else:
            mode = 'unknown-flood' if self.unknown == 'flood' else 'unknown-routers'
        ports = {}
        for port in sorted(links):
            listener = listeners.get(port)
            eligible = port in lanes.get(vlan, frozenset())
            discovered = routers.get((vlan, port))
            router_eligible = eligible and links[port]['up'] and (
                (vlan, port) in self.pinned or discovered is not None)
            if port == source_port:
                reason, forward = 'ingress', False
            elif not eligible:
                reason, forward = 'other-vlan', False
            elif not links[port]['up']:
                reason, forward = 'port-down', False
            elif not ingress_up:
                reason, forward = 'ingress-down', False
            elif mode in ('link-local', 'unknown-flood'):
                reason, forward = mode, True
            elif listener is not None:
                reason, forward = 'listener', True
            elif router_eligible:
                reason, forward = 'router', True
            else:
                reason, forward = 'pruned', False
            ports[port] = dict(forward=forward, reason=reason)
        egress = [port for port in sorted(links) if ports[port]['forward']]
        return dict(mode=mode, egress=egress, ports=ports)

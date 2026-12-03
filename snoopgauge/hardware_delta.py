from collections import defaultdict


def hardware_delta(group_frames, mac_frames):
    """同一策略下按 IP 组与按 VLAN 内组播目的 MAC 的逐报出口差异。

    只列实际出口集合发生变化的数据报；端口编辑分清多发（MAC 侧新增）
    与少发（MAC 侧移除），并保留 MAC 条目与镜像判定，便于回查别名登记。
    """
    changed = []
    for key, before in group_frames.items():
        after = mac_frames[key]
        if before['egress'] == after['egress']:
            continue
        edits = []
        for a, b in zip(before['ports'], after['ports'], strict=True):
            if a['forward'] != b['forward']:
                edits.append(dict(port=a['port'], left=a['reason'], right=b['reason'],
                                  added=b['forward'], evidence=b['evidence']['status']))
        changed.append(dict(frame=key, tick=before['tick'], seq=before['seq'], vlan=before['vlan'],
                            group=before['group'], mac=after['mac'], mode=after['mode'],
                            group_egress=before['egress'], mac_egress=after['egress'],
                            contributors=after['hardware']['contributors'], edits=edits))
    return changed


def lane_gross(group_frames, mac_frames):
    """按 VLAN 分别汇总新增、减少的副本与字节，避免净差抵消。

    只统计实际出口集合变化的数据报；同一端口在同一数据报上最多一份，
    因此每个端口编辑各贡献一份新增或减少副本（及该报字节）。
    """
    gross = defaultdict(lambda: dict(added_copies=0, added_octets=0, removed_copies=0, removed_octets=0,
                                     frames=0))
    for change in hardware_delta(group_frames, mac_frames):
        bucket = gross[change['vlan']]
        bucket['frames'] += 1
        octets = group_frames[change['frame']]['octets']
        for edit in change['edits']:
            if edit['added']:
                bucket['added_copies'] += 1
                bucket['added_octets'] += octets
            else:
                bucket['removed_copies'] += 1
                bucket['removed_octets'] += octets
    return [dict(vlan=vlan, **bucket) for vlan, bucket in sorted(gross.items())]


def folding_report(group_frames, mac_frames):
    """出现折叠（同一 VLAN 同 MAC 有多个仍登记组）的硬件条目快照。

    碰撞但出口不变的数据报不会进入差异列表，这里单独保留碰撞事实，
    并标明该帧是否真的产生出口变化。
    """
    changed = {key for key, frame in mac_frames.items()
               if group_frames[key]['egress'] != frame['egress']}
    report = {}
    for key, frame in mac_frames.items():
        groups = frame['hardware']['groups']
        if len(groups) <= 1:
            continue
        index = report.setdefault((frame['vlan'], frame['mac']),
                                  dict(vlan=frame['vlan'], mac=frame['mac'], groups=set(), frames=[]))
        index['groups'].update(groups)
        index['frames'].append(dict(frame=key, group=frame['group'], tick=frame['tick'],
                                    changed=key in changed, egress=frame['egress']))
    return [dict(vlan=item['vlan'], mac=item['mac'], groups=sorted(item['groups']),
                 frames=sorted(item['frames'], key=lambda row: (row['tick'], row['frame'])))
            for item in (report[key] for key in sorted(report))]

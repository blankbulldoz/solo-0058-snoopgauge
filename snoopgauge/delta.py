def policy_delta(left, right):
    changed = []
    for key, before in left.items():
        after = right[key]
        if before['egress'] == after['egress']:
            continue
        edits = []
        for a, b in zip(before['ports'], after['ports'], strict=True):
            if a['forward'] != b['forward']:
                edits.append(dict(port=a['port'], left=a['reason'], right=b['reason'],
                                  added=b['forward'], evidence=b['evidence']['status']))
        changed.append(dict(frame=key, tick=before['tick'], seq=before['seq'], vlan=before['vlan'],
                            group=before['group'], left=before['egress'], right=after['egress'], edits=edits))
    return changed

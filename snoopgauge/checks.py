"""Bounded checks against the production HTTP entry points."""

from copy import deepcopy
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .codec import decode, encode
from .server import create_server


def port(run, frame, name):
    return next(row for row in run['frames'][frame]['ports'] if row['port'] == name)


def check(name):
    with create_server(0) as server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        thread.start()
        def call(path, payload=None, expected=200):
            request = Request(f'http://127.0.0.1:{server.server_port}{path}',
                              data=encode(payload) if payload is not None else None,
                              headers={'Content-Type': 'application/json'})
            try:
                with urlopen(request, timeout=4) as response:
                    raw = response.read()
                    assert response.status == expected
                    return decode(raw) if response.headers.get_content_type() == 'application/json' else raw
            except HTTPError as error:
                assert error.code == expected, error.read()
                return decode(error.read())
        try:
            exercise(name, call)
        finally:
            server.shutdown()
            thread.join(timeout=3)
    print(f'工作流通过 · {name}')


def exercise(name, call):
    example = 'boundary' if name in ('ordering', 'deadline', 'closing', 'ingress') else 'bench'
    if name == 'incident':
        example = 'incident'
    document = call('/api/sample/' + example)
    if name == 'normalize':
        original = call('/api/normalize', document)
        unordered = deepcopy(document)
        unordered['recording']['events'].reverse()
        assert call('/api/normalize', unordered) == original
        wrong = deepcopy(document)
        wrong['recording']['events'][1]['seq'] = wrong['recording']['events'][0]['seq']
        assert '重复' in call('/api/normalize', wrong, 422)['error']
        return
    if name == 'receipt':
        receipt = call('/api/receipt', document)
        response = call('/api/verify', receipt)
        assert response['valid'] and response['fingerprint'] == receipt['fingerprint']
        assert response['input'] == call('/api/normalize', document)
        changed = deepcopy(receipt)
        changed['input']['left']['withdraw_wait'] += 1
        assert '不一致' in call('/api/verify', changed, 422)['error']
        return
    study = call('/api/study', document)
    left, right = study['left'], study['right']
    if name == 'ordering':
        assert left['frames']['b-deadline']['egress'] == []
        assert left['frames']['b-after']['egress'] == ['desk', 'route']
        assert [row['seq'] for row in left['journal'] if row['tick'] == 4] == list(range(7))
    elif name == 'withdraw':
        assert port(left, 'p-wait', 'desk')['member'] == dict(report='r-desk', withdrawal='l-desk', deadline=5, state='waiting')
        assert port(right, 'p-wait', 'desk')['member'] is None
        assert port(left, 'p-rejoin', 'desk')['member']['withdrawal'] is None
    elif name == 'deadline':
        step = next(row for row in left['journal'] if row['id'] == 'b-deadline')
        assert {(row['table'], row['vlan'], row['deadline']) for row in step['retired']} == {('member', 110, 4), ('member', 220, 4), ('router', 110, 4)}
        assert port(left, 'b-before', 'desk')['forward'] and not port(left, 'b-deadline', 'desk')['forward']
    elif name == 'routers':
        assert port(left, 'p-live', 'route')['router']['discovered']['query'] == 'q-a'
        assert port(left, 'p-expired', 'route')['router'] is None
        assert port(left, 'p-expired', 'aux')['router']['static']
        assert port(right, 'p-expired', 'route')['router']['discovered']['deadline'] == 7
    elif name == 'links':
        rows = {row['id']: row for row in left['journal']}
        assert rows['down-leaf']['retired'][0]['cause'] == 'link-down'
        assert rows['r-down']['effect'] == 'ignored-down'
        restored = port(left, 'p-restored', 'leaf')
        assert restored['link']['generation'] == 2 and restored['member'] is None
    elif name == 'vlan':
        assert port(left, 'p-lab', 'leaf')['reason'] == 'other-vlan'
        assert port(left, 'p-live', 'lab')['reason'] == 'other-vlan'
        assert left['frames']['p-lab']['egress'] == ['aux', 'lab']
    elif name == 'forwarding':
        assert left['frames']['p-unknown']['egress'] == ['aux']
        assert right['frames']['p-unknown']['egress'] == ['aux', 'desk', 'leaf', 'route']
        assert left['frames']['p-local']['egress'] == right['frames']['p-local']['egress']
        assert not port(left, 'p-local', 'inject')['forward']
    elif name == 'ingress':
        frame = left['frames']['b-down-source']
        assert frame['mode'] == 'ingress-down' and frame['egress'] == []
        assert port(left, frame['id'], 'leaf')['reason'] == 'ingress-down'
    elif name == 'observation':
        assert port(left, 'p-wait', 'desk')['evidence']['status'] == 'missing'
        assert port(left, 'p-restored', 'leaf')['evidence']['status'] == 'unexpected'
        evidence = port(left, 'p-wait', 'leaf')['evidence']
        assert evidence == dict(status='confirmed', seen=True, windows=['tap-leaf-a', 'tap-leaf-b'])
        assert port(left, 'p-end', 'desk')['evidence']['status'] == 'uncovered'
        document['observation']['seen'].append(dict(frame='p-end', port='desk'))
        assert '超出' in call('/api/study', document, 422)['error']
    elif name == 'totals':
        value = left['totals']
        assert value['frames'] == 15 and sum(value['evidence'].values()) == 90
        aux = next(row for row in value['usage'] if (row['vlan'], row['port']) == (110, 'aux'))
        assert aux['copies'] == 12 and aux['octets'] == 12 * 164
    elif name == 'comparison':
        change = next(row for row in study['changes'] if row['frame'] == 'p-unknown')
        assert change['left'] == ['aux'] and change['right'] == ['aux', 'desk', 'leaf', 'route']
        assert 'p-local' not in {row['frame'] for row in study['changes']}
        document['right'] = document['left']
        assert not call('/api/study', document)['changes']
    elif name == 'hardware':
        hardware = study['hardware']
        left_hw, right_hw = hardware['left'], hardware['right']
        # 同 MAC 未登记组命中已有别名条目；完全未命中仍走未知组策略
        assert study['left']['frames']['p-unknown']['mode'] == 'unknown-routers'
        assert left_hw['frames']['p-unknown']['mode'] == 'unknown-routers'
        assert left_hw['frames']['p-shadow-live']['mode'] == 'hardware-registered'
        # 本地控制组不受硬件条目接管
        local = left_hw['frames']['p-local']
        assert local['mode'] == 'link-local' and local['egress'] == study['left']['frames']['p-local']['egress']
        # 别名条目让未登记组在到期前多发，到期后随登记一起减少
        live = next(c for c in left_hw['changes'] if c['frame'] == 'p-shadow-live')
        assert live['group_egress'] == ['aux'] and live['mac_egress'] == ['aux', 'desk', 'inject']
        gone = next(c for c in left_hw['changes'] if c['frame'] == 'p-shadow-gone')
        assert gone['group_egress'] == ['aux'] and gone['mac_egress'] == ['aux', 'desk']
        # 同端口对两个折叠组都有监听时，硬件条目仍只保留一份
        dedup = left_hw['frames']['p-dedup']
        desk = next(row for row in dedup['ports'] if row['port'] == 'desk')
        assert desk['forward'] and {s['group'] for s in desk['mac_sources']} == {
            '239.4.10.9', '239.132.10.9'} and dedup['egress'].count('desk') == 1
        # 碰撞但出口不变的数据报不出现在差异里，只保留在折叠报告中
        assert 'p-live' not in {c['frame'] for c in left_hw['changes']}
        folded = next(row for row in left_hw['folding'] if row['mac'] == '01:00:5e:04:0a:09')
        assert folded['vlan'] == 110 and set(folded['groups']) == {'239.132.10.9', '239.4.10.9'}
        collision = next(item for item in folded['frames'] if item['frame'] == 'p-live')
        assert collision['changed'] is False
        # VLAN 隔离：另一 VLAN 的同 MAC 登记不泄漏，110 的监听不会出现在 220 出口
        shadow220 = right_hw['frames']['p-shadow220']
        assert shadow220['vlan'] == 220 and shadow220['egress'] == ['lab']
        assert left_hw['frames']['p-shadow220']['egress'] == ['lab']
        assert all(p['port'] not in ('desk', 'leaf', 'route') for p in shadow220['ports'] if p['forward'])
        # 按 VLAN 分记新增/减少，避免净差抵消
        lane = {row['vlan']: row for row in right_hw['lane_gross']}
        assert lane[220]['added_copies'] == 0 and lane[220]['removed_copies'] == 2
        assert lane[220]['removed_octets'] == 2 * 164
        assert lane[110]['added_copies'] == 2 and lane[110]['removed_copies'] == 4
    elif name == 'closing':
        end = left['closing']
        assert end['tick'] == 11 and end['listeners'] == [] and end['routers'] == []
        assert [(row['query'], row['deadline']) for row in end['retired']] == [('b-tail', 10)]
        assert next(row for row in end['links'] if row['port'] == 'route')['up'] is False
    elif name == 'incident':
        assert port(left, 'i-during', 'leaf')['evidence']['status'] == 'uncovered'
        assert port(left, 'i-after', 'leaf')['evidence']['status'] == 'confirmed'
        assert port(right, 'i-after', 'leaf')['evidence']['status'] == 'unexpected'
        assert port(left, 'i-clear', 'desk')['member']['report'] == 'i-rejoin'
    elif name == 'web':
        assert '二层组播回放台'.encode() in call('/')
        assert b'configureEditor' in call('/assets/main.js')
        assert len(study['left']['frames']) == 15
    else:
        raise SystemExit(f'未知检查 {name}')

"""Bounded checks against the production HTTP entry points."""

from copy import deepcopy
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .codec import decode, encode
from .server import create_server


def port(run, frame, name):
    return next(row for row in run['frames'][frame]['ports'] if row['port'] == name)


def exercise_capture(call):
    document = call('/api/sample/capture')
    target = {
        'g1': ('c-f1', 7, [('desk',), ('leaf',)]),
        'g7': ('c-f1', 4, [('leaf',)]),
        'g2': ('c-f2', 4, [('route',)]),
        'g3': ('c-f3', 6, [('aux',)]),
        'g4': ('c-f4', 5, [('aux',)]),
        'g5': ('c-f5', 8, [('desk',), ('leaf',), ('route',)]),
        'g6': ('c-f6', 3, [('route',)]),
    }
    payload = {'workbench': document, 'budget': 5, 'targets': [
        dict(id=tid, frame=frame, weight=weight,
             outlets=[dict(vlan=110, port=outlet[0]) for outlet in outlets])
        for tid, (frame, weight, outlets) in target.items()]}
    plan = call('/api/plan', payload)
    totals = plan['totals']
    assert totals['budget'] == 5 and totals['spent'] == 4 and totals['remaining'] == 1
    assert totals['score'] == 15 and totals['unlimited_score'] == 18 and totals['full_score'] == 37
    assert totals['peak_channels'] == 2 and totals['max_channels'] == 2
    # 独立全枚举复核最优总分，供值班交接
    proof = plan['proof']['exhaustive']
    assert proof['subsets'] == 128 and proof['matches'] and proof['score'] == 15 and proof['cost'] == 4
    items = {item['id']: item for item in plan['items']}
    assert {tid: items[tid]['status'] for tid in target} == {
        'g1': 'scheduled', 'g7': 'scheduled', 'g2': 'scheduled', 'g3': 'physical',
        'g4': 'physical', 'g5': 'contention', 'g6': 'budget'}
    assert items['g1']['scored'] and items['g7']['scored'] and items['g2']['scored']
    assert not any(items[tid]['scored'] for tid in ('g3', 'g4', 'g5', 'g6'))
    # 共用窗口：g1 与 g7 由同一段 leaf 窗口服务，首刻 0 预热、刻度 1 才是证据
    shared = next(session for session in plan['sessions'] if session['port'] == 'leaf')
    assert shared['serves'] == ['g1', 'g7'] and shared['warmup'] == 0 and shared['evidence_ticks'] == [1]
    assert shared['spend'] == 2
    # 同刻抢两路：刻度 1 开 leaf，刻度 1 再开 route，峰值恰为两路
    route_window = next(session for session in plan['sessions'] if session['port'] == 'route')
    assert route_window['start'] == 1 and route_window['end'] == 3
    assert sum(session['spend'] for session in plan['sessions']) == totals['spent']
    # 物理可用性：掉线刻度与恢复首刻即使加额度也无法完成
    assert items['g3']['blockers'][0]['reason'] == 'port-down'
    assert items['g4']['blockers'][0]['reason'] == 'first-up'
    # 并发限制：g5 需要同刻三路，冲突发生在它自己的报文刻度
    assert items['g5']['conflicts'] == [
        dict(tick=4, channels=['110:desk', '110:leaf', '110:route'])]
    assert {need['port'] for need in items['g5']['missing']} == {'desk', 'leaf', 'route'}
    # 额度区分：g6 物理可行、不冲突，仅差一格额度
    assert items['g6']['required_quota'] == 6 and items['g6']['shortfall'] == 1
    richer = call('/api/plan', {**payload, 'budget': 6})
    assert richer['totals']['score'] == 18 and {item['id'] for item in richer['items'] if item['scored']} >= {'g6'}
    # 已有镜像也算证据：desk 在 c-f1 已有覆盖，g1 不为它花额度
    assert all(session['port'] != 'desk' for session in plan['sessions'])
    assert items['g1']['outlets'][0]['state'] == 'existing'
    free = call('/api/plan', {'workbench': document, 'budget': 1, 'targets': [
        dict(id='h0', frame='c-f1', weight=9, outlets=[dict(vlan=110, port='desk')])]})
    assert free['totals']['score'] == 9 and free['totals']['spent'] == 0
    assert free['items'][0]['status'] == 'covered'
    # 输入错误带中文说明并以 422 返回
    broken = {'workbench': document, 'budget': 5, 'targets': [
        dict(id='x1', frame='c-f2', weight=1, outlets=[dict(vlan=220, port='route')])]}
    assert '同属 VLAN' in call('/api/plan', broken, 422)['error']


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
    if name == 'incident' or name == 'capture':
        example = 'incident' if name == 'incident' else 'capture'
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
        assert value['frames'] == 10 and sum(value['evidence'].values()) == 60
        aux = next(row for row in value['usage'] if (row['vlan'], row['port']) == (110, 'aux'))
        assert aux['copies'] == 9 and aux['octets'] == 9 * 164
    elif name == 'comparison':
        change = next(row for row in study['changes'] if row['frame'] == 'p-unknown')
        assert change['left'] == ['aux'] and change['right'] == ['aux', 'desk', 'leaf', 'route']
        assert 'p-local' not in {row['frame'] for row in study['changes']}
        document['right'] = document['left']
        assert not call('/api/study', document)['changes']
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
    elif name == 'capture':
        exercise_capture(call)
    elif name == 'web':
        assert '二层组播回放台'.encode() in call('/')
        assert b'configureEditor' in call('/assets/main.js')
        assert b'configurePlanner' in call('/assets/planner.js')
        assert '补采计划'.encode() in call('/')
        assert len(study['left']['frames']) == 10
    else:
        raise SystemExit(f'未知检查 {name}')

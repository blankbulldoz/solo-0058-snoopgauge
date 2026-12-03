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
    if name == 'windows':
        example = 'windows'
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
        assert port(left, 'p-wait', 'desk')['member'] == dict(report='r-desk', withdrawal='l-desk', deadline=5, ttl_source='base', state='waiting')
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
    elif name == 'web':
        assert '二层组播回放台'.encode() in call('/')
        assert b'configureEditor' in call('/assets/main.js')
        assert len(study['left']['frames']) == 10
    elif name == 'windows':
        assert [row['id'] for row in study['policy_windows']['right']] == [
            'win-tight-100', 'win-short-100', 'win-other-lane-200']
        assert study['policy_windows']['left'] == []
        before_r = port(right, 'p-unknown-before', 'desk')
        assert before_r['forward'] and study['right']['frames']['p-unknown-before']['effective']['sources']['unknown'] == 'base'
        tight = study['right']['frames']['p-unknown-tight']
        assert tight['egress'] == ['route'] and tight['mode'] == 'unknown-routers'
        sources = tight['effective']['sources']
        assert sources['unknown'] == 'win-tight-100' and sources['pinned'] == 'win-tight-100'
        assert sources['member_ttl'] == 'win-short-100'
        assert sources['windows'] == ['win-short-100', 'win-tight-100']
        assert study['left']['frames']['p-unknown-tight']['egress'] == ['aux', 'desk', 'leaf', 'route']
        other = study['right']['frames']['p-other-vlan-tight']
        assert other['egress'] == ['route']
        assert other['effective']['sources']['unknown'] == 'win-other-lane-200'
        held = port(right, 'p-group-held', 'desk')
        assert held['member']['ttl_source'] == 'win-short-100' and held['member']['deadline'] == 10
        assert port(left, 'p-group-held', 'desk')['member']['ttl_source'] == 'base'
        assert port(right, 'p-group-late', 'desk')['member'] is None
        after = study['right']['frames']['p-unknown-after']
        assert after['egress'] == study['left']['frames']['p-unknown-after']['egress']
        assert after['effective']['sources']['unknown'] == 'base'
        renew = next(row for row in right['journal'] if row['id'] == 'r-desk-renew')
        assert renew['basis']['member_ttl'] == 'win-short-100'
        query = next(row for row in right['journal'] if row['id'] == 'q-a-in')
        assert query['basis']['router_ttl'] == 'win-short-100'
        assert {row['frame'] for row in study['changes']} == {'p-unknown-tight', 'p-other-vlan-tight'}
        conflict = deepcopy(document)
        conflict['right']['amendments'][0]['member_ttl'] = 5
        conflict['right']['amendments'][0]['priority'] = 20
        assert '无法判定' in call('/api/study', conflict, 422)['error']
        receipt = call('/api/receipt', document)
        assert call('/api/verify', receipt)['input']['right']['amendments'][1]['member_ttl'] == 4
    else:
        raise SystemExit(f'未知检查 {name}')

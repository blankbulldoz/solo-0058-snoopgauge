"""Bounded checks against the production HTTP entry points."""

from copy import deepcopy
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .codec import decode, encode
from .server import create_server


def port(run, frame, name):
    return next(row for row in run['frames'][frame]['ports'] if row['port'] == name)


def check_handoff(call, document):
    """双录交接：偏移枚举、一对一最大配对与四类结论的端到端核对。"""
    report = call('/api/handoff', document)
    assert report['schema'] == 'snoopgauge-handoff-1'
    assert report['alignment']['offsets'] == [-1, 0, 1]
    summary = report['summary']
    assert summary['categories'] == {
        'upstream-not-uplinked': 2,
        'handoff-supported': 5,
        'not-found-covered': 1,
        'inconclusive': 2,
    }, summary['categories']
    assert summary['all_conclusive'] is False and summary['unresolved'] == 2

    verdicts = {row['upstream']: row for row in report['verdicts']}
    assert set(verdicts) == {
        'u-g0', 'u-g1', 'u-g2a', 'u-g2b', 'u-g3', 'u-g4', 'u-g5', 'u-g7', 'u-g8', 'u-g9'}

    # VLAN 重标（120 -> 320）且延时恰在上限边界：所有偏移下都配对。
    g0 = verdicts['u-g0']
    assert g0['category'] == 'handoff-supported' and g0['vlan_mapped'] == 320
    assert g0['representative']['down'] == 'd-g0'
    assert next(s for s in g0['scenarios'] if s['offset'] == -1)['delay'] == 4

    # 稳定交接：唯一副本，两边镜像/端口证据可回查。
    g1 = verdicts['u-g1']
    assert g1['category'] == 'handoff-supported' and not g1['partner_changes']
    up_uplink = port(report['upstream'], 'u-g1', 'u-uplink')
    assert up_uplink['forward'] and up_uplink['reason'] == 'listener'
    assert up_uplink['evidence']['status'] == 'confirmed'
    dn_desk = port(report['downstream'], 'd-g1', 'd-desk')
    assert dn_desk['forward'] and dn_desk['evidence']['status'] == 'confirmed'
    assert report['downstream']['frames']['d-g1']['port'] == 'd-uplink'

    # 现象一：重复报文的配对对象随偏移改变（o=0 交叉认领），交接结论不变。
    ga, gb = verdicts['u-g2a'], verdicts['u-g2b']
    assert ga['category'] == gb['category'] == 'handoff-supported'
    assert ga['partner_changes'] and gb['partner_changes']
    assert ga['partner_by_offset'] == {'-1': 'd-g2a', '0': 'd-g2b', '1': 'd-g2a'}
    assert gb['partner_by_offset'] == {'-1': 'd-g2b', '0': 'd-g2a', '1': 'd-g2b'}
    cross_zero = next(run for run in report['offset_runs'] if run['offset'] == 0)
    assert {(p['up'], p['down'], p['delay']) for p in cross_zero['pairs']} >= {
        ('u-g2a', 'd-g2b', 4), ('u-g2b', 'd-g2a', 0)}

    # 一对一约束：每个偏移的配对端点都不重复，且配对数等于最大基数。
    for run in report['offset_runs']:
        ups = [p['up'] for p in run['pairs']]
        downs = [p['down'] for p in run['pairs']]
        assert len(ups) == len(set(ups)) == run['max_pairs']
        assert len(downs) == len(set(downs)) == run['max_pairs']
        assert set(run['matched_upstream']) == set(ups)
        assert set(run['matched_downstream']) == set(downs)
    assert [run['max_pairs'] for run in report['offset_runs']] == [5, 5, 6]

    # 现象二：同一报文是否交接随允许偏移改变 -> 不能定论（偏移不足）。
    g3 = verdicts['u-g3']
    assert g3['category'] == 'inconclusive' and g3['reason'] == 'offset-consistency'
    assert g3['paired_offsets'] == [1]
    assert [s['status'] for s in g3['scenarios']] == ['none', 'none', 'paired']

    # 采全且可比的时段内所有偏移都找不到 -> 明确的未交接。
    g4 = verdicts['u-g4']
    assert g4['category'] == 'not-found-covered' and g4['reason'] == 'absent-in-full-capture'
    assert all(s['coverage']['covered'] for s in g4['scenarios'])

    # 预期到达区间越过采全窗口边界 -> 覆盖不足，不能定论。
    g5 = verdicts['u-g5']
    assert g5['category'] == 'inconclusive' and g5['reason'] == 'coverage-insufficient'
    assert not any(s['coverage']['covered'] for s in g5['scenarios'])

    # 上游根本未预测从上联发出：剪枝 + 上联镜像确认未投递。
    g7 = verdicts['u-g7']
    assert g7['category'] == 'upstream-not-uplinked' and g7['reason'] == 'pruned'
    assert port(report['upstream'], 'u-g7', 'u-uplink')['evidence']['status'] == 'confirmed-absent'
    # 同组同源同长度的下游诱饵副本不得被认领。
    d7 = next(row for row in report['downstream_uplink'] if row['downstream'] == 'd-g7')
    assert d7['ever_matched'] is False and d7['unclaimed_reason'] == 'upstream-not-uplinked'
    assert d7['same_key_upstream'][0]['upstream'] == 'u-g7'

    # 上联口断开期间的帧：端口代次证据可回查。
    g8 = verdicts['u-g8']
    assert g8['category'] == 'upstream-not-uplinked' and g8['reason'] == 'port-down'
    link = g8['uplink']['link']
    assert link['up'] is False and link['generation'] == 1 and link['event'] == 'u-down-up'

    # 链路恢复并重新获取资格后的尾部帧仍稳定交接，落在第二个采全时段。
    g9 = verdicts['u-g9']
    assert g9['category'] == 'handoff-supported' and g9['representative']['down'] == 'd-g9'
    assert g9['uplink']['link']['generation'] == 2 and g9['uplink']['link']['event'] == 'u-up-up'

    # 结果确定可复算。
    assert call('/api/handoff', document) == report

    # 页面与脚本入口随服务提供。
    assert '双录交接'.encode() in call('/handoff')
    assert b'/api/handoff' in call('/assets/handoff.js')

    # 输入校验：偏移跨度、VLAN 对应、缺字段都返回带信息的 422。
    wide = deepcopy(document)
    wide['alignment']['offset_range'] = [-5000, 5000]
    assert '偏移' in call('/api/handoff', wide, 422)['error']
    bad_vlan = deepcopy(document)
    bad_vlan['alignment']['vlan_map'] = {'110': 999}
    assert 'VLAN' in call('/api/handoff', bad_vlan, 422)['error']
    missing = deepcopy(document)
    del missing['alignment']['max_delay']
    assert 'max_delay' in call('/api/handoff', missing, 422)['error']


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
    if name == 'handoff':
        example = 'handoff'
    document = call('/api/sample/' + example)
    if name == 'handoff':
        check_handoff(call, document)
        return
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
    elif name == 'web':
        assert '二层组播回放台'.encode() in call('/')
        assert b'configureEditor' in call('/assets/main.js')
        assert len(study['left']['frames']) == 10
    else:
        raise SystemExit(f'未知检查 {name}')

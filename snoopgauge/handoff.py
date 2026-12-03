"""交接复核回归：等价重排放行，镜像证据篡改两组拒绝。

现场交接把回放凭据拿到另一台机器复核时要回答：复核只查外层完整性，
还是能识别出口列表不变、但镜像证据已经变化的输入。本模块在全新服务实例上
用 bench 样例（重叠窗口 tap-leaf-a/tap-leaf-b、多个同刻事件）给出答案：

1. 只改变传输排列的输入与原凭据等价，必须放行；
2. 只改变镜像证据、出口集合不变的输入，结果摘要必须变化；
3. 旧结果摘要 + 与所携内容相符的外层，必须被结果摘要关卡拒绝；
4. 有效的新结果摘要 + 旧外层指纹，必须被外层指纹关卡拒绝；
5. 证据变化后的新凭据作为对照，必须能通过。

外层在此仅用标准库独立重算，不导入 snoopgauge.receipt 等生产封装，
以交叉核对生产实现。断言消息标注关卡与变化类别，失败位置即漏检位置。

运行：python3 -m snoopgauge --check=handoff
"""

from copy import deepcopy
import hashlib
import json


def canonical(value):
    """规范线格式（键排序、紧凑分隔）。与生产封装算法一致，但在此独立实现。"""
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def permuted(document):
    """只改变传输排列：同刻事件块、端口、VLAN、覆盖窗口与目击的到达顺序。

    事件处理顺序由 (tick, seq) 决定，拓扑、覆盖与目击均按内容索引，
    归一化结果与签发的凭据必须与原输入一致。
    """
    value = deepcopy(document)
    value['recording']['events'].reverse()
    value['recording']['ports'].reverse()
    value['recording']['vlans'].reverse()
    value['observation']['windows'].reverse()
    value['observation']['seen'].reverse()
    return value


def evidence_mutated(document):
    """只改变镜像证据：撤掉重叠窗口 tap-leaf-a 与仅它覆盖的目击。

    tap-leaf-a [0,5) 与 tap-leaf-b [4,13) 在 (VLAN 110, leaf) 上重叠。撤掉前者后：
    - p-live@leaf（tick 2）失去唯一覆盖，confirmed → uncovered；
    - p-alias@leaf（tick 2）失去唯一覆盖，confirmed-absent → uncovered；
    - p-wait@leaf（tick 4）仍被 tap-leaf-b 覆盖，判定不变，仅少一条覆盖窗口。
    镜像是观测输入、不参与预测，出口集合不变。
    """
    value = deepcopy(document)
    windows = value['observation']['windows']
    value['observation']['windows'] = [row for row in windows if row['id'] != 'tap-leaf-a']
    sightings = value['observation']['seen']
    value['observation']['seen'] = [row for row in sightings if (row['frame'], row['port']) != ('p-live', 'leaf')]
    return value


def evidence_rows(run):
    return {(frame['id'], port['port']): port['evidence'] for frame in run['frames'].values() for port in frame['ports']}


def assert_predictions_unchanged(before, after):
    for side in ('left', 'right'):
        old_frames, new_frames = before[side]['frames'], after[side]['frames']
        assert old_frames.keys() == new_frames.keys(), f'{side} 回放的数据报集合不应随证据变化'
        for frame_id, old in old_frames.items():
            new = new_frames[frame_id]
            assert old['egress'] == new['egress'], \
                f'出口集合不应随镜像证据变化 · {side} {frame_id}：{old["egress"]} → {new["egress"]}'
            for old_port, new_port in zip(old['ports'], new['ports'], strict=True):
                assert old_port['port'] == new_port['port']
                assert (old_port['forward'], old_port['reason']) == (new_port['forward'], new_port['reason']), \
                    f'逐端口预测不应随镜像证据变化 · {side} {frame_id} {old_port["port"]}'
    assert before['changes'] == after['changes'], '策略对照只读出口集合，不应随镜像证据变化'


def assert_evidence_diff(before, after):
    expected = {('p-live', 'leaf'), ('p-alias', 'leaf'), ('p-wait', 'leaf')}
    for side in ('left', 'right'):
        old_rows, new_rows = evidence_rows(before[side]), evidence_rows(after[side])
        changed = {key for key in old_rows if old_rows[key] != new_rows[key]}
        assert changed == expected, f'{side} 证据变化应为 {sorted(expected)}，实际为 {sorted(changed)}'
        old_live, new_live = old_rows[('p-live', 'leaf')], new_rows[('p-live', 'leaf')]
        assert (old_live['status'], new_live['status']) == ('confirmed', 'uncovered'), \
            f'p-live@leaf 失去唯一覆盖窗口，判定应 confirmed → uncovered，实际 {old_live["status"]} → {new_live["status"]}'
        old_alias, new_alias = old_rows[('p-alias', 'leaf')], new_rows[('p-alias', 'leaf')]
        assert (old_alias['status'], new_alias['status']) == ('confirmed-absent', 'uncovered'), \
            f'p-alias@leaf 失去唯一覆盖窗口，判定应 confirmed-absent → uncovered，实际 {old_alias["status"]} → {new_alias["status"]}'
        old_wait, new_wait = old_rows[('p-wait', 'leaf')], new_rows[('p-wait', 'leaf')]
        assert old_wait['windows'] == ['tap-leaf-a', 'tap-leaf-b'] and new_wait['windows'] == ['tap-leaf-b'], \
            f'p-wait@leaf 应少一条覆盖窗口，实际 {old_wait["windows"]} → {new_wait["windows"]}'
        assert old_wait['status'] == new_wait['status'] == 'confirmed', \
            f'p-wait@leaf 判定应保持 confirmed，实际 {old_wait["status"]} → {new_wait["status"]}'


def assert_tally_delta(before, after):
    for side in ('left', 'right'):
        old_counts, new_counts = before[side]['totals']['evidence'], after[side]['totals']['evidence']
        delta = {key: new_counts.get(key, 0) - old_counts.get(key, 0) for key in old_counts.keys() | new_counts.keys()}
        delta = {key: value for key, value in delta.items() if value}
        assert delta == {'confirmed': -1, 'confirmed-absent': -1, 'uncovered': 2}, \
            f'{side} 证据计数变化应为 confirmed-1、confirmed-absent-1、uncovered+2，实际 {delta}'


def must_reject(call, forged, label):
    try:
        response = call('/api/verify', forged, 422)
    except AssertionError:
        raise AssertionError(f'{label}：篡改凭据未被拒绝') from None
    assert '不一致' in response['error'], f'{label}：拒绝理由须指向凭据不一致，实际为 {response.get("error")}'


def run(call, document, study):
    # 基线：本实例签发原始凭据并复核通过
    receipt = call('/api/receipt', document)
    response = call('/api/verify', receipt)
    assert response['valid'] and response['fingerprint'] == receipt['fingerprint'], '原始凭据须通过复核'
    assert response['input'] == receipt['input'], '复核返回的可复算输入须与凭据所携一致'

    # 一、等价重排：只改变传输排列，须能用原凭据
    shuffled = permuted(document)
    assert call('/api/normalize', shuffled) == receipt['input'], '等价重排只改变传输排列，归一化结果必须不变'
    resealed = call('/api/receipt', shuffled)
    assert resealed == receipt, '等价重排必须签发同一份凭据'
    assert call('/api/verify', resealed)['valid'], '等价重排须能用原凭据通过复核'

    # 二、只改变镜像证据：逐包断言预测不变、证据如预期变化
    mutated = evidence_mutated(document)
    mutated_study = call('/api/study', mutated)
    assert_predictions_unchanged(study, mutated_study)
    assert_evidence_diff(study, mutated_study)
    assert_tally_delta(study, mutated_study)

    # 独立重算外层（不经过生产封装），并与生产封装交叉核对
    mutated_input = call('/api/normalize', mutated)
    payload = dict(schema=receipt['schema'], input=mutated_input, result=digest(mutated_study))
    fingerprint = digest(payload)
    control = call('/api/receipt', mutated)
    assert (control['result'], control['fingerprint']) == (payload['result'], fingerprint), \
        '生产封装须与独立重算一致'
    assert control['result'] != receipt['result'], '证据变化后结果摘要必须变化'
    assert call('/api/verify', control)['valid'], '证据变化后的新凭据须能通过复核（对照）'

    # 三、两组篡改凭据都必须被拒绝
    # 旧结果摘要 + 与所携内容相符的外层：只查外层自洽的复核会放行，结果摘要关卡必须拦住
    stale_result = dict(payload, result=receipt['result'])
    stale_result['fingerprint'] = digest(stale_result)
    must_reject(call, stale_result, '结果摘要关卡漏检（旧结果摘要 + 相符外层）')
    # 有效的新结果摘要 + 旧外层指纹：只重算结果的复核会放行，外层指纹关卡必须拦住
    must_reject(call, dict(payload, fingerprint=receipt['fingerprint']), '外层指纹关卡漏检（有效新摘要 + 旧外层指纹）')

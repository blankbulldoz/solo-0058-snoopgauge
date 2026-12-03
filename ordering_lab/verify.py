"""ordering_lab 核对引擎：HTTP 全序枚举 + 独立预言机 + 手推规则锚点。

运行 ``python3 -m ordering_lab`` 时：
1. 校验仓库内派生录制与 family.py 定义一致，并经 /api/normalize 验证；
2. 用正常 HTTP 入口回放 examples/boundary.json，核对来源锚点；
3. 对碰撞族刻度 4 的 7 事件集合枚举全部 7! 合法 seq 顺序，每序都 POST
   /api/study，把服务结果与不依赖 snoopgauge 的 RuleOracle 逐包/逐端口/
   逐清退行比较，并核对“随序变化 / 恒定不变”的值域契约；
4. 核对同末态异中途代表对 A/B；
5. 核对无事件间隔录制的真实到期刻度与日志挂载刻度。

任何失败都会打印可定位信息（顺序排列、报文 id、端口、表项行），并把
完整现场写入 ordering_lab/out/failure.json。
"""

import json
import sys
import traceback
from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import permutations
from pathlib import Path

from . import family
from .oracle import RuleOracle
from .service import http_service

OUT_DIR = Path(__file__).resolve().parent / 'out'

# ---- 从录制规则独立手推的锚点事实（不来自服务输出快照） -----------------

#: 刻度 4 进入时必须先失效的四条行（内容恒为这些，cause 恒为 timeout）。
EXPECTED_T4_TIMEOUT = {
    ('member', 'timeout', 110, 'desk', '239.4.10.9', 4),
    ('member', 'timeout', 220, 'desk', '239.4.20.9', 4),
    ('router', 'timeout', 110, 'route', None, 4),
    ('router', 'timeout', 220, 'aux', None, 4),
}

#: 5040 个顺序里，关键坐标允许出现的全部取值（即“应随顺序变化”的契约）。
EXPECTED_DOMAINS = {
    'oc-f-110.egress': {(), ('route',), ('desk',), ('desk', 'route')},
    'oc-f-110.desk_reason': {('pruned', False), ('port-down', False), ('listener', True)},
    'oc-f-110.route_reason': {('pruned', False), ('router', True)},
    'oc-f-110.mode': {'registered', 'unknown-routers'},
    'oc-f-220.egress': {(), ('aux',)},
    'oc-f-220.desk_reason': {('pruned', False), ('port-down', False)},
    'oc-f-220.aux_reason': {('pruned', False), ('router', True)},
    'oc-f-end-110.egress': {('route',), ('desk', 'route')},
    'oc-f-end-220.egress': {('aux',)},
    'desk_final_link': {(True, 2), (False, 1)},
}

BOUNDARY_ANCHORS = {
    'tick4_ids_order': ['b-deadline', 'b-return', 'b-learn-router', 'b-after',
                        'b-link-down', 'b-link-up', 'b-recovered'],
    'frames': {
        'b-deadline': {'mode': 'unknown-routers', 'egress': []},
        'b-after': {'mode': 'registered', 'egress': ['desk', 'route']},
        'b-recovered': {'mode': 'unknown-routers', 'egress': ['route']},
        'b-before': {'mode': 'registered', 'egress': ['desk', 'route']},
        'b-down-source': {'mode': 'ingress-down', 'egress': []},
    },
    'b-deadline_timeout': {
        ('member', 'timeout', 110, 'desk', '239.4.10.9', 4),
        ('member', 'timeout', 220, 'desk', '239.4.10.9', 4),
        ('router', 'timeout', 110, 'route', None, 4),
    },
    'b-link-down_flush': {
        ('member', 'link-down', 110, 'desk', '239.4.10.9', 8, 'b-link-down'),
    },
    'closing_route_down': True,
    'closing_aux_router_retired': ('router', 'timeout', 220, 'aux', None, 10),
}

GAP_EXPECTED = {
    'deadline_tick': 4,
    'mount_tick': 7,
    'timeout_identities': {
        ('member', 'timeout', 110, 'desk', '239.4.10.9', 4),
        ('member', 'timeout', 220, 'desk', '239.4.20.9', 4),
        ('router', 'timeout', 110, 'route', None, 4),
        ('router', 'timeout', 220, 'aux', None, 4),
    },
    'mid_110_egress': ['desk', 'route'],
    'wake_110_egress': [],
    'closing_tick': 9,
}


class Failure(Exception):
    def __init__(self, message, artifact=None):
        super().__init__(message)
        self.artifact = artifact or {}


def row_identity(row):
    return (row.get('table'), row.get('cause'), row.get('vlan'), row.get('port'),
            row.get('group'), row.get('deadline'), row.get('trigger'))


def actual_bundle(left):
    return {
        'frames': {
            fid: {'mode': frame['mode'], 'egress': list(frame['egress']),
                  'ports': {row['port']: {'forward': row['forward'], 'reason': row['reason']}
                            for row in frame['ports']}}
            for fid, frame in left['frames'].items()
        },
        'steps': [
            {'id': step['id'], 'tick': step['tick'], 'seq': step['seq'],
             'effect': step['effect'], 'retired': step['retired']}
            for step in left['journal']
        ],
        'closing': {
            'tick': left['closing']['tick'],
            'retired': left['closing']['retired'],
            'links': {link['port']: {'up': link['up'], 'generation': link['generation'],
                                     'event': link['event']}
                      for link in left['closing']['links']},
            'listeners': left['closing']['listeners'],
            'routers': left['closing']['routers'],
        },
    }


def expected_bundle(pred):
    """把 RuleOracle 的预测整形为与 actual_bundle 相同的比较形状。"""
    bundle = {
        'frames': pred['frames'],
        'steps': pred['steps'],
        'closing': {
            'tick': pred['closing']['tick'],
            'retired': pred['closing']['retired'],
            'links': {link['port']: {'up': link['up'], 'generation': link['generation'],
                                     'event': link['event']}
                      for link in pred['closing']['links']},
            'listeners': pred['closing']['listeners'],
            'routers': pred['closing']['routers'],
        },
    }
    return bundle


def diff_bundles(expected, actual, order_label):
    """返回定位到 报文/端口/步骤/表项 的差异字符串列表。"""
    diffs = []
    for fid in sorted(set(expected['frames']) | set(actual['frames'])):
        ef = expected['frames'].get(fid)
        af = actual['frames'].get(fid)
        if ef is None or af is None:
            diffs.append(f'[{order_label}] 数据报 {fid}: 服务/预言机缺失 (expected={ef is not None}, actual={af is not None})')
            continue
        if ef['mode'] != af['mode']:
            diffs.append(f'[{order_label}] 数据报 {fid} mode: 规则预期 {ef["mode"]!r}，服务返回 {af["mode"]!r}')
        if ef['egress'] != af['egress']:
            diffs.append(f'[{order_label}] 数据报 {fid} 出口集合: 规则预期 {ef["egress"]}，服务返回 {af["egress"]}')
        for port in sorted(set(ef['ports']) | set(af['ports'])):
            ep = ef['ports'].get(port)
            ap = af['ports'].get(port)
            if ep != ap:
                diffs.append(f'[{order_label}] 数据报 {fid} 端口 {port}: 规则预期 {ep}，服务返回 {ap}')
    esteps = {s['id']: s for s in expected['steps']}
    asteps = {s['id']: s for s in actual['steps']}
    for sid in sorted(set(esteps) | set(asteps)):
        es, as_ = esteps.get(sid), asteps.get(sid)
        if es is None or as_ is None:
            diffs.append(f'[{order_label}] 日志步骤 {sid}: 缺失 (expected={es is not None}, actual={as_ is not None})')
            continue
        for field in ('tick', 'seq', 'effect'):
            if es[field] != as_[field]:
                diffs.append(f'[{order_label}] 事件 {sid} 步骤 {field}: 规则预期 {es[field]!r}，服务返回 {as_[field]!r}')
        if [row_identity(r) for r in es['retired']] != [row_identity(r) for r in as_['retired']]:
            diffs.append(f'[{order_label}] 事件 {sid} 清退行身份顺序不一致:\n'
                         f'    预期 {[row_identity(r) for r in es["retired"]]}\n'
                         f'    实际 {[row_identity(r) for r in as_["retired"]]}')
        else:
            # 身份一致时再核对行内富字段（报告来源/等待标记/查询来源/at）。
            for i, (er, ar) in enumerate(zip(es['retired'], as_['retired'])):
                for key in ('report', 'withdrawal', 'state', 'query', 'at'):
                    if er.get(key) != ar.get(key):
                        diffs.append(f'[{order_label}] 事件 {sid} 第 {i} 条清退行字段 {key}: '
                                     f'规则预期 {er.get(key)!r}，服务返回 {ar.get(key)!r}；行={row_identity(ar)}')
    ec, ac = expected['closing'], actual['closing']
    if ec['tick'] != ac['tick']:
        diffs.append(f'[{order_label}] closing.tick: 预期 {ec["tick"]}，实际 {ac["tick"]}')
    if ec['links'] != ac['links']:
        diffs.append(f'[{order_label}] closing 链路状态: 预期 {ec["links"]}，实际 {ac["links"]}')
    if [row_identity(r) for r in ec['retired']] != [row_identity(r) for r in ac['retired']]:
        diffs.append(f'[{order_label}] closing 清退行: 预期 {[row_identity(r) for r in ec["retired"]]}，'
                     f'实际 {[row_identity(r) for r in ac["retired"]]}')
    if ec['listeners'] != ac['listeners']:
        diffs.append(f'[{order_label}] closing 监听表: 预期 {ec["listeners"]}，实际 {ac["listeners"]}')
    if ec['routers'] != ac['routers']:
        diffs.append(f'[{order_label}] closing 路由器表: 预期 {ec["routers"]}，实际 {ac["routers"]}')
    return diffs


def post_study(client, doc):
    status, body = client.post('/api/study', doc)
    if status != 200:
        raise Failure(f'/api/study 返回 {status}: {body.get("error") if isinstance(body, dict) else body}',
                      artifact={'document': doc, 'response': body})
    return body


def post_normalize(client, doc):
    status, body = client.post('/api/normalize', doc)
    if status != 200:
        raise Failure(f'/api/normalize 返回 {status}: {body.get("error") if isinstance(body, dict) else body}',
                      artifact={'document': doc, 'response': body})
    return body


def order_label(perm):
    return '>'.join(e.replace('oc-', '') for e in perm)


def run(out_dir=OUT_DIR, verbose=True):
    out_dir.mkdir(parents=True, exist_ok=True)
    stale_failure = out_dir / 'failure.json'
    if stale_failure.exists():
        stale_failure.unlink()
    report = {'started_at': datetime.now(timezone.utc).isoformat(), 'phases': {}}
    failures = []

    def log(message):
        if verbose:
            print(message, flush=True)

    try:
        with http_service() as client:
            base = client.base_url
            log(f'服务入口：临时回环 HTTP {base}（snoopgauge.server · /api/normalize · /api/study）')

            # ---- 阶段 0：派生录制文件与 family 定义同步且可归一化 ----
            log('\n[1/5] 核对仓库内派生录制（与 family.py 派生定义一致性 + /api/normalize）')
            checked = {
                'collision': (family.RECORDING_FILES['collision'], family.build_collision_doc(family.ORDER_A)),
                'pair-b': (family.RECORDING_FILES['pair-b'], family.build_collision_doc(family.ORDER_B)),
                'gap': (family.RECORDING_FILES['gap'], family.build_gap_doc()),
            }
            file_docs = {}
            for name, (path, built) in checked.items():
                if not path.exists():
                    raise Failure(f'缺少派生录制文件 {path}；请先运行 python3 -m ordering_lab.build_recordings')
                on_disk = json.loads(path.read_text(encoding='utf-8'))
                if on_disk != built:
                    raise Failure(f'录制文件 {path.name} 与 family.py 的派生定义不一致；'
                                  f'请运行 python3 -m ordering_lab.build_recordings 重新生成')
                normalized = post_normalize(client, on_disk)
                file_docs[name] = on_disk
                log(f'  ✓ {path.relative_to(family.REPO_ROOT)}  ({len(on_disk["recording"]["events"])} 事件, 归一化 200)')
            report['phases']['recordings'] = 'ok'

            # ---- 阶段 2：来源锚点 examples/boundary.json ----
            log('\n[2/5] 来源锚点：经 HTTP 回放 examples/boundary.json 并手推断言')
            boundary_doc = json.loads(family.BOUNDARY_PATH.read_text(encoding='utf-8'))
            boundary_study = post_study(client, boundary_doc)
            bl = boundary_study['left']
            for fid, expect in BOUNDARY_ANCHORS['frames'].items():
                frame = bl['frames'][fid]
                if frame['mode'] != expect['mode'] or frame['egress'] != expect['egress']:
                    raise Failure(f'boundary 锚点数据报 {fid}: 预期 {expect}，'
                                   f'实际 mode={frame["mode"]} egress={frame["egress"]}')
            t4 = [(s['id'], s['seq']) for s in bl['journal'] if s['tick'] == 4]
            if [sid for sid, _ in t4] != BOUNDARY_ANCHORS['tick4_ids_order'] or \
                    [seq for _, seq in t4] != list(range(7)):
                raise Failure(f'boundary tick4 同刻顺序异常: {t4}')
            deadline_step = next(s for s in bl['journal'] if s['id'] == 'b-deadline')
            got_timeout = {row_identity(r)[:6] for r in deadline_step['retired'] if r['cause'] == 'timeout'}
            if got_timeout != BOUNDARY_ANCHORS['b-deadline_timeout']:
                raise Failure(f'boundary b-deadline 步骤 timeout 行不符: {got_timeout}')
            down_step = next(s for s in bl['journal'] if s['id'] == 'b-link-down')
            got_flush = {row_identity(r) for r in down_step['retired']}
            if got_flush != BOUNDARY_ANCHORS['b-link-down_flush']:
                raise Failure(f'boundary b-link-down 清退行不符: {got_flush}')
            route_link = next(l for l in bl['closing']['links'] if l['port'] == 'route')
            if route_link['up'] != (not BOUNDARY_ANCHORS['closing_route_down']):
                raise Failure('boundary closing route 链路状态不符')
            closing_ids = {row_identity(r)[:6] for r in bl['closing']['retired']}
            if BOUNDARY_ANCHORS['closing_aux_router_retired'][:6] not in closing_ids:
                raise Failure(f'boundary closing 缺少 aux/220 dl10 到期行: {closing_ids}')
            log('  ✓ b-deadline 无出口 / b-after=[desk,route] / b-recovered=[route]')
            log('  ✓ tick4 七条事件 seq 0..6；timeout 三条与 link-down 一条原因、期限、触发源均正确')
            log('  ✓ tick6 route 断链 ingress-down；b-tail 的 aux/220 于 closing(tick11) 记真实期限 10 到期')
            report['phases']['boundary_anchor'] = 'ok'

            # ---- 阶段 3：碰撞族全序枚举（7! = 5040） ----
            core = list(family.CORE_IDS)
            total = 0
            matches = 0
            class_counter = Counter()
            class_examples = {}
            domains = {key: set() for key in EXPECTED_DOMAINS}
            invariant_violations = []
            first_failure = None
            template_doc = file_docs['collision']
            oracle = RuleOracle(template_doc)
            matrix = []

            log(f'\n[3/5] 碰撞族全序枚举：同刻核心 {len(core)} 事件，合法顺序 {len(list(permutations(core)))} 个')
            for index, perm in enumerate(permutations(core)):
                total += 1
                assign = {event_id: seq for seq, event_id in enumerate(perm)}
                variant = deepcopy_doc(template_doc)
                for event in variant['recording']['events']:
                    if event['id'] in assign:
                        event['seq'] = assign[event['id']]
                study = post_study(client, variant)
                actual = actual_bundle(study['left'])
                expected = expected_bundle(oracle.predict(assign))
                diffs = diff_bundles(expected, actual, f'#{index:04d} {order_label(perm)}')
                order_ok = not diffs
                if diffs:
                    failures.extend(diffs[:20])
                    if first_failure is None:
                        first_failure = {
                            'phase': 'collision-enumeration', 'order_index': index,
                            'order': list(perm), 'seq_assignment': assign,
                            'diffs': diffs, 'variant_document': variant,
                            'expected_bundle': expected, 'actual_bundle': actual,
                        }
                else:
                    matches += 1

                # ---- 全局不变量与取值域（直接检查服务实际读数） ----
                t4_rows = [r for s in study['left']['journal'] if s['tick'] == 4 for r in s['retired']]
                timeout_ids = {row_identity(r)[:6] for r in t4_rows if r['cause'] == 'timeout'}
                mount_steps = [s['id'] for s in study['left']['journal']
                               if s['tick'] == 4 and any(r['cause'] == 'timeout' for r in s['retired'])]
                if timeout_ids != EXPECTED_T4_TIMEOUT or mount_steps != [perm[0]]:
                    invariant_violations.append(
                        f'#{index:04d} {order_label(perm)}: timeout 集合={timeout_ids} 挂载步={mount_steps} 首事件={perm[0]}')
                f110 = study['left']['frames']['oc-f-110']
                f220 = study['left']['frames']['oc-f-220']
                e110 = study['left']['frames']['oc-f-end-110']
                e220 = study['left']['frames']['oc-f-end-220']
                desk_row_110 = next(r for r in f110['ports'] if r['port'] == 'desk')
                route_row_110 = next(r for r in f110['ports'] if r['port'] == 'route')
                desk_row_220 = next(r for r in f220['ports'] if r['port'] == 'desk')
                aux_row_220 = next(r for r in f220['ports'] if r['port'] == 'aux')
                desk_link = next(l for l in study['left']['closing']['links'] if l['port'] == 'desk')
                domains['oc-f-110.egress'].add(tuple(f110['egress']))
                domains['oc-f-110.desk_reason'].add((desk_row_110['reason'], desk_row_110['forward']))
                domains['oc-f-110.route_reason'].add((route_row_110['reason'], route_row_110['forward']))
                domains['oc-f-110.mode'].add(f110['mode'])
                domains['oc-f-220.egress'].add(tuple(f220['egress']))
                domains['oc-f-220.desk_reason'].add((desk_row_220['reason'], desk_row_220['forward']))
                domains['oc-f-220.aux_reason'].add((aux_row_220['reason'], aux_row_220['forward']))
                domains['oc-f-end-110.egress'].add(tuple(e110['egress']))
                domains['oc-f-end-220.egress'].add(tuple(e220['egress']))
                domains['desk_final_link'].add((desk_link['up'], desk_link['generation']))
                sig = (tuple(f110['egress']), desk_row_110['reason'], tuple(f220['egress']),
                       desk_row_220['reason'], tuple(e110['egress']), tuple(e220['egress']),
                       desk_link['up'], desk_link['generation'])
                class_counter[sig] += 1
                class_examples.setdefault(sig, list(perm))
                matrix.append(dict(index=index, order=list(perm), label=order_label(perm),
                                   f110_egress=f110['egress'], f220_egress=f220['egress'],
                                   end110_egress=e110['egress'], end220_egress=e220['egress'],
                                   desk_final=(desk_link['up'], desk_link['generation']),
                                   oracle_match=order_ok))
                if (index + 1) % 1000 == 0:
                    log(f'  …已枚举 {index + 1}/{total}，预言机一致 {matches}')

            report['phases']['collision_enumeration'] = {
                'total_orders': total, 'oracle_matches': matches,
                'equivalence_classes': len(class_counter),
            }
            log(f'  ✓ 全序 {total} 个；独立预言机逐字段一致 {matches}/{total}')
            log(f'  ✓ 读数等价类 {len(class_counter)} 个；tick4 到期行内容/挂载不变量违反 '
                f'{len(invariant_violations)} 处')

            domain_violations = []
            for key, expected_values in EXPECTED_DOMAINS.items():
                actual_values = domains[key]
                if actual_values != expected_values:
                    domain_violations.append(
                        f'取值域 {key}: 规则推导 {sorted(expected_values, key=str)}，'
                        f'服务实测 {sorted(actual_values, key=str)}')
            if invariant_violations:
                first_failure = first_failure or {'phase': 'collision-invariant',
                                                 'diffs': invariant_violations[:20]}
                failures.extend(invariant_violations[:20])
            if domain_violations:
                first_failure = first_failure or {'phase': 'collision-domain',
                                                   'diffs': domain_violations}
                failures.extend(domain_violations)
            log('  关键坐标取值域（随序变化的完整值域）:')
            for key in EXPECTED_DOMAINS:
                log(f'    - {key}: {sorted(domains[key], key=str)}')

            report['classes'] = [
                {'signature': list(sig), 'count': count, 'example_order': class_examples[sig]}
                for sig, count in class_counter.most_common()
            ]
            report['coordinate_domains'] = {key: sorted(value, key=str)
                                            for key, value in domains.items()}
            report['matrix'] = matrix

            if first_failure is not None:
                write_failure(out_dir, first_failure)
                raise Failure('碰撞族全序核对发现差异，详见 ordering_lab/out/failure.json',
                              artifact=first_failure)

            # ---- 阶段 4：同末态 / 异中途代表对 A vs B ----
            log('\n[4/5] 同末态·异中途代表对：oc-collision(顺序A) vs oc-pair-b(顺序B)')
            study_a = post_study(client, file_docs['collision'])
            study_b = post_study(client, file_docs['pair-b'])
            oracle_a = RuleOracle(file_docs['collision']).predict()
            oracle_b = RuleOracle(file_docs['pair-b']).predict()
            diffs_a = diff_bundles(expected_bundle(oracle_a), actual_bundle(study_a['left']), 'pair-A')
            diffs_b = diff_bundles(expected_bundle(oracle_b), actual_bundle(study_b['left']), 'pair-B')
            if diffs_a or diffs_b:
                raise Failure('代表对录制与预言机不一致',
                              artifact={'diffs': diffs_a + diffs_b})
            ca, cb = actual_bundle(study_a['left'])['closing'], actual_bundle(study_b['left'])['closing']
            if ca != cb:
                raise Failure(f'代表对末态应当完全相同，实际 closing 不同:\nA={ca}\nB={cb}')
            a_f110 = study_a['left']['frames']['oc-f-110']
            b_f110 = study_b['left']['frames']['oc-f-110']
            if a_f110['egress'] != [] or b_f110['egress'] != ['desk', 'route']:
                raise Failure(f'代表对中途读数契约不符: A oc-f-110={a_f110["egress"]}, '
                              f'B oc-f-110={b_f110["egress"]}（预期 [] vs ["desk","route"]）')
            a_mount = next(s['id'] for s in study_a['left']['journal']
                           if s['tick'] == 4 and any(r['cause'] == 'timeout' for r in s['retired']))
            b_mount = next(s['id'] for s in study_b['left']['journal']
                           if s['tick'] == 4 and any(r['cause'] == 'timeout' for r in s['retired']))
            if (a_mount, b_mount) != ('oc-f-110', 'oc-f-220'):
                raise Failure(f'代表对到期挂载步不符: A={a_mount}, B={b_mount}')
            pair_info = {
                'A_order': list(family.ORDER_A), 'B_order': list(family.ORDER_B),
                'A': {'file': 'recordings/oc-collision.json', 'mount_step': a_mount,
                      'oc-f-110_egress': a_f110['egress'],
                      'oc-f-110_desk_reason': next(r['reason'] for r in a_f110['ports'] if r['port'] == 'desk')},
                'B': {'file': 'recordings/oc-pair-b.json', 'mount_step': b_mount,
                      'oc-f-110_egress': b_f110['egress'],
                      'oc-f-110_desk_reason': next(r['reason'] for r in b_f110['ports'] if r['port'] == 'desk')},
                'closing_identical': True,
            }
            report['headline_pair'] = pair_info
            log(f'  ✓ 末态 closing 完全相同（desk up/gen2；清退行同为两条 dl=8 路由器 timeout）')
            log(f'  ✓ 同一报文 oc-f-110 中途出口：A={a_f110["egress"]}（desk 原因 pruned）'
                f'  vs  B={b_f110["egress"]}（desk 原因 listener）')
            log(f'  ✓ tick4 到期行挂载步随首事件变化：A→{a_mount}，B→{b_mount}')

            # ---- 阶段 5：无事件间隔的真实到期刻度 vs 日志挂载刻度 ----
            log('\n[5/5] 无事件间隔录制 oc-gap：真实到期刻度 vs 日志挂载刻度')
            gap_doc = file_docs['gap']
            gap_study = post_study(client, gap_doc)
            gap_pred = RuleOracle(gap_doc).predict()
            gap_diffs = diff_bundles(expected_bundle(gap_pred), actual_bundle(gap_study['left']), 'gap')
            if gap_diffs:
                raise Failure('oc-gap 与预言机不一致', artifact={'diffs': gap_diffs})
            gl = gap_study['left']
            wake1 = next(s for s in gl['journal'] if s['id'] == 'g-wake-110')
            wake2 = next(s for s in gl['journal'] if s['id'] == 'g-wake-220')
            mid = gl['frames']['g-f-mid-110']
            wake_frame = gl['frames']['g-wake-110']
            gap_timeout = {row_identity(r)[:6] for r in wake1['retired'] if r['cause'] == 'timeout'}
            journal_ticks = sorted({s['tick'] for s in gl['journal']})
            checks = {
                'timeout_rows': gap_timeout == GAP_EXPECTED['timeout_identities'],
                'deadline_tick_is_4': all(r['deadline'] == GAP_EXPECTED['deadline_tick']
                                          for r in wake1['retired'] if r['cause'] == 'timeout'),
                'mount_step_tick_is_7': wake1['tick'] == GAP_EXPECTED['mount_tick'],
                'no_journal_step_at_deadline_tick': GAP_EXPECTED['deadline_tick'] not in journal_ticks,
                'second_wake_step_has_no_retired': wake2['retired'] == [],
                'mid_frame_egress': mid['egress'] == GAP_EXPECTED['mid_110_egress'],
                'wake_frame_egress': wake_frame['egress'] == GAP_EXPECTED['wake_110_egress'],
                'closing_tick': gl['closing']['tick'] == GAP_EXPECTED['closing_tick'],
                'closing_retired_empty': gl['closing']['retired'] == [],
            }
            failed_checks = [name for name, ok in checks.items() if not ok]
            if failed_checks:
                raise Failure(f'oc-gap 刻度核对失败: {failed_checks}\n'
                              f'wake1={wake1}\njournal_ticks={journal_ticks}\nclosing={gl["closing"]}',
                              artifact={'checks': checks, 'journal': gl['journal'], 'closing': gl['closing']})
            report['gap_clock'] = {
                'real_deadline_tick': 4, 'journal_mount_tick': 7,
                'journal_ticks': journal_ticks,
                'mounted_on_step': 'g-wake-110',
                'timeout_identities': sorted(gap_timeout),
                'checks': checks,
            }
            log('  ✓ 四条动态表项真实期限 deadline=4（落在 tick 3..6 无事件空窗内）')
            log('  ✓ 日志在 tick=7 首个事件 g-wake-110 步骤挂载这些 timeout 行（step.tick=7）')
            log('  ✓ 日志中不存在 tick=4 步骤；同刻第二包 g-wake-220 步骤无清退行；closing(tick9) 不再重复清理')
            log('  ✓ tick2 中间包 g-f-mid-110 出口 [desk,route]；tick7 唤醒包 g-wake-110 出口 []')

    except Failure as error:
        report['ok'] = False
        report['error'] = str(error)
        artifact = dict(error.artifact or {})
        artifact.setdefault('error', str(error))
        write_failure(out_dir, artifact)
        write_report(out_dir, report)
        print('\n❌ 核对失败：' + str(error), file=sys.stderr)
        print(f'   现场与定位信息：{out_dir / "failure.json"}', file=sys.stderr)
        return 1
    except Exception as error:  # 服务/环境级错误也要落盘并给出定位
        report['ok'] = False
        report['error'] = f'{type(error).__name__}: {error}'
        report['traceback'] = traceback.format_exc()
        write_failure(out_dir, {'error': report['error'], 'traceback': report['traceback']})
        write_report(out_dir, report)
        print(f'\n💥 运行异常：{type(error).__name__}: {error}', file=sys.stderr)
        print(traceback.format_exc(), file=sys.stderr)
        return 2

    report['ok'] = True
    write_report(out_dir, report)
    log('\n' + '=' * 72)
    log(f'✅ ordering_lab 全部通过：{report["phases"]["collision_enumeration"]["total_orders"]} 个合法顺序'
        f'（7! 全枚举）× 两个 VLAN 的逐包出口/端口原因/清退原因均与独立规则预期一致；')
    log('   同末态异中途对、无事件间隔的到期/挂载刻度、boundary 来源锚点全部核对通过。')
    log(f'   机器可读报告：{out_dir / "order-matrix.json"}')
    log('=' * 72)
    return 0


def deepcopy_doc(doc):
    return json.loads(json.dumps(doc, ensure_ascii=False))


def write_report(out_dir, report):
    (out_dir / 'order-matrix.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')


def write_failure(out_dir, artifact):
    path = out_dir / 'failure.json'
    payload = {'written_at': datetime.now(timezone.utc).isoformat(), **artifact}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')

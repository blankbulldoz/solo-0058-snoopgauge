from . import RULESET
from .codec import digest
from .fields import InputError, record
from .workbench import load_workbench


def seal(workbench):
    payload = dict(schema=RULESET, input=workbench.document(), result=digest(workbench.study()))
    return dict(**payload, fingerprint=digest(payload))


def verify(value):
    row = record(value, '回放凭据', ('schema', 'input', 'result', 'fingerprint'))
    if row['schema'] != RULESET:
        raise InputError('不支持该回放规则版本')
    workbench = load_workbench(row['input'])
    receipt = seal(workbench)
    if row['result'] != receipt['result'] or row['fingerprint'] != receipt['fingerprint']:
        raise InputError('回放凭据不一致。请核对录制、策略和镜像证据')
    return dict(valid=True, fingerprint=receipt['fingerprint'], input=workbench.document())

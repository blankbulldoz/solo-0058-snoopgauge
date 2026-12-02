import hashlib
import json

from .fields import InputError


def object_pairs(pairs):
    result = {}
    for key, val in pairs:
        if key in result:
            raise InputError(f'JSON 字段重复。{key}')
        result[key] = val
    return result


def decode(data):
    def reject_constant(value):
        raise InputError(f'JSON 不支持 {value}')

    def bounded_int(value):
        if len(value.lstrip('-')) > 12:
            raise InputError('JSON 整数字段超出支持的输入范围')
        return int(value)

    try:
        return json.loads(data.decode('utf-8'), object_pairs_hook=object_pairs, parse_constant=reject_constant, parse_int=bounded_int)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise InputError('输入必须是 UTF-8 JSON，嵌套层级需适中') from error


def encode(data):
    return json.dumps(data, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(data):
    return hashlib.sha256(encode(data)).hexdigest()

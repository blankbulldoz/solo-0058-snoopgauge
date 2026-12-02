import re


class InputError(ValueError):
    pass


def record(value, label, required, optional=()):
    if not isinstance(value, dict):
        raise InputError(f'{label}必须是对象')
    missing = set(required) - value.keys()
    extra = value.keys() - set(required) - set(optional)
    if missing or extra:
        raise InputError(f'{label}字段不符。缺少 {sorted(missing)}，额外 {sorted(extra)}')
    return value


def vector(value, label, limit, minimum=0):
    if not isinstance(value, list) or not minimum <= len(value) <= limit:
        raise InputError(f'{label}必须是含 {minimum} 至 {limit} 项的数组')
    return value


def integer(value, label, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise InputError(f'{label}必须是 {lo} 至 {hi} 之间的整数')
    return value


def token(value, label):
    if not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,39}', value):
        raise InputError(f'{label}必须是 1 至 40 位字母、数字、点、横线或下划线')
    return value


def unique(values, label):
    if len(set(values)) != len(values):
        raise InputError(f'{label}存在重复项')
    return values

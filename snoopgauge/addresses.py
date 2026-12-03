from ipaddress import IPv4Address, IPv4Network

from .fields import InputError

LINK_LOCAL = IPv4Network('224.0.0.0/24')


def address(value, label):
    if not isinstance(value, str):
        raise InputError(f'{label}必须是 IPv4 字符串')
    try:
        return IPv4Address(value)
    except ValueError as error:
        raise InputError(f'{label}不是 IPv4 地址') from error


def group_address(value):
    addr = address(value, '组目的地址')
    if not addr.is_multicast:
        raise InputError('组目的地址必须在 224.0.0.0/4')
    return str(addr)


def source_address(value):
    addr = address(value, '数据源地址')
    if addr.is_multicast or addr.is_unspecified or int(addr) == 0xffffffff:
        raise InputError('数据源必须是可用的 IPv4 单播地址')
    return str(addr)


def is_link_local(group):
    return IPv4Address(group) in LINK_LOCAL


def multicast_mac(group):
    """RFC 1112 §6.4：IPv4 组播低 23 位映射到 01:00:5e:00:00:00 后的组播 MAC。"""
    low = int(IPv4Address(group)) & 0x007FFFFF
    octets = (0x01005E000000 | low).to_bytes(6, 'big')
    return ':'.join(f'{octet:02x}' for octet in octets)

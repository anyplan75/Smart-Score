# Copyright (c) 2026 anyplan75. All rights reserved.
"""같은 네트워크의 기기가 접속할 이 컴퓨터의 주소를 찾습니다."""

from __future__ import annotations

import ipaddress
import socket

# 여기로 보내려면 어느 주소를 쓸지만 물어봅니다. 실제로 보내는 것은 없습니다.
_PROBES = ("192.0.2.1", "192.168.0.1", "10.0.0.1", "172.16.0.1")


def lan_address() -> str | None:
    """공유기에서 받은 주소. 인터넷에 바로 열린 주소나 VPN 주소는 쓰지 않습니다."""
    for probe in _PROBES:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as query:
            try:
                query.connect((probe, 9))
                address = query.getsockname()[0]
            except OSError:
                continue
        if is_lan(address):
            return address
    return None


def is_lan(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return ip.version == 4 and any(ip in network for network in _LAN)


_LAN = [ipaddress.ip_network(text) for text in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]

import ipaddress
import os
import socket

# 不该被当成服务注册地址的网段：
# - 100.64.0.0/10：运营商级 NAT（RFC 6598），Tailscale / 部分 VPN 与虚拟网卡也用它。
#   本项目这台机器上出口 IP 就漂到过 100.78.x.x，网关按这个地址转发会直接超时。
# - 169.254.0.0/16：链路本地地址，只有本机链路内可见。
_UNUSABLE_NETWORKS = (
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("169.254.0.0/16"),
)


def _usable(ip: str) -> bool:
    """这个地址能不能作为服务注册地址对外宣告。"""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if addr.is_loopback or addr.is_link_local or addr.is_unspecified or addr.is_multicast:
        return False
    return not any(addr in net for net in _UNUSABLE_NETWORKS)


def get_local_ip() -> str:
    """
    服务注册用的地址。

    优先读环境变量 `NACOS_REGISTER_IP`：机器上只要有虚拟网卡或 VPN，
    「出口 IP」就不一定是别的进程能连上的那个地址（自动探测在这种机器上不可靠），
    显式指定才是确定的。没配才回退到自动探测，探测结果落在不可用网段时再退回 127.0.0.1。

    注意：这里只决定 agent 自己注册成什么地址，网关侧一律用 `lb://服务名` 走服务发现，
    不写死任何 IP。
    """
    explicit = os.getenv("NACOS_REGISTER_IP", "").strip()
    if explicit:
        return explicit

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip if _usable(ip) else "127.0.0.1"
    except Exception:
        return "127.0.0.1"

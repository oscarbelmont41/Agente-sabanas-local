"""
Guardia de salida de red (egress guard).

Se instala al arrancar el agente y bloquea cualquier conexión de red que no vaya
a un host de la lista permitida de la política (127.0.0.1 / localhost / ::1).
Así, aunque una librería intente "llamar a casa" (telemetría, descargas), la
conexión se corta y queda registrada en el log de auditoría.
"""

import ipaddress
import socket

from . import config
from .auditoria import registrar

_instalado = False
_connect_original = socket.socket.connect
_connect_ex_original = socket.socket.connect_ex


def _es_permitido(direccion) -> bool:
    if not isinstance(direccion, tuple) or not direccion:
        return True  # sockets UNIX u otros tipos locales
    host = str(direccion[0])
    if host in config.HOSTS_PERMITIDOS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _verificar(sock, direccion):
    if sock.family in (socket.AF_INET, socket.AF_INET6) and not _es_permitido(direccion):
        destino = f"{direccion[0]}:{direccion[1]}" if isinstance(direccion, tuple) else str(direccion)
        registrar("salida_red_bloqueada", destino=destino)
        raise PermissionError(f"Salida de red bloqueada por política: {destino}")


def _connect(self, direccion):
    _verificar(self, direccion)
    return _connect_original(self, direccion)


def _connect_ex(self, direccion):
    _verificar(self, direccion)
    return _connect_ex_original(self, direccion)


def instalar():
    global _instalado
    if not _instalado:
        socket.socket.connect = _connect
        socket.socket.connect_ex = _connect_ex
        _instalado = True
        registrar("guardia_salida_instalada", hosts_permitidos=sorted(config.HOSTS_PERMITIDOS))

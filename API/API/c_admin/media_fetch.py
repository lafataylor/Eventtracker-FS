"""IPv4 media downloads for Instagram CDN URLs.

2026-12-27: nightly scrapes logged
``HTTPSConnectionPool(host='instagram.<pop>.fna.fbcdn.net', port=443):
Max retries exceeded ... Network is unreachable`` on image and Reel
downloads. The production EC2 host has no IPv6 outbound route. urllib3
1.26 asks DNS with AF_UNSPEC whenever Python reports IPv6 support, and
some ``fna.fbcdn.net`` answers are AAAA-only (or AF_UNSPEC returns only
AAAA). Connecting to that address fails with errno 101 and the post is
dropped.

This module opens media sockets on AF_INET only. If the original
Instagram CDN name has no usable IPv4 address, the same path and query
are retried on ``scontent.cdninstagram.com``, which is the public
IPv4-reachable front for those objects.
"""
import logging
import socket
import threading
from socket import error as SocketError
from socket import timeout as SocketTimeout
from urllib.parse import urlparse, urlunparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import ConnectTimeoutError, NewConnectionError
from urllib3.poolmanager import PoolManager

logger = logging.getLogger('django')

FALLBACK_HOST = 'scontent.cdninstagram.com'
_CDN_SUFFIXES = ('.fbcdn.net', '.cdninstagram.com', '.fbcdn.com')

_tls = threading.local()


def ipv4_create_connection(
        address,
        timeout=socket._GLOBAL_DEFAULT_TIMEOUT,
        source_address=None,
        socket_options=None):
    """Connect to ``address`` using IPv4 only.

    Mirrors urllib3's create_connection, but passes AF_INET to
    getaddrinfo so an AAAA-only AF_UNSPEC answer cannot strand the
    download on an unroutable IPv6 edge.
    """
    host, port = address
    if host.startswith('['):
        host = host.strip('[]')
    err = None
    infos = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
    if not infos:
        raise OSError('No IPv4 address for %s' % host)
    for res in infos:
        af, socktype, proto, canonname, sa = res
        sock = None
        try:
            sock = socket.socket(af, socktype, proto)
            if socket_options:
                for opt in socket_options:
                    sock.setsockopt(*opt)
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sa)
            return sock
        except SocketError as exc:
            err = exc
            if sock is not None:
                sock.close()
    if err is not None:
        raise err
    raise OSError('getaddrinfo returns an empty list')


class _IPv4HTTPConnection(HTTPConnection):
    def _new_conn(self):
        extra_kw = {}
        if self.source_address:
            extra_kw['source_address'] = self.source_address
        if self.socket_options:
            extra_kw['socket_options'] = self.socket_options
        try:
            return ipv4_create_connection(
                (self._dns_host, self.port), self.timeout, **extra_kw
            )
        except SocketTimeout:
            raise ConnectTimeoutError(
                self,
                'Connection to %s timed out. (connect timeout=%s)'
                % (self.host, self.timeout),
            )
        except SocketError as exc:
            raise NewConnectionError(
                self,
                'Failed to establish a new connection: %s' % exc,
            )


class _IPv4HTTPSConnection(HTTPSConnection):
    def _new_conn(self):
        extra_kw = {}
        if self.source_address:
            extra_kw['source_address'] = self.source_address
        if self.socket_options:
            extra_kw['socket_options'] = self.socket_options
        try:
            return ipv4_create_connection(
                (self._dns_host, self.port), self.timeout, **extra_kw
            )
        except SocketTimeout:
            raise ConnectTimeoutError(
                self,
                'Connection to %s timed out. (connect timeout=%s)'
                % (self.host, self.timeout),
            )
        except SocketError as exc:
            raise NewConnectionError(
                self,
                'Failed to establish a new connection: %s' % exc,
            )


class _IPv4HTTPConnectionPool(HTTPConnectionPool):
    ConnectionCls = _IPv4HTTPConnection


class _IPv4HTTPSConnectionPool(HTTPSConnectionPool):
    ConnectionCls = _IPv4HTTPSConnection


class IPv4Adapter(HTTPAdapter):
    """requests adapter whose pools resolve and connect over IPv4."""

    def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
        self.poolmanager = PoolManager(
            num_pools=connections,
            maxsize=maxsize,
            block=block,
            **pool_kwargs
        )
        self.poolmanager.pool_classes_by_scheme = {
            'http': _IPv4HTTPConnectionPool,
            'https': _IPv4HTTPSConnectionPool,
        }


def ipv4_fallback_url(url):
    """Rewrite an Instagram CDN URL onto scontent.cdninstagram.com.

    Path and query stay intact so the signed object can still be fetched
    when the original ``fna.fbcdn.net`` name has no IPv4 address. Returns
    None when the URL is already on the fallback host or is not a Meta CDN.
    """
    if not url:
        return None
    parsed = urlparse(url)
    host = (parsed.hostname or '').lower()
    if not host or host == FALLBACK_HOST:
        return None
    if not (host.endswith(_CDN_SUFFIXES) or host in ('fbcdn.net', 'cdninstagram.com')):
        return None
    netloc = FALLBACK_HOST
    if parsed.port:
        netloc = '%s:%s' % (FALLBACK_HOST, parsed.port)
    return urlunparse(parsed._replace(netloc=netloc))


def _session():
    session = getattr(_tls, 'session', None)
    if session is None:
        session = requests.Session()
        adapter = IPv4Adapter()
        session.mount('http://', adapter)
        session.mount('https://', adapter)
        _tls.session = session
    return session


def _session_get(url, **kwargs):
    return _session().get(url, **kwargs)


def media_get(url, **kwargs):
    """GET a media URL over IPv4, with a CDN host fallback on connect failure."""
    try:
        return _session_get(url, **kwargs)
    except (requests.exceptions.ConnectionError, requests.exceptions.SSLError,
            socket.gaierror, OSError) as exc:
        alt = ipv4_fallback_url(url)
        if not alt:
            raise
        logger.warning(
            '[MEDIA_IPV4] %s failed (%s); retrying via %s',
            url, exc, alt,
        )
        return _session_get(alt, **kwargs)

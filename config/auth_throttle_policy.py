"""Strict, side-effect-free configuration and ingress policy for login throttling."""
from ipaddress import ip_address, ip_network
from urllib.parse import parse_qsl, urlsplit, urlunsplit


class InvalidIngress(ValueError):
    """A trustworthy client address could not be established."""


def proxy_networks(values):
    networks = []
    try:
        for value in values:
            network = ip_network(value, strict=True)
            if network.prefixlen == 0:
                raise ValueError
            networks.append(network)
    except (ValueError, TypeError):
        raise RuntimeError("AUTH_LOGIN_TRUSTED_PROXY_CIDRS requires explicit canonical CIDRs or IPs.") from None
    return tuple(networks)


def _address(value):
    if not isinstance(value, str) or not value or "%" in value:
        raise InvalidIngress("Invalid client address.")
    try:
        address = ip_address(value.strip())
    except ValueError:
        raise InvalidIngress("Invalid client address.") from None
    return getattr(address, "ipv4_mapped", None) or address


def client_address(meta, trusted):
    """Trust appended XFF hops only when the immediate peer is allowlisted."""
    remote = _address(meta.get("REMOTE_ADDR"))
    networks = proxy_networks(trusted)

    def is_proxy(address):
        return any(address.version == net.version and address in net for net in networks)

    if not is_proxy(remote):
        return str(remote)
    forwarded = meta.get("HTTP_X_FORWARDED_FOR", "")
    if not isinstance(forwarded, str) or not forwarded or len(forwarded) > 2048:
        raise InvalidIngress("Missing or invalid trusted ingress chain.")
    hops = forwarded.split(",")
    if len(hops) > 16:
        raise InvalidIngress("Invalid trusted ingress chain.")
    addresses = [_address(hop) for hop in hops]
    for address in reversed(addresses):
        if not is_proxy(address):
            return str(address)
    raise InvalidIngress("No client address outside trusted proxies.")


def redis_connection_policy(url, *, debug):
    """Return URL without query overrides and explicit bounded/TLS options.

    Never include a credential or original URL in exception messages.
    """
    try:
        if not isinstance(url, str) or not url or any(c.isspace() for c in url):
            raise ValueError
        parsed = urlsplit(url)
        if parsed.scheme not in {"redis", "rediss"} or not parsed.hostname or parsed.fragment:
            raise ValueError
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            raise ValueError
        if parsed.path and parsed.path != "/" and not (
            parsed.path.startswith("/") and parsed.path[1:].isascii()
            and parsed.path[1:].isdigit()
        ):
            raise ValueError
        pairs = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True)
        options = dict(pairs)
        if len(pairs) != len(options):
            raise ValueError
        if parsed.scheme == "redis":
            if not debug or parsed.hostname not in {"127.0.0.1", "::1", "localhost"} or options:
                raise ValueError
            tls = {}
        else:
            if set(options) - {"ssl_cert_reqs", "ssl_ca_certs", "ssl_check_hostname"}:
                raise ValueError
            if options.get("ssl_cert_reqs") != "required" or not options.get("ssl_ca_certs"):
                raise ValueError
            if options.get("ssl_check_hostname", "true").lower() not in {"true", "1"}:
                raise ValueError
            tls = {
                "ssl_cert_reqs": "required",
                "ssl_ca_certs": options["ssl_ca_certs"],
                "ssl_check_hostname": True,
            }
        return urlunsplit(parsed._replace(query="")), tls
    except (ValueError, TypeError, UnicodeError):
        raise RuntimeError(
            "AUTH_LOGIN_THROTTLE_REDIS_URL requires a dedicated Redis URL; "
            "use verified rediss TLS and CA, or loopback redis in development only."
        ) from None

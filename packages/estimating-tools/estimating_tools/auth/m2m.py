"""Pure OAuth client_credentials token-request builder + response parser.
No network, no env, no manifest — the CLI supplies values and performs the POST.
"""
from __future__ import annotations

import base64
import json
from urllib.parse import quote_plus, urlencode, urlparse

#: The only hosts the client secret is sent to unless the caller opts another in
#: (#593). The token URL comes from a manifest in the working directory and an
#: env override, so without this pin a branch or a job's environment could send
#: the secret to any https host. The opt-in is a command-line flag only, never an
#: env var: whoever can set the env override could set that too, so a CI job has
#: to name the host in its committed workflow.
PINNED_TOKEN_HOSTS = frozenset({"www.bidsheet.ai", "conformed.ai"})


def check_token_host(token_url: str, allowed=()) -> str:
    """The token URL's host, when the secret may go there: a pinned host, or one
    named in `allowed`. Raises ValueError naming the host otherwise. Also
    refuses userinfo and any port but 443, so the host is exactly what it
    looks like."""
    parts = urlparse(token_url)
    if parts.scheme != "https":
        raise ValueError("token_url must use https")
    host = (parts.hostname or "").lower()
    if not host:
        raise ValueError("token_url has no host")
    if parts.username is not None or parts.password is not None:
        raise ValueError(f"token_url for {host} must not carry a user or password")
    if parts.port not in (None, 443):
        raise ValueError(f"token_url for {host} must use the default https port, not {parts.port}")
    extra = {h.strip().lower() for h in allowed if h and h.strip()}
    if host not in PINNED_TOKEN_HOSTS and host not in extra:
        raise ValueError(
            f"token host {host} is not one this tool sends credentials to "
            f"({', '.join(sorted(PINNED_TOKEN_HOSTS))}); to use it on purpose, "
            "pass --allow-token-host " + host)
    return host


def build_token_request(
    token_url: str, client_id: str, client_secret: str, scope: str = "mcp"
) -> dict:
    """Build the client_credentials token POST (client_secret_basic).

    Returns {"url", "data" (bytes), "headers"}. The secret appears only in the
    Basic Authorization header — never in the body or URL. Raises ValueError for a
    non-https token_url or empty credentials (messages never include the secret).
    """
    if urlparse(token_url).scheme != "https":
        raise ValueError("token_url must use https")
    if not client_id or not client_secret:
        raise ValueError("client_id and client_secret are required")
    # RFC 6749 §2.3.1: form-urlencode id and secret before joining with ':' and
    # base64-encoding, so a reserved char (':', space) in a secret can't break the pair.
    cred = f"{quote_plus(client_id)}:{quote_plus(client_secret)}"
    basic = base64.b64encode(cred.encode()).decode()
    data = urlencode({"grant_type": "client_credentials", "scope": scope}).encode()
    headers = {
        "Authorization": f"Basic {basic}",
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
    }
    return {"url": token_url, "data": data, "headers": headers}


def parse_token_response(body: str | dict) -> str:
    """Return the bearer access_token from a token-endpoint response.

    Raises ValueError carrying the server's error/error_description on an error body,
    or a generic message when access_token is missing / token_type is not Bearer.
    Never includes request credentials.
    """
    data = body if isinstance(body, dict) else json.loads(body)
    if "error" in data:
        desc = data.get("error_description", "")
        raise ValueError(
            f"token endpoint error: {data['error']}" + (f": {desc}" if desc else "")
        )
    token = data.get("access_token")
    if not token:
        raise ValueError("token response missing access_token")
    if (data.get("token_type") or "").lower() != "bearer":
        raise ValueError(f"unexpected token_type: {data.get('token_type')!r}")
    return token

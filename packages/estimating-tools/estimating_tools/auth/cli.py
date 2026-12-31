"""m2m-token: mint a short-lived OAuth client_credentials bearer token for a manifest
MCP server. Credentials come from the environment only (never CLI args); nothing is
written to disk. Usage: TOKEN=$(m2m-token --server bidmanager)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

from estimating_tools.auth.m2m import build_token_request, check_token_host, parse_token_response

DEFAULT_MANIFEST = "manifest/servers.manifest.yaml"


def _load_server(manifest_path: str, server_id: str) -> dict:
    data = yaml.safe_load(Path(manifest_path).read_text())
    if not isinstance(data, dict) or not isinstance(data.get("servers"), list):
        raise ValueError("manifest has no 'servers' list")
    servers = data["servers"]
    for s in servers:
        if s["id"] == server_id:
            return s
    raise KeyError(server_id)


class RedirectRefused(ValueError):
    """The token endpoint answered with a redirect. It is never followed (#593)."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect. urllib's default handler follows 301/302/303 and
    copies the `Authorization: Basic` header (the client secret) to the new
    URL, which may be another host or plain http. A token request is never
    legitimately redirected, so nothing is sent on."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        host = urllib.parse.urlparse(newurl).hostname or "an unknown host"
        raise RedirectRefused(
            f"token endpoint answered HTTP {code}, a redirect to {host}; it is not "
            "followed and the credentials were not sent there")


def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_NoRedirect)


def _fetch_token(req: dict) -> str:
    """POST the token request. The only network touch; default TLS verification
    (do NOT pass an unverified SSL context), and no redirect is followed.
    Returns the raw response body."""
    request = urllib.request.Request(
        req["url"], data=req["data"], headers=req["headers"], method="POST"
    )
    with _opener().open(request, timeout=30) as resp:  # noqa: S310 (host pinned upstream)
        return resp.read().decode()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="m2m-token",
        description="Mint an OAuth client_credentials bearer token for a manifest MCP server.",
    )
    ap.add_argument("--server", required=True, help="server id from the manifest")
    ap.add_argument("--manifest", default=DEFAULT_MANIFEST, help="path to servers.manifest.yaml")
    ap.add_argument("--allow-token-host", action="append", default=[], metavar="HOST",
                    help="also send credentials to this token host (e.g. staging); "
                         "repeat for more. Deliberately a flag only, not an env var")
    ap.add_argument("--header", action="store_true",
                    help="emit the full 'Authorization: Bearer <token>' line")
    args = ap.parse_args(argv)

    try:
        server = _load_server(args.manifest, args.server)
    except FileNotFoundError:
        print(f"m2m-token: manifest not found: {args.manifest}", file=sys.stderr); return 1
    except yaml.YAMLError:
        print(f"m2m-token: invalid manifest YAML: {args.manifest}", file=sys.stderr); return 1
    except ValueError as e:
        print(f"m2m-token: {e}", file=sys.stderr); return 1
    except KeyError:
        print(f"m2m-token: unknown server: {args.server}", file=sys.stderr); return 1

    m2m = server.get("auth", {}).get("m2m")
    if not m2m:
        print(f"m2m-token: server {args.server!r} has no m2m config", file=sys.stderr)
        return 1

    client_id = os.environ.get(m2m["client_id_env"], "")
    client_secret = os.environ.get(m2m["client_secret_env"], "")
    if not client_id or not client_secret:
        print(
            f"m2m-token: set {m2m['client_id_env']} and {m2m['client_secret_env']} "
            "in the environment (secret store)",
            file=sys.stderr,
        )
        return 1

    # token_url_env repoints the OAuth token endpoint without editing the manifest
    # (mirrors the credential env reads above and generate.py's url_env). Falls back
    # to the committed default when unset.
    token_url = os.environ.get(m2m.get("token_url_env", ""), m2m["token_url"])
    allowed = list(args.allow_token_host)
    try:
        check_token_host(token_url, allowed)
    except ValueError as e:
        print(f"m2m-token: {e}", file=sys.stderr)
        return 1
    try:
        req = build_token_request(
            token_url, client_id, client_secret, m2m.get("scope", "mcp")
        )
        token = parse_token_response(_fetch_token(req))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            body = json.loads(e.read().decode(errors="replace"))
            code = body.get("error", "")
            desc = body.get("error_description", "")
            detail = ": ".join(filter(None, [code, desc]))
        except Exception:
            detail = ""
        print(
            f"m2m-token: token request failed (HTTP {e.code})"
            + (f": {detail}" if detail else ""),
            file=sys.stderr,
        )
        return 1
    except (ValueError, urllib.error.URLError) as e:
        print(f"m2m-token: {e}", file=sys.stderr)
        return 1

    print(f"Authorization: Bearer {token}" if args.header else token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

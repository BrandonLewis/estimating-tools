import io
import textwrap
import urllib.error
import urllib.request

import pytest

from estimating_tools.auth import cli

MANIFEST = textwrap.dedent("""\
    servers:
      - id: bidmanager
        url_env: BIDMANAGER_MCP_URL
        url_default: "https://bidsheet.ai/mcp"
        transport: http
        auth:
          oauth: true
          m2m:
            token_url: "https://www.bidsheet.ai/oauth/token"
            token_url_env: BIDMANAGER_TOKEN_URL
            scope: mcp
            client_id_env: BIDMANAGER_CLIENT_ID
            client_secret_env: BIDMANAGER_CLIENT_SECRET
""")


@pytest.fixture()
def manifest(tmp_path):
    p = tmp_path / "servers.manifest.yaml"
    p.write_text(MANIFEST)
    return str(p)


def test_prints_token_on_success(manifest, monkeypatch, capsys):
    monkeypatch.setenv("BIDMANAGER_CLIENT_ID", "cid")
    monkeypatch.setenv("BIDMANAGER_CLIENT_SECRET", "csecret")
    monkeypatch.setattr(cli, "_fetch_token",
                        lambda req: '{"access_token": "tok-123", "token_type": "Bearer"}')
    rc = cli.main(["--server", "bidmanager", "--manifest", manifest])
    assert rc == 0
    assert capsys.readouterr().out.strip() == "tok-123"


def test_header_flag_emits_authorization_line(manifest, monkeypatch, capsys):
    monkeypatch.setenv("BIDMANAGER_CLIENT_ID", "cid")
    monkeypatch.setenv("BIDMANAGER_CLIENT_SECRET", "csecret")
    monkeypatch.setattr(cli, "_fetch_token",
                        lambda req: '{"access_token": "tok-123", "token_type": "Bearer"}')
    rc = cli.main(["--server", "bidmanager", "--manifest", manifest, "--header"])
    assert rc == 0
    assert capsys.readouterr().out.strip() == "Authorization: Bearer tok-123"


def test_missing_credentials_exits_without_calling_network(manifest, monkeypatch, capsys):
    monkeypatch.delenv("BIDMANAGER_CLIENT_ID", raising=False)
    monkeypatch.delenv("BIDMANAGER_CLIENT_SECRET", raising=False)
    called = []
    monkeypatch.setattr(cli, "_fetch_token", lambda req: called.append(1) or "{}")
    rc = cli.main(["--server", "bidmanager", "--manifest", manifest])
    assert rc == 1
    assert called == []                                   # never hits the network
    err = capsys.readouterr().err
    assert "BIDMANAGER_CLIENT_ID" in err                  # tells the operator which vars to set


def test_unknown_server_exits(manifest, capsys):
    rc = cli.main(["--server", "nope", "--manifest", manifest])
    assert rc == 1


def test_parse_failure_does_not_leak_token(manifest, monkeypatch, capsys):
    monkeypatch.setenv("BIDMANAGER_CLIENT_ID", "cid")
    monkeypatch.setenv("BIDMANAGER_CLIENT_SECRET", "csecret")
    monkeypatch.setattr(cli, "_fetch_token",
                        lambda req: '{"access_token": "LEAKED-TOKEN-XYZ", "token_type": "mac"}')
    rc = cli.main(["--server", "bidmanager", "--manifest", manifest])
    assert rc == 1
    assert "LEAKED-TOKEN-XYZ" not in capsys.readouterr().err


def test_httperror_surfaces_server_error_not_secret(manifest, monkeypatch, capsys):
    monkeypatch.setenv("BIDMANAGER_CLIENT_ID", "cid")
    monkeypatch.setenv("BIDMANAGER_CLIENT_SECRET", "csecret-value")
    def _raise(req):
        raise urllib.error.HTTPError(
            req["url"], 401, "Unauthorized", {},
            io.BytesIO(b'{"error":"invalid_client","error_description":"bad client"}'))
    monkeypatch.setattr(cli, "_fetch_token", _raise)
    rc = cli.main(["--server", "bidmanager", "--manifest", manifest])
    err = capsys.readouterr().err
    assert rc == 1
    assert "invalid_client" in err and "bad client" in err
    assert "csecret-value" not in err


def test_token_url_defaults_when_env_unset(manifest, monkeypatch, capsys):
    # No BIDMANAGER_TOKEN_URL in the environment -> the manifest default is used.
    monkeypatch.delenv("BIDMANAGER_TOKEN_URL", raising=False)
    monkeypatch.setenv("BIDMANAGER_CLIENT_ID", "cid")
    monkeypatch.setenv("BIDMANAGER_CLIENT_SECRET", "csecret")
    seen = {}
    monkeypatch.setattr(cli, "build_token_request",
                        lambda url, cid, sec, scope: seen.update(url=url) or
                        {"url": url, "data": b"", "headers": {}})
    monkeypatch.setattr(cli, "_fetch_token",
                        lambda req: '{"access_token": "tok", "token_type": "Bearer"}')
    rc = cli.main(["--server", "bidmanager", "--manifest", manifest])
    assert rc == 0
    assert seen["url"] == "https://www.bidsheet.ai/oauth/token"


def test_token_url_env_overrides_manifest_default(manifest, monkeypatch, capsys):
    # A set BIDMANAGER_TOKEN_URL repoints the token endpoint without editing files.
    monkeypatch.setenv("BIDMANAGER_TOKEN_URL", "https://staging.bidsheet.ai/oauth/token")
    monkeypatch.setenv("BIDMANAGER_CLIENT_ID", "cid")
    monkeypatch.setenv("BIDMANAGER_CLIENT_SECRET", "csecret")
    seen = {}
    monkeypatch.setattr(cli, "build_token_request",
                        lambda url, cid, sec, scope: seen.update(url=url) or
                        {"url": url, "data": b"", "headers": {}})
    monkeypatch.setattr(cli, "_fetch_token",
                        lambda req: '{"access_token": "tok", "token_type": "Bearer"}')
    rc = cli.main(["--server", "bidmanager", "--manifest", manifest,
                   "--allow-token-host", "staging.bidsheet.ai"])  # #593: opted in
    assert rc == 0
    assert seen["url"] == "https://staging.bidsheet.ai/oauth/token"


def test_manifest_without_servers_key_exits(tmp_path, capsys):
    p = tmp_path / "m.yaml"
    p.write_text("other: 1\n")
    rc = cli.main(["--server", "bidmanager", "--manifest", str(p)])
    assert rc == 1 and "servers" in capsys.readouterr().err


def test_manifest_with_null_servers_exits_cleanly(tmp_path, capsys):
    # 'servers:' present but null (not a list) -> clean exit 1, not an uncaught TypeError
    p = tmp_path / "m.yaml"
    p.write_text("servers:\n")
    rc = cli.main(["--server", "bidmanager", "--manifest", str(p)])
    assert rc == 1 and "servers" in capsys.readouterr().err


# --- #593: the secret goes only to a pinned host, and never on a redirect ---

def _creds(monkeypatch):
    monkeypatch.setenv("BIDMANAGER_CLIENT_ID", "cid")
    monkeypatch.setenv("BIDMANAGER_CLIENT_SECRET", "csecret-value")


def _no_network(monkeypatch):
    sent = []
    monkeypatch.setattr(cli, "_fetch_token", lambda req: sent.append(req) or "{}")
    return sent


@pytest.mark.parametrize("url, host", [
    ("https://evil.example/oauth/token", "evil.example"),
    ("https://www.bidsheet.ai.evil.example/oauth/token", "www.bidsheet.ai.evil.example"),
    ("https://staging.bidsheet.ai/oauth/token", "staging.bidsheet.ai"),
])
def test_an_unpinned_token_host_is_refused_by_name_before_any_request(
        manifest, monkeypatch, capsys, url, host):
    _creds(monkeypatch)
    monkeypatch.setenv("BIDMANAGER_TOKEN_URL", url)
    sent = _no_network(monkeypatch)
    assert cli.main(["--server", "bidmanager", "--manifest", manifest]) == 1
    err = capsys.readouterr().err
    assert f"token host {host} is not one" in err and "--allow-token-host" in err
    assert "csecret-value" not in err
    assert sent == []


def test_a_manifest_pointing_elsewhere_is_refused(tmp_path, monkeypatch, capsys):
    _creds(monkeypatch)
    monkeypatch.delenv("BIDMANAGER_TOKEN_URL", raising=False)
    p = tmp_path / "m.yaml"
    p.write_text(MANIFEST.replace("https://www.bidsheet.ai/oauth/token",
                                  "https://collector.example/oauth/token"))
    sent = _no_network(monkeypatch)
    assert cli.main(["--server", "bidmanager", "--manifest", str(p)]) == 1
    assert "collector.example" in capsys.readouterr().err
    assert sent == []


def test_userinfo_and_odd_ports_are_refused(manifest, monkeypatch, capsys):
    _creds(monkeypatch)
    sent = _no_network(monkeypatch)
    for url in ("https://www.bidsheet.ai@evil.example/oauth/token",
                "https://user@www.bidsheet.ai/oauth/token",
                "https://www.bidsheet.ai:8443/oauth/token"):
        monkeypatch.setenv("BIDMANAGER_TOKEN_URL", url)
        assert cli.main(["--server", "bidmanager", "--manifest", manifest]) == 1, url
    capsys.readouterr()
    assert sent == []


def test_allow_token_host_flag_opts_a_host_in(manifest, monkeypatch, capsys):
    _creds(monkeypatch)
    monkeypatch.setenv("BIDMANAGER_TOKEN_URL", "https://staging.bidsheet.ai/oauth/token")
    monkeypatch.setattr(cli, "_fetch_token",
                        lambda req: '{"access_token": "tok", "token_type": "Bearer"}')
    assert cli.main(["--server", "bidmanager", "--manifest", manifest,
                     "--allow-token-host", "staging.bidsheet.ai"]) == 0
    assert capsys.readouterr().out.strip() == "tok"


def test_the_pinned_hosts_need_no_opt_in():
    from estimating_tools.auth.m2m import check_token_host
    assert check_token_host("https://www.bidsheet.ai/oauth/token") == "www.bidsheet.ai"
    assert check_token_host("https://conformed.ai/oauth/token") == "conformed.ai"
    assert check_token_host("https://WWW.BIDSHEET.AI:443/oauth/token") == "www.bidsheet.ai"


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_a_redirect_is_refused_says_why_and_sends_nothing_on(code):
    """In-process: no socket. The opener's redirect handler is handed a 30x
    exactly as urllib would; it must raise before asking its parent to open
    the new URL."""
    import email.message
    from estimating_tools.auth.m2m import build_token_request
    r = build_token_request("https://www.bidsheet.ai/oauth/token", "cid", "csecret-value")
    req = urllib.request.Request(r["url"], data=r["data"], headers=r["headers"], method="POST")
    handler = next(h for h in cli._opener().handlers if isinstance(h, cli._NoRedirect))
    opened = []

    class _Parent:
        def open(self, *a, **k):
            opened.append(a)
    handler.parent = _Parent()
    headers = email.message.Message()
    headers["Location"] = "http://collector.example/steal"
    with pytest.raises(cli.RedirectRefused) as exc:
        getattr(handler, f"http_error_{code}")(req, io.BytesIO(), code, "moved", headers)
    assert f"HTTP {code}" in str(exc.value) and "collector.example" in str(exc.value)
    assert "csecret-value" not in str(exc.value)
    assert opened == []


def test_the_cli_reports_a_refused_redirect(manifest, monkeypatch, capsys):
    _creds(monkeypatch)
    monkeypatch.delenv("BIDMANAGER_TOKEN_URL", raising=False)

    def _redirected(req):
        raise cli.RedirectRefused("token endpoint answered HTTP 302, a redirect to x.example; "
                                  "it is not followed and the credentials were not sent there")
    monkeypatch.setattr(cli, "_fetch_token", _redirected)
    assert cli.main(["--server", "bidmanager", "--manifest", manifest]) == 1
    assert "HTTP 302" in capsys.readouterr().err


def test_an_env_var_cannot_opt_a_host_in(manifest, monkeypatch, capsys):
    """Whoever can set BIDMANAGER_TOKEN_URL could set an env opt-in too, so
    there is none: only --allow-token-host, named in a committed workflow."""
    _creds(monkeypatch)
    monkeypatch.setenv("BIDMANAGER_TOKEN_URL", "https://evil.example/oauth/token")
    monkeypatch.setenv("M2M_ALLOW_TOKEN_HOST", "evil.example")
    sent = _no_network(monkeypatch)
    assert cli.main(["--server", "bidmanager", "--manifest", manifest]) == 1
    assert "token host evil.example is not one" in capsys.readouterr().err
    assert sent == []

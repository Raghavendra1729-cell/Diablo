"""Usage: python scripts/register_webhooks.py [--check]"""

import argparse
import os
import sys
from pathlib import Path

import httpx
import yaml

API = "https://api.github.com"
REPOS_YAML = Path(__file__).resolve().parent.parent / "repos.yaml"
REQUIRED_ENV = ("GITHUB_TOKEN", "GITHUB_WEBHOOK_SECRET", "PUBLIC_URL")


def load_repos(path: Path | str) -> list[str]:
    data = yaml.safe_load(Path(path).read_text()) or {}
    return [entry["repo"] for entry in data.get("repos") or [] if entry.get("enabled", True)]


def _error_reason(exc: httpx.HTTPError) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        try:
            body = exc.response.json()
            msg = body.get("message") if isinstance(body, dict) else None
        except ValueError:
            msg = None
        return f"HTTP {code}: {msg}" if msg else f"HTTP {code}"
    return str(exc) or type(exc).__name__


def ensure_hook(client: httpx.Client, repo: str, url: str, secret: str, check_only: bool = False) -> str:
    hooks_url = f"{API}/repos/{repo}/hooks"
    hook_config = {"url": url, "content_type": "json", "secret": secret, "insecure_ssl": "0"}
    try:
        resp = client.get(hooks_url)
        resp.raise_for_status()
        hooks = resp.json()
        hook = next((h for h in hooks if (h.get("config") or {}).get("url") == url), None)

        if hook is None:
            if check_only:
                return "failed: no webhook"
            created = client.post(
                hooks_url,
                json={"name": "web", "active": True, "events": ["push"], "config": hook_config},
            )
            created.raise_for_status()
            hook_id = created.json()["id"]
            status = "created"
        else:
            hook_id = hook["id"]
            config = hook.get("config") or {}
            events = list(hook.get("events") or [])
            problems: list[str] = []
            if not hook.get("active"):
                problems.append("inactive")
            if config.get("content_type") != "json":
                problems.append("content_type is not json")
            if "push" not in events:
                problems.append("missing push event")

            if check_only and problems:
                return f"failed: {', '.join(problems)}"
            if not check_only:
                patch_events = events if "push" in events else [*events, "push"]
                patched = client.patch(
                    f"{hooks_url}/{hook_id}",
                    json={"active": True, "events": patch_events, "config": hook_config},
                )
                patched.raise_for_status()
            status = "fixed" if problems else "ok"

        ping = client.post(f"{hooks_url}/{hook_id}/pings")
        ping.raise_for_status()
        fetched = client.get(f"{hooks_url}/{hook_id}")
        fetched.raise_for_status()
        code = (fetched.json().get("last_response") or {}).get("code")
        if code is not None and not 200 <= code < 300:
            return f"failed: last_response {code}"
        return f"{status} (last_response {code})" if code is not None else status
    except httpx.HTTPError as exc:
        return f"failed: {_error_reason(exc)}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python scripts/register_webhooks.py")
    parser.add_argument("--check", action="store_true", help="verify hooks without creating or updating them")
    args = parser.parse_args(argv)

    missing = [name for name in REQUIRED_ENV if not os.environ.get(name, "").strip()]
    if missing:
        print(f"missing required environment variables: {', '.join(missing)}", file=sys.stderr)
        return 2

    token = os.environ["GITHUB_TOKEN"].strip()
    secret = os.environ["GITHUB_WEBHOOK_SECRET"]
    webhook_url = f"{os.environ['PUBLIC_URL'].strip().rstrip('/')}/webhooks/github"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "diablo-webhooks",
    }

    repos = load_repos(REPOS_YAML)
    counts = {"created": 0, "fixed": 0, "ok": 0, "failed": 0}
    with httpx.Client(headers=headers, timeout=15.0) as client:
        for repo in repos:
            result = ensure_hook(client, repo, webhook_url, secret, args.check)
            print(f"{repo}: {result}")
            key = "failed" if result.startswith("failed:") else result.split()[0]
            counts[key] += 1

    print(f"done: {counts['created']} created, {counts['fixed']} fixed, {counts['ok']} ok, {counts['failed']} failed")
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())

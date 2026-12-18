#!/usr/bin/env python3
"""Read the Codex CLI model catalog through the app-server protocol."""

import json
import os
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile
from threading import Timer


def request(process, request_id, method, params):
    message = {"id": request_id, "method": method, "params": params}
    process.stdin.write(json.dumps(message) + "\n")
    process.stdin.flush()
    for line in process.stdout:
        response = json.loads(line)
        if response.get("id") == request_id:
            if "error" in response:
                raise ValueError(response["error"].get("message", method))
            return response["result"]
    raise ValueError("Codex app-server closed before answering " + method)


def model_catalog(env, stderr):
    with subprocess.Popen(
        ["codex", "app-server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=stderr,
        env=env,
        text=True,
    ) as process:
        timeout = Timer(15, process.kill)
        timeout.start()
        try:
            request(process, 1, "initialize", {
                "clientInfo": {"name": "aimi-engineering", "version": "1"},
            })
            process.stdin.write('{"method":"initialized"}\n')
            request_id = 2
            params = {"includeHidden": False}
            while True:
                page = request(process, request_id, "model/list", params)
                for entry in page["data"]:
                    model = entry["model"]
                    levels = [
                        option["reasoningEffort"]
                        for option in entry["supportedReasoningEfforts"]
                    ]
                    yield model, levels
                cursor = page.get("nextCursor")
                if not cursor:
                    break
                params["cursor"] = cursor
                request_id += 1
        finally:
            timeout.cancel()
            process.kill()


def load_catalog(env=None):
    with TemporaryFile(mode="w+t") as diagnostics:
        try:
            return dict(model_catalog(env, diagnostics))
        except (OSError, ValueError, KeyError, TypeError) as error:
            diagnostics.seek(0)
            detail = diagnostics.read().strip()
            raise ValueError(detail or str(error)) from error


def picker_catalog(*, ids_only):
    try:
        return load_catalog()
    except ValueError as error:
        sandbox_error = any(reason in str(error).lower() for reason in (
            "read-only file system", "permission denied",
        ))
        if not sandbox_error:
            raise
        if os.environ.get("AIMI_CODEX_CATALOG_FALLBACK") != "1":
            if ids_only:
                return {}
            raise

    with TemporaryDirectory(prefix="aimi-codex-catalog-") as runtime_home:
        catalog = load_catalog(dict(os.environ, CODEX_HOME=runtime_home))
    print("Using the bundled Codex model catalog. Custom models may be entered by ID.",
          file=sys.stderr)
    return catalog


def main():
    try:
        ids_only = sys.argv[1:] == ["ids"]
        catalog = picker_catalog(ids_only=ids_only)
        if ids_only:
            print("\n".join(catalog))
        else:
            for model, levels in catalog.items():
                print(model)
                print(json.dumps({"variants": dict.fromkeys(levels)}))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Codex model catalog unavailable: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

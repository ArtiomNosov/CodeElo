import os
import sys
import json
import argparse
from pathlib import Path


def load_giga_client():
    """Import GigaChat from installed package or local vendored copy."""
    try:
        from giga import GigaChat  # type: ignore
        return GigaChat
    except Exception:
        repo_root = Path(__file__).parent
        local_giga_dir = repo_root / "new" / "lightweight-gigachat"
        if local_giga_dir.exists():
            sys.path.insert(0, str(local_giga_dir))
        from giga import GigaChat  # type: ignore
        return GigaChat


def print_env_diagnostics():
    keys = [
        "GIGA_BASE_URL",
        "GIGA_AUTH_URL",
        "GIGA_ROUTE_MODELS",
        "GIGA_ROUTE_CHAT",
        "GIGA_CREDENTIALS",
        "GIGA_SCOPE",
        "GIGA_PROFANITY_CHECK",
    ]
    diag = {k: os.getenv(k, "") for k in keys}
    # Do not print credentials value directly for safety
    if diag.get("GIGA_CREDENTIALS"):
        diag["GIGA_CREDENTIALS"] = "<set>"
    print("[check_giga] Environment:")
    print(json.dumps(diag, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description="Check connectivity to GigaChat endpoint")
    parser.add_argument("--model", type=str, default="GigaChat")
    parser.add_argument("--prompt", type=str, default="Ping. Reply with: pong")
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--top_p", type=float, default=0.8)
    parser.add_argument("--max_tokens", type=int, default=64)
    parser.add_argument("--repetition_penalty", type=float, default=1.1)
    args = parser.parse_args()

    print_env_diagnostics()

    GigaChat = load_giga_client()
    client = GigaChat()

    messages = [{"role": "user", "content": args.prompt}]

    # Prefer create_chat_completion if present (as in the local wrapper)
    try:
        if hasattr(client, "create_chat_completion"):
            res = client.create_chat_completion(
                prompt=messages,
                model=args.model,
                temperature=args.temperature,
                top_p=args.top_p,
                max_tokens=args.max_tokens,
                repetition_penalty=args.repetition_penalty,
            )
        elif hasattr(client, "chat"):
            res = client.chat(
                messages=messages,
                model=args.model,
                temperature=args.temperature,
                top_p=args.top_p,
                max_tokens=args.max_tokens,
                repetition_penalty=args.repetition_penalty,
            )
        else:
            print("[check_giga] Error: GigaChat client has neither create_chat_completion nor chat")
            sys.exit(2)
    except Exception as e:
        print(f"[check_giga] Request failed: {e}")
        sys.exit(1)

    # Normalize and print first response
    text = None
    if isinstance(res, list) and res:
        first = res[0]
        if isinstance(first, str):
            text = first
        elif isinstance(first, dict):
            try:
                text = first["message"]["content"]
            except Exception:
                text = json.dumps(first)
    elif isinstance(res, dict):
        try:
            choices = res.get("choices") or []
            if choices:
                text = choices[0].get("message", {}).get("content")
        except Exception:
            pass
    elif isinstance(res, str):
        text = res

    print("[check_giga] Raw result type:", type(res).__name__)
    try:
        print("[check_giga] Raw result preview:", json.dumps(res)[:400])
    except Exception:
        print("[check_giga] Raw result preview:", str(res)[:400])

    if text is None:
        print("[check_giga] No text extracted from response")
        sys.exit(3)

    print("[check_giga] OK. Text response:")
    print(text)


if __name__ == "__main__":
    main()



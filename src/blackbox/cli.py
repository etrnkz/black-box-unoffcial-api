import argparse
import getpass
import re
import sys

from .login import LoginError, login
from .webchat import WebChat

_ANSI_RE = re.compile(
    r"(?:\x1b\][^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c|$)"
    r"|\x1b[PX^_][^\x1b\x9c]*(?:\x1b\\|\x9c|$)"
    r"|\x9d[^\x07\x9c\x1b]*(?:\x07|\x9c|\x1b\\|$)"
    r"|[\x90\x98\x9e\x9f][^\x9c\x1b]*(?:\x9c|\x1b\\|$)"
    r"|(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]"
    r"|\x1b[ -/]+[0-~]"
    r"|\x1b[@-Z\\-_0-9=~><])"
)


_BAD_C0_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0d\x0e-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def _clean(value: object) -> str:
    text = value if isinstance(value, str) else str(value if value is not None else "")
    return _BAD_C0_RE.sub("", _ANSI_RE.sub("", text))


def _check_max_tokens(value: int | None) -> int:
    if value is None:
        return 1024
    if value < 1:
        raise ValueError("--max-tokens must be a positive integer")
    return value


def cmd_login(args):
    try:
        password = args.password if args.password is not None else getpass.getpass("Password: ")
        result = login(email=args.email, password=password)
        try:
            print("Login successful!")
            print(f"User email: {_clean(result.get('user_email') or 'N/A')}")
            print(f"User ID: {_clean(result.get('user_id') or 'N/A')}")
            print(f"Cookies captured: {len(result.get('cookies') or {})}")
            if getattr(args, "show_cookies", False):
                print(_clean(result.get("cookie_header", "")))
            else:
                print("Pass --show-cookies with 'login' to print the raw Cookie header.")
        finally:
            result["session"].close()
    except LoginError as e:
        print(f"Login failed: {_clean(e)}", file=sys.stderr)
        sys.exit(1)


def _web(args):
    kwargs = {}
    if getattr(args, "cookie", None):
        kwargs["cookie_header"] = args.cookie
    if getattr(args, "validated", None):
        kwargs["validated"] = args.validated
    return WebChat(**kwargs)


def cmd_chat(args):
    max_tokens = _check_max_tokens(args.max_tokens)
    with _web(args) as wc:
        result = wc.chat(
            args.message,
            model=getattr(args, "model", None),
            max_tokens=max_tokens,
        )
        print(_clean(result.content))
        if result.sources:
            print("\n--- Sources ---")
            for s in result.sources:
                print(f"  {_clean(s.get('title', 'Untitled'))}: {_clean(s.get('url', ''))}")


def cmd_search(args):
    with _web(args) as wc:
        model = getattr(args, "model", None)
        if model:
            result = wc.chat(args.query, search=not args.deep, deep_search=args.deep, model=model)
        else:
            result = wc.search(args.query, deep=args.deep)
        print(_clean(result.content))
        if result.sources:
            print("\n--- Sources ---")
            for s in result.sources:
                print(f"  {_clean(s.get('title', 'Untitled'))}: {_clean(s.get('url', ''))}")


def cmd_code(args):
    with _web(args) as wc:
        model = getattr(args, "model", None)
        if model:
            msg = f"Write {args.language} code: {args.prompt}" if getattr(args, "language", None) else args.prompt
            result = wc.chat(msg, code=True, agent="CodeGenAgent", model=model, max_tokens=2048)
        else:
            result = wc.generate_code(args.prompt, language=getattr(args, "language", None))
        print(_clean(result.content))


def cmd_image(args):
    with _web(args) as wc:
        result = wc.generate_image(args.prompt, model=getattr(args, "model", None))
        print(_clean(result.content))


def cmd_video(args):
    with _web(args) as wc:
        result = wc.generate_video(args.prompt, model=getattr(args, "model", None))
        print(_clean(result.content))


def cmd_filechat(args):
    with _web(args) as wc:
        result = wc.chat_with_file(args.file, args.prompt, model=getattr(args, "model", None))
        print(_clean(result.content))


def cmd_reason(args):
    max_tokens = _check_max_tokens(args.max_tokens)
    with _web(args) as wc:
        result = wc.chat(
            args.question,
            reasoning=True,
            model=getattr(args, "model", None),
            max_tokens=max_tokens,
        )
        print(_clean(result.content))


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(
        prog="blackbox",
        description="Blackbox.ai unofficial client CLI",
    )
    parser.add_argument("--cookie", help="Raw Cookie header from browser DevTools")
    parser.add_argument("--validated", help="Validated UUID (from browser network tab)")
    parser.add_argument("--model", help="Model override")

    sub = parser.add_subparsers(dest="command")

    # --- login ---
    login_p = sub.add_parser("login", help="Login with email/password")
    login_p.add_argument("--email", required=True)
    login_p.add_argument("--password", help="Prompt via getpass if omitted")
    login_p.add_argument("--show-cookies", action="store_true", help="Print raw Cookie header")

    # --- chat ---
    chat_p = sub.add_parser("chat", help="Chat with AI")
    chat_p.add_argument("message")
    chat_p.add_argument("--max-tokens", type=int, default=1024)

    # --- search ---
    search_p = sub.add_parser("search", help="Web search")
    search_p.add_argument("query")
    search_p.add_argument("--deep", action="store_true", help="Deep search")

    # --- code ---
    code_p = sub.add_parser("code", help="Generate code")
    code_p.add_argument("prompt")
    code_p.add_argument("--language")

    # --- image ---
    image_p = sub.add_parser("image", help="Generate image")
    image_p.add_argument("prompt")

    # --- video ---
    video_p = sub.add_parser("video", help="Generate video")
    video_p.add_argument("prompt")

    # --- file ---
    file_p = sub.add_parser("file", help="Chat with a file")
    file_p.add_argument("file")
    file_p.add_argument("prompt")

    # --- reason ---
    reason_p = sub.add_parser("reason", help="Reasoning mode")
    reason_p.add_argument("question")
    reason_p.add_argument("--max-tokens", type=int, default=1024)

    args = parser.parse_args(argv)

    handlers = {
        "login": cmd_login,
        "chat": cmd_chat,
        "search": cmd_search,
        "code": cmd_code,
        "image": cmd_image,
        "video": cmd_video,
        "file": cmd_filechat,
        "reason": cmd_reason,
    }

    fn = handlers.get(args.command)
    if fn:
        try:
            fn(args)
        except SystemExit:
            raise
        except Exception as e:
            print(f"Error: {_clean(e)}", file=sys.stderr)
            sys.exit(1)
        sys.exit(0)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()

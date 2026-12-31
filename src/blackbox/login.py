import uuid
from typing import Optional

from curl_cffi.requests import Session

LOGIN_ACTION_HASH = "d1b45d9d8987f0640a6033e9041366d5ff847db6"


class LoginError(Exception):
    pass


def _escape_form_value(value: str, boundary: str) -> str:
    if not isinstance(value, str):
        raise LoginError("Email and password must be strings")
    if "\r" in value or "\n" in value or "\x00" in value:
        raise LoginError("Email and password must not contain CR/LF/NUL characters")
    if any(0xD800 <= ord(ch) <= 0xDFFF for ch in value):
        raise LoginError("Email and password must not contain lone surrogates")
    if boundary in value:
        raise LoginError("Input conflicts with multipart boundary")
    return value


def login(
    email: str,
    password: str,
    existing_session: Optional[Session] = None,
    timeout: float = 30.0,
    proxy: Optional[str] = None,
) -> dict:
    owns_session = existing_session is None
    if existing_session is not None:
        session = existing_session
    else:
        proxies = {"http": proxy, "https": proxy} if proxy else None
        session = Session(impersonate="chrome142", timeout=timeout, proxies=proxies)

    try:
        resp = session.get(
            "https://app.blackbox.ai/login",
            headers={"accept": "text/html,application/xhtml+xml"},
            timeout=timeout,
        )
        resp.raise_for_status()

        boundary = "----WebKitFormBoundary" + uuid.uuid4().hex
        safe_email = _escape_form_value(email, boundary)
        safe_password = _escape_form_value(password, boundary)
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="1_email"\r\n\r\n'
            f"{safe_email}\r\n"
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="1_password"\r\n\r\n'
            f"{safe_password}\r\n"
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="0"\r\n\r\n'
            f'["$undefined","$K1"]\r\n'
            f"--{boundary}--\r\n"
        ).encode("utf-8")

        login_resp = session.post(
            "https://app.blackbox.ai/login",
            data=body,
            timeout=timeout,
            headers={
                "accept": "text/x-component",
                "content-type": f"multipart/form-data; boundary={boundary}",
                "next-action": LOGIN_ACTION_HASH,
                "next-router-state-tree": (
                    '["",{"children":["login",{"children":["__PAGE__",{}]}]},null,null,true]'
                ),
                "next-url": "/login",
                "origin": "https://app.blackbox.ai",
                "referer": "https://app.blackbox.ai/login",
            },
        )

        if login_resp.status_code != 200:
            raise LoginError(f"Login failed: HTTP {login_resp.status_code}")

        session_cookies = {k: v for k, v in session.cookies.get_dict().items()}
        session_token = (
            session_cookies.get("next-auth.session-token")
            or session_cookies.get("__Secure-next-auth.session-token")
            or session_cookies.get("__Secure-authjs.session-token")
        )
        if not session_token:
            raise LoginError("No session token in response")

        cookie_hdr = "; ".join(f"{k}={v}" for k, v in session_cookies.items())
        user_info = _get_user_info(session, timeout=timeout)

        return {
            "session": session,
            "cookie_header": cookie_hdr,
            "session_token": session_token,
            "cookies": session_cookies,
            "user_email": user_info.get("email"),
            "user_id": user_info.get("id"),
        }
    except Exception:
        if owns_session:
            try:
                session.close()
            except Exception:
                pass
        raise


def _get_user_info(session: Session, timeout: float = 30.0) -> dict:
    resp = session.get(
        "https://app.blackbox.ai/api/auth/session",
        headers={"accept": "application/json"},
        timeout=timeout,
    )
    if resp.status_code == 200:
        try:
            raw = resp.json()
        except Exception:
            return {}
        data = raw if isinstance(raw, dict) else {}
        raw_user = data.get("user")
        user = raw_user if isinstance(raw_user, dict) else {}
        return {"email": user.get("email"), "id": user.get("id")}
    return {}

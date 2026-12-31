import math

import httpx

from .models import CreditInfo


def _num(val: object) -> float | int:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return 0
    if isinstance(val, float) and not math.isfinite(val):
        return 0
    return val


def _parse_credit(raw: object) -> CreditInfo:
    data = raw if isinstance(raw, dict) else {}
    total_num = _num(data.get("total"))
    used_num = _num(data.get("used"))
    raw_rem = data.get("remaining")
    rem_num = _num(raw_rem) if isinstance(raw_rem, (int, float)) and not isinstance(raw_rem, bool) and math.isfinite(raw_rem) else (total_num - used_num)
    return CreditInfo(total=total_num, used=used_num, remaining=rem_num)


class Credits:
    BUILDER_URL = "https://builder.blackbox.ai"

    def __init__(self, client: httpx.Client):
        self._client = client

    def get(self) -> CreditInfo:
        resp = self._client.get(f"{self.BUILDER_URL}/api/credits/get")
        resp.raise_for_status()
        return _parse_credit(resp.json())

    def get_via_api(self, api_key: str) -> CreditInfo:
        resp = self._client.get(
            "https://api.blackbox.ai/v1/credits",
            headers={"authorization": f"Bearer {api_key}"},
        )
        resp.raise_for_status()
        return _parse_credit(resp.json())

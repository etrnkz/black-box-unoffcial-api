import httpx

from .models import CreditInfo


def _parse_credit(raw: object) -> CreditInfo:
    data = raw if isinstance(raw, dict) else {}
    total = data.get("total")
    used = data.get("used")
    total_num = total if isinstance(total, (int, float)) and not isinstance(total, bool) else 0
    used_num = used if isinstance(used, (int, float)) and not isinstance(used, bool) else 0
    rem = data.get("remaining")
    rem_num = rem if isinstance(rem, (int, float)) and not isinstance(rem, bool) else (total_num - used_num)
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

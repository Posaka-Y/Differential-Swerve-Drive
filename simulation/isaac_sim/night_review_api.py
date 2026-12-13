"""Send aggregated night-simulation evidence to the project review API."""

import json
from urllib.request import Request, urlopen


REVIEW_MODEL = "gpt-6.2-sol"
DIAGNOSTIC_MODEL = "gpt-6.3-astra"


class IncompleteReview(ValueError):
    def __init__(self, response):
        self.status = response.get("status")
        self.reason = (response.get("incomplete_details") or {}).get("reason")
        self.usage = response.get("usage")
        super().__init__("incomplete review")


def ask(key, instructions, evidence, schema=None, *, model=REVIEW_MODEL, max_output_tokens=1800, timeout=60):
    payload = {
        "model": model, "store": False, "max_output_tokens": max_output_tokens,
        "instructions": instructions, "input": json.dumps(evidence, ensure_ascii=False),
    }
    if schema:
        payload["text"] = {"format": {"type": "json_schema", "name": "probe",
                                      "strict": True, "schema": schema}}
    request = Request("https://api.openai.com/v1/responses", data=json.dumps(payload).encode(),
                      headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urlopen(request, timeout=timeout) as response:
        result = json.load(response)
    message = "\n".join(part["text"] for item in result.get("output", [])
                        for part in item.get("content", []) if part.get("type") == "output_text")
    if not message or result.get("status") != "completed":
        raise IncompleteReview(result)
    return message

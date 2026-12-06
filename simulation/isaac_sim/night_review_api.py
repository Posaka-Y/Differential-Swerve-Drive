"""Send aggregated night-simulation evidence to the project review API."""

import json
from urllib.request import Request, urlopen


def ask(key, instructions, evidence, schema=None, *, model="gpt-6.2-sol"):
    payload = {
        "model": model, "store": False, "max_output_tokens": 1800,
        "instructions": instructions, "input": json.dumps(evidence, ensure_ascii=False),
    }
    if schema:
        payload["text"] = {"format": {"type": "json_schema", "name": "probe",
                                      "strict": True, "schema": schema}}
    request = Request("https://api.openai.com/v1/responses", data=json.dumps(payload).encode(),
                      headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urlopen(request, timeout=60) as response:
        result = json.load(response)
    message = "\n".join(part["text"] for item in result.get("output", [])
                        for part in item.get("content", []) if part.get("type") == "output_text")
    if not message or result.get("status") != "completed":
        raise ValueError("incomplete review")
    return message

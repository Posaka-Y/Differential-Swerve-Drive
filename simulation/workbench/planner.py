"""Select one simulation-only experiment through the repository's Codex adapter."""
import json
import sys
from experiment import ISAAC

sys.path.insert(0, str(ISAAC))
from codex_loop import run_codex

data = json.load(sys.stdin)
schema = {"type":"object", "additionalProperties":False, "required":["load","reason"],
          "properties":{"load":{"type":"number","enum":data["choices"]},"reason":{"type":"string"}}}
reply = run_codex("正転の実測電流指令への適合を改善するため、次にIsaac Simで試す車輪抵抗(N m)を"
                  "choicesから1つ選び、既存のRMSを引用して仮説と比較方法を日本語2文で説明してください。"
                  "逆転は検証専用です。入力 " + json.dumps(data), schema, timeout=85)
print(json.dumps(reply))

"""Turn numeric trial results into a reviewable, simulation-only experiment proposal."""
from concurrent.futures import ThreadPoolExecutor
import json
import re
import threading
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import motion_jobs
from motion_nightly import CANDIDATES

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="motion-proposal")
_guard = threading.Lock()
_pending = set()
SCHEMA = dict(type="object", additionalProperties=False, required=["hypothesis", "experiment", "measurement", "candidate"],
              properties={**{field: {"type": "string"} for field in ("hypothesis", "experiment", "measurement")},
                          "candidate": {"type": "string", "enum": [*CANDIDATES, "none"]}})


def _key():
    path = motion_jobs.STORE.parent / "simsync-openai.env"
    if not path.is_file() or path.is_symlink() or path.stat().st_mode & 0o077:
        return None
    for line in path.read_text().splitlines():
        name, separator, value = line.partition("=")
        if separator and name.strip() == "OPENAI_API_KEY":
            key = value.strip().strip("\"'")
            return key if re.fullmatch(r"sk-[A-Za-z0-9_-]{20,400}", key) else None
    return None


def _request(key, evidence):
    instructions = (
        "SimSyncの集計から、次のシミュレーション試験を1件だけ日本語で提案する。"
        "実機操作は提案しない。hypothesisは観測と仮説を区別し数値を1つ以上引用する。"
        "experimentは同じ条件の基準と、変更する1項目を示す。measurementは採否を判断する比較量を示す。"
        "変更は速度、減速率、摩擦、左右差など実行前に設定できる入力に限る。"
        "実測を使って軌跡・終点を直接平行移動したり、目標値を実測へ合わせたりしない。"
        "現データで合わせる場合は、別の速度または走行で確かめる手順をmeasurementに含める。"
        "候補一覧で実行できるときはcandidateにそのIDを書き、experimentはその条件と一致させる。"
        "当てはまる候補がなければcandidateをnoneにする。"
        "未測定の原因、機体情報、結果は作らない。各項目200文字以内。"
    )
    body = dict(model="gpt-6.2-sol", store=False, max_output_tokens=1000, instructions=instructions,
                input=json.dumps(evidence, ensure_ascii=False, allow_nan=False),
                text={"format": {"type": "json_schema", "name": "simsync_proposal", "strict": True, "schema": SCHEMA}})
    request = Request("https://api.openai.com/v1/responses", data=json.dumps(body).encode(),
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urlopen(request, timeout=60) as response:
        data = json.load(response)
    if data.get("status") != "completed":
        raise ValueError("提案の応答が途中で終了しました。")
    content = "".join(part["text"] for item in data.get("output", []) for part in item.get("content", [])
                      if part.get("type") == "output_text")
    result = json.loads(content)
    if (not isinstance(result, dict) or result.keys() != set(SCHEMA["required"])
            or result.get("candidate") not in [*CANDIDATES, "none"]
            or any(not isinstance(value, str) or not 1 <= len(value.strip()) <= 300 for value in result.values())):
        raise ValueError("提案の形式を確認できませんでした。")
    return result


def status(directory):
    with _guard:
        if directory in _pending:
            return {"phase": "running"}
        path = directory / "proposal.json"
        if path.is_file():
            return json.loads(path.read_text())
    return {"phase": "ready" if _key() else "needs_key"}


def start(directory, entry):
    key = _key()
    if not key:
        raise ValueError("SimSync専用のAPIキーを保存してください。")
    identification = entry.get("identification") or {}
    if not entry.get("complete") or identification.get("phase") != "done":
        raise ValueError("試験が3回そろい、詳しい解析が終わるまでお待ちください。")
    if not entry["analysis"]["valid"]:
        raise ValueError("実測できた走行が揃っていません。")
    # Only rounded numeric evidence and enumerated trial conditions leave this machine.
    evidence = dict(condition=entry["condition"], comparison=entry["analysis"],
                    lateral=identification.get("lateral", {}), wheels=identification.get("wheels", {}),
                    nightly_candidates=CANDIDATES if entry["condition"]["mode"] == "distance" else {})
    with _guard:
        path = directory / "proposal.json"
        if directory in _pending or (path.is_file() and json.loads(path.read_text()).get("phase") == "done"):
            return
        _pending.add(directory)
        _executor.submit(_generate, directory, key, evidence)


def _generate(directory, key, evidence):
    data = {"phase": "error", "message": "提案を受け取れませんでした。"}
    try:
        try:
            payload = _request(key, evidence)
            data = {"phase": "done", **payload}
        except HTTPError as error:
            if error.code in (401, 403):
                data["message"] = "APIキーまたはプロジェクトの利用権限を確認してください。"
            elif error.code == 429:
                data["message"] = "APIの利用上限に達しました。利用状況を確認してから再試行してください。"
        except (URLError, TimeoutError, ValueError):
            pass
        temp = directory / "proposal.tmp"
        temp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False))
        temp.replace(directory / "proposal.json")
    finally:
        with _guard:
            _pending.discard(directory)

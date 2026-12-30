"""Read only local Parquet. Interpret acknowledged last-tool claims conservatively."""

import gzip
import json
import zlib


def _assessment(trace):
    if trace is None:
        return None, ""
    if not isinstance(trace, dict) or type(trace.get("step")) is not int:
        raise ValueError("invalid last event or missing trace step")
    tool = trace.get("tool")
    output = trace.get("output") or ""
    if not isinstance(output, str):
        raise TypeError("invalid tool output")
    location = f" / event {trace['step']}"
    if tool == "exec" and "agent_claim" in output:
        # Some released nested exec responses end in the middle of a JSON string.
        prefix = output.partition("Output:\n")[2].lstrip().replace(chr(92), "")
        if prefix.startswith(
            '{"content":[{"type":"text","text":"{"ok":true,"agent_claim":"failure",'
        ):
            return "failure", location + " (receipt prefix only)"
    if tool != "assess" or "agent_claim" not in output:
        return None, location
    try:
        receipt = json.JSONDecoder().raw_decode(output.partition("Output:\n")[2].lstrip())[0]
        args = json.loads(trace["arguments_json"])
        if (
            receipt["ok"] is True
            and isinstance(receipt["observation_id"], str)
            and receipt["observation_id"]
            and receipt["observation_id"] == args["observation_id"]
            and receipt["agent_claim"] == args["outcome"]
        ):
            return receipt["agent_claim"], location + " / " + str(args["observation_id"])
    except (KeyError, TypeError, ValueError):
        pass
    return None, location + " (unverified receipt)"


def _recover(row, data, ref):
    ep = data["episode"]
    key = ep["episode_key"]
    result = data["official_result"]
    fields = [
        (ep["episode_name"], row["episode"]),
        (ep["seed"], row["seed"]),
        (ep["attempt"], row["attempt"]),
        (ep["task"], row["task"]),
        (key["index"], row["init_index"]),
        (key["config"], row["task_config"]),
        (key["task"], row["task"]),
    ]
    if any(type(a) is not type(b) or a != b for a, b in fields):
        raise ValueError("episode identity mismatch")
    if (
        result["evaluated"] is not True
        or result["success"] is not bool(row["score"])
        or result["score"] != row["score"]
        or type(result["score"]) not in (int, float)
    ):
        raise ValueError("independent evaluator mismatch")
    trace = row["last_event"]
    if trace.get("ok") is False:
        raise ValueError("rejected assessment")
    args = json.loads(trace["arguments_json"])
    obs = args["observation_id"]
    outcome = args["outcome"]
    if (
        not isinstance(obs, str)
        or not obs.strip()
        or outcome not in ("success", "failure", "unknown")
    ):
        raise ValueError("invalid assessment request")
    if data["policy_finished"]["ended_on_assess"] is not True:
        raise ValueError("assessment not terminal")
    if len(data["assessments"]) != 1:
        raise ValueError("missing or ambiguous terminal assessment")
    for field in ("assessments", "native_tool_results"):
        receipts = [
            r for r in data[field].values() if r.get("observation_id") == obs and "agent_claim" in r
        ]
        if (
            len(receipts) != 1
            or receipts[0].get("ok") is not True
            or receipts[0]["agent_claim"] != outcome
        ):
            raise ValueError("missing, ambiguous or contradictory receipt")
    if row["receipt"] == "inline":
        if trace.get("ok") is not True or row["claim"] != outcome:
            raise ValueError("unconfirmed inline receipt")
        row["receipt"] = "confirmed"
        row["location"] += f" / confirmed by {ref}"
    else:
        row.update(receipt="recovered", claim=outcome)
        row["location"] += f" / {obs} / recovered from {ref}"


def _restore(rows, path):
    if not path.exists():
        return
    pending = {}
    for row in rows:
        if row.get("receipt") != "inline" and (
            row.get("receipt") != "missing" or row["last_event"].get("output")
        ):
            continue
        eid = row["episode_id"]
        if (
            not isinstance(eid, str)
            or not eid.strip()
            or type(row["attempt"]) is not int
            or row["attempt"] < 0
            or eid in pending
        ):
            raise ValueError(f"{path.name}: missing or ambiguous episode identity")
        pending[eid] = row
    if not pending:
        return
    seen = set()
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for n, line in enumerate(stream, 1):
            ref = f"{path.name}:{n}"
            try:
                data = json.loads(line)
                eid = data["episode_id"]
                if eid not in pending:
                    continue
                if eid in seen:
                    raise ValueError("duplicate episode in metadata")
                seen.add(eid)
                _recover(pending[eid], data, ref)
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                raise ValueError(f"{ref}: {exc}") from exc


def parquet_rows(path, model, meta=None, *, verify_inline=False):
    try:
        import duckdb
    except ImportError as e:
        raise ValueError("Parquet requires the parquet extra: pip install '.[parquet]'") from e
    if not path.is_file() or any(s in str(path.resolve()) for s in "*?[]"):
        raise ValueError("expected a local Parquet file without glob characters")
    try:
        with duckdb.connect(config={"autoinstall_known_extensions": False}) as db:
            relation = db.read_parquet(str(path.resolve()))
            if model:
                attempt = "attempt," if meta is not None else ""
                relation = relation.project(f"""{attempt} model, episode, task, task_config, init_index, seed, episode_id,
                    step_limit, instruction, task_note, protocol, score,
                    official, official.steps_used as steps, official.end_reason as end_reason,
                    eval_rules.context_cap_tokens as context_cap, eval_rules.image_cap as image_cap,
                    traces[-1] as last_event""")
            elif "case_id" not in relation.columns:
                raise ValueError(f"{path.name}: supply a RoboTwin model selector or use case_id")
            selected = []
            names = relation.columns
            for i, values in enumerate(relation.fetchall()):
                row = dict(zip(names, values))
                if not model:
                    yield f"{path.name}[{i}]", row
                elif row["model"] == model:
                    if row["score"] not in (0, 1):
                        raise ValueError(f"{path.name}: expected binary score")
                    try:
                        row["ended_by"] = (row["official"] or {}).get("ended_by")
                        claim, location = _assessment(row["last_event"])
                    except (TypeError, ValueError) as exc:
                        raise ValueError(f"{path.name}[{i}]: {exc}") from exc
                    if (row["last_event"] or {}).get("tool") == "assess" and claim is None:
                        row["receipt"] = "missing"
                    elif verify_inline and (row["last_event"] or {}).get("tool") == "assess":
                        row["receipt"] = "inline"
                    row.update(claim=claim, location=location, success=bool(row["score"]))
                    selected.append(row)
            if meta is not None:
                try:
                    _restore(selected, meta / (path.stem + ".jsonl.gz"))
                except (EOFError, zlib.error) as e:
                    raise ValueError(f"invalid compressed metadata for {path.name}") from e
            for row in selected:
                yield f"{path.name} / {row['episode_id']}" + row["location"], row
    except duckdb.Error as e:
        raise ValueError(f"{path.name}: {e}") from e

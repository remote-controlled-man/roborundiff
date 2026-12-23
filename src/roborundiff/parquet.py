"""Read only local Parquet. Interpret acknowledged last-tool claims conservatively."""

import json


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


def parquet_rows(path, model):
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
                relation = relation.project("""model, episode, task, task_config, init_index, seed, episode_id,
                    step_limit, instruction, task_note, protocol, score,
                    official.steps_used as steps, official.end_reason as end_reason,
                    eval_rules.context_cap_tokens as context_cap, eval_rules.image_cap as image_cap,
                    traces[-1] as last_event""")
            elif "case_id" not in relation.columns:
                raise ValueError(f"{path.name}: supply a RoboTwin model selector or use case_id")
            names = relation.columns
            for i, values in enumerate(relation.fetchall()):
                row = dict(zip(names, values))
                if not model:
                    yield f"{path.name}[{i}]", row
                elif row["model"] == model:
                    if row["score"] not in (0, 1):
                        raise ValueError(f"{path.name}: expected binary score")
                    try:
                        claim, location = _assessment(row["last_event"])
                    except (TypeError, ValueError) as exc:
                        raise ValueError(f"{path.name}[{i}]: {exc}") from exc
                    yield (
                        f"{path.name} / {row['episode_id']}" + location,
                        dict(row, claim=claim, success=bool(row["score"])),
                    )
    except duckdb.Error as e:
        raise ValueError(f"{path.name}: {e}") from e

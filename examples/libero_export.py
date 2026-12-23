"""Copy beside LIBERO's standalone evaluate.py. Requires no RoboRunDiff install."""

import json
from operator import index
from pathlib import Path


def save_episodes(save_folder, *, suite, task_id, task_file, seed, indices, dones, max_steps):
    if not len(indices) or len(indices) != len(dones):
        raise ValueError("expected one final done flag per vector slot")
    rows = []
    for slot, (state, done) in enumerate(zip(indices, dones)):
        # LIBERO accumulates Python bool and numpy.bool_ in the same list.
        value = done.item() if hasattr(done, "item") else done
        if type(value) is not bool:
            raise ValueError(f"slot {slot}: expected boolean done")
        key = [suite, index(task_id), task_file, index(seed), index(state), slot]
        rows.append(
            json.dumps(
                {
                    "case_id": "libero-vector/" + json.dumps(key, separators=(",", ":")),
                    "success": value,
                    "conditions": {"max_steps": index(max_steps), "vector_size": len(indices)},
                    "source_ref": f"{Path(save_folder).name} vector slot {slot}",
                }
            )
        )
    path = Path(save_folder).with_suffix(".jsonl")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        stream.write("\n".join(rows) + "\n")
    return path

"""Selected numeric observations reconstructed from the sources in docs/evidence.md."""

from .compare import Episode, compare


def demo(name):
    if name == "claims":
        a, b = "Qwen3.8-Flash-Next", "AGP_Qwen3.6 (SFT)"
        one = "place_shoe-randomized-016"
        two = "place_dual_shoes-randomized-016"

        def shoe(case, ref, steps, claim):
            return Episode(
                case,
                False,
                ref,
                claim=claim,
                end_reason="agent_end",
                steps=steps,
                conditions={
                    "seed": 100022 if case == one else 100023,
                    "step_limit": 500 if case == one else 600,
                    "context_cap": 225000,
                    "image_cap": 512,
                },
            )

        result = compare(
            [
                shoe(one, "eval-0012.parquet / event 142 / o180", 361, "failure"),
                shoe(two, "eval-0011.parquet / event 54 (receipt prefix only)", 157, "failure"),
            ],
            [
                shoe(one, "eval-0005.parquet / event 136 / o186", 473, "success"),
                shoe(two, "eval-0005.parquet / event 201 / o187", 569, "success"),
            ],
        )
    elif name == "regression":
        a, b = "ACT · previous evaluation", "ACT · deterministic evaluation"
        one, two = "Ketchup / init 11 / seed 3001", "Butter / init 15 / seed 3001"
        result = compare(
            [
                Episode(
                    one, True, "heldout_act_obj_aug_r1_75k_s3001-3002_nas10.json[82]", steps=146
                ),
                Episode(
                    two, False, "heldout_act_obj_aug_r1_75k_s3001-3002_nas10.json[130]", steps=280
                ),
            ],
            [
                Episode(one, False, "act_aug_75k.json[124]", steps=280),
                Episode(two, True, "act_aug_75k.json[196]", steps=196),
            ],
        )
    else:
        a, b = "Run 2 · median", "Run 3 · C1"
        one, two = "LIBERO Long / task 0 / trial 0", "LIBERO Long / task 0 / trial 7"
        result = compare(
            [
                Episode(one, True, "run2/episodes.jsonl:1", model_calls=62, steps=248),
                Episode(two, False, "run2/episodes.jsonl:8", model_calls=130, steps=520),
            ],
            [
                Episode(one, True, "run3/episodes.jsonl:1", model_calls=137, steps=274),
                Episode(two, True, "run3/episodes.jsonl:8", model_calls=259, steps=517),
            ],
            130,
        )
    result.update(labels=[a, b], demo=name)
    return result

# Four RoboTwin assessment receipts

These are shortened JSONL reconstructions of public [Agent-as-Policy simulation records](https://huggingface.co/datasets/Agent-as-Policy/agent-as-policy-sim/tree/0286d531c69037c3a23f25784cc010a58eb20375/robotwin) by the Agent-as-Policy authors, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We kept the episode name, model, seed, initial state, step count, ending, evaluator outcome and confirmed claim. The source references identify the shard, final event and observation. No trajectories or images are included.

The four Parquet outputs were empty at the last assessment. The [matching metadata](../../docs/receipts.tsv) confirmed three failure claims and one success. The evaluator failed all four. We extracted the expected fields using RoboRunDiff 0.3.0 with local metadata. See the [evidence and limitations](../../docs/evidence.md#the-missing-receipt).

From the repository root, `roborundiff replay tests/robot` should pass with the reviewed evidence. `roborundiff check tests/robot` should return 1 for the known shake-bottle conflict. Removing its claim from a temporary copy should fail replay against `--snapshot tests/robot.rrd.json`, even though the evaluator score stays at zero.

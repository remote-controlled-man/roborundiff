# Robot evaluation

RoboRunDiff compares a baseline and a candidate on the same evaluation cases.

## Language

**Explicit claim**
An agent's final judgment that a task succeeded or failed. An unknown judgment or absent statement provides no explicit claim.

**Claim coverage**
The fraction of matched cases with an explicit claim on a specified side or on both sides.

**Claim conflict**
The agent declares success on a task the evaluator marked as failed.

**New conflict**
A candidate conflict when the baseline task succeeded or the baseline explicitly reported failure. Either observation rules out a baseline conflict.

**First observed conflict**
A candidate conflict after a failed baseline with no explicit claim. The candidate conflict is known, but when it began is uncertain.

**Claim loss**
A case with an explicit baseline claim and no explicit candidate claim. This is a loss of evidence even if the task improved or another case gained a claim.

**Assessment receipt**
An acknowledgment of a specific agent verdict and observation. The task evaluator determines whether the task actually succeeded.

**Benchmark termination**
The benchmark ends a task before the agent supplies a verdict. A successful benchmark termination can leave a run without a final claim.

**Smoke evaluation**
A short run that checks whether the evaluation pipeline works. Its outcomes cannot establish policy performance.

**Replay snapshot**
The reviewed evidence expected for each case in a saved run. An expected failure can be a useful test case.

**Offline replay**
Reading the current evaluation output again and checking it against a replay snapshot. It checks recorded evidence without running a policy or simulator.

**Evaluation plan**
A reviewed list of expected scenario IDs and evidence requirements. It can be written before a run or generated from a trusted example. Outcomes may vary.

**Case identity**
The stable combination of scenario attributes that distinguishes one intended trial. Intentional repeats need a replicate identifier.

**Evaluation group**
A set of cases for one experiment, such as a model or a control condition. An existing group has corresponding baseline evidence. A new group has none.

**Case coverage**
The fraction of expected identities observed at least once. Repeating an identity adds a record without increasing coverage.

**Inherited finding**
An issue already present in the supplied parent for the same case and evidence field. An audit reports it separately from a newly introduced failure.

**Scenario label**
The recorded attributes used to distinguish starting scenarios within an evaluation group. Multiple trials may deliberately share a label. A reset seed alone cannot establish the physical start.

**Scenario overlap**
The number of distinct labels present in both runs for the same comparison scope. Even complete overlap does not guarantee that each trial used the same start as its counterpart.

**Pair coverage**
The fraction of recorded baseline trials with a unique matching trial, a compared outcome and matching recorded scenario labels on both sides. Missing labels leave the starting scenario unverified.

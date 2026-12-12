# Best demo on the smoke task (not a held-out id)

Run once on `AbsaOSS__generate-release-notes-207` with an extra instruction (`tools/demo_subtask_instruction.md`) that makes the agent call `delegate_subtask` once. Purpose: check the sub-task level and the Gemini thought-signature patch live before any held-out Best run. It is not in `runs/`, `traces/` or RESULTS.md. Reward 0.0 is not a result for this task; the point is the trace.

What the trace shows: 37 records (36 main calls, 1 sub-task on the cheap model under S1, $0.0023 reference), 3 switches (call 17 strong to cheap under D1, call 23 cheap to strong under E1, call 32 strong to cheap under D1), no Gemini 400 after the switch back to Gemini, no exception. The receipt estimates routing cost $0.0122 more than staying pinned on this small session.

# The analysis runs between pipeline steps and applies its result as a whole

The trend analysis runs in the pipeline worker, between two steps and under
`pipeline.lock`, not in a background loop of `serve` like the collection and the
backup. A background loop runs beside the pipeline, so its role would overlap a
step's role on the same plan and would need a second way to wait for the plan.
The cost is that a long analysis delays the next step.

Its result is applied as a whole: checked in full, stored in the database, and
only then written to the trend files under `trends.lock`. The files cannot change
in one transaction, so what is to be written is fixed before the first write.
After a crash the same writes are repeated, without running the role again, and
repeating them changes nothing more. Checking the result again instead would
refuse it, because the first writes already changed the trends.

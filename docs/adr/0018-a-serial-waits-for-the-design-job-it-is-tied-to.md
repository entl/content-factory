# A serial waits for the design job it is tied to

A serial that starts from an idea with a design job is tied to that job. The
director writes the vision for that design only, also before it exists, because
you started the job for this idea. After you approve the vision, production waits
until the job ends.

A waiting serial counts as a paused one, so that one design job does not stop the
factory: another serial may start and publish, and at most two are open. Its
status stays `vision`, as production has not started, and no new status is needed.
Before the vision's approval it is an ordinary serial.

The wait is a node of the pipeline's graph, and the tie is a table of its own,
`design_ties`, which keeps what the serial's other rows do not say: that the
vision is approved, and which question is open. The question after a rejected job
belongs to no step run, so the tie holds its id, as a design job holds the id of
its own question.

The question uses the three answers every decision has. Approve and Request
changes both write a new vision, as the approved one was written for a design
that does not exist; you approve it as usual. Request changes carries the name of
a design in its text. Selectable options would be a new kind of decision.

What remains: nothing ends a wait while its job is open, except your answer to
one of the job's own questions. Design steps give way to production, so a serial
can wait long while another is produced.

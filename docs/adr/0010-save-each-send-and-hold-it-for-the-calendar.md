# Every send is saved first, and the scheduler holds publishing for the calendar

A draft cannot be asked about safely by looking at TikTok, and a repeated one is hard to undo. So the Postiz publisher commits a row in `draft_attempts` before it asks Postiz to create the post, and records the reply in a later transaction. An attempt without a usable reply is unknown, and unknown is never turned into "not sent". A file in `DATA_DIR` was rejected: the calendar needs the attempts too, and a committed row survives a power cut.

Postiz sends asynchronously, so "draft sent" means that it reported the post as delivered, not only accepted. A post it reports as `ERROR` is unknown, not failed, because the error can come after the video reached TikTok. Asking the owner costs less than a second draft.

The calendar (one draft a day, the set hour, the limit, the order of serials) is a pure module, and the scheduler asks it before it advances a thread to publishing. A held episode therefore has no step run, round or escalation, and other work goes on. Inside the publishing step it would have to look like a wait, and hold the one thread that the scheduler runs.

Consequences: an attempt that may have been sent uses up its day, even when nothing arrived. A publishing run that already started and can send nothing more is never held, so that after a crash it records its result or asks at once.

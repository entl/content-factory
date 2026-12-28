# The saver keeps the position, `step_runs` decides what is finished

The pipeline is a LangGraph graph with one thread per idea. The official Postgres saver keeps where each thread stands and writes it after every step. It does not decide what has been done: before a step does any work, the pipeline looks for a finished step run of the same work, step and round, and uses its saved result instead.

Both exist because neither is enough. The saver writes its position in transactions of its own, so it cannot save it together with the serial, episode, idea and publication changes that follow from a step. After a crash its position can be one step behind, and the step is entered again. `step_runs` holds the result in the same transaction as those changes, so entering it again calls nothing, buys nothing and sends nothing. The UI also needs step runs. On its own, `step_runs` would leave the program to work out from the rows where the work stands, with the order of the line written a second time.

Consequences: a step's effect on the position must depend only on the position and the saved result, so that replaying it leads to the same place. The saver's tables are not numbered migrations, because its own setup cannot run inside a transaction; `migrate` runs it separately.

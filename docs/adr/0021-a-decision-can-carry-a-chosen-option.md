# A decision can carry a chosen option

[0018](0018-a-serial-waits-for-the-design-job-it-is-tied-to.md) kept to the three
answers every decision has and avoided selectable options. The owner now wants to
pick the design when approving a vision, and writing its name into a change
request is slow and error-prone.

An answer may therefore carry a `choice`, stored with the decision. Only the
approval of a vision in the UI takes one. It is checked when the answer arrives,
the first answer still wins, and choosing another design than the vision's is an
approval that leads to a rewrite and a new question, not to production. Telegram
offers no choice: approving there accepts the design the message names.

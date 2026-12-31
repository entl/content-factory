# Content Factory

An autonomous factory that turns trends into short animated serials for TikTok and other platforms.

## Language

### Story

**Idea**:
A high-level inspiration for a serial, without specific details. It may reference a Design but never contains one.
_Avoid_: Brief, pitch, concept

**Inbox**:
The queue of Ideas waiting for the Director, filled by the Owner and the Researcher.
_Avoid_: Backlog

**Vision**:
The Director's expansion of one Idea into the whole serial: story, main characters, high-level twists and number of episodes. It contains no script.
_Avoid_: Outline, treatment, plan

**Script**:
The detailed, producible text of one Episode, written from the Vision.
_Avoid_: Scenario, screenplay

**Serial**:
A story of 3 to 5 Episodes that uses exactly one Design.
_Avoid_: Series, season, show

**Episode**:
One video of a Serial, and the unit that is produced, approved and published.
_Avoid_: Part, clip

**Take**:
One voicing of all the spoken lines of one Episode, in order. It is what the per-take credit limit applies to.
_Avoid_: Recording, voiceover

**Bible**:
The record of what must stay consistent across one Serial's Episodes: its characters, world rules, Design, voices and content limits, copied from the approved Vision, followed by what each Episode with an accepted Script establishes.

**Voice list**:
The voices the factory may use, each with a name. The Director gives every speaker of a Serial one of them.
_Avoid_: Cast list, voice bank

**Sound library**:
The sound effects and music the factory keeps and reuses, shared by every Design.
_Avoid_: Asset folder, sample pack

**Cue**:
A place in an Episode's lines where a sound effect or music is heard.
_Avoid_: Marker, trigger

**Silent render**:
A render of an Episode's picture alone, without sound, made and checked while its sound effects are not ready.
_Avoid_: Preview, draft render

**Intermediate file**:
A file made on the way to an Episode's video, not needed to publish or render it again: a leftover render, a check result or a render log. It is deleted 7 days after publication.
_Avoid_: Temporary file, which is a half-written file; cache

**Shot**:
One timed stretch of an Episode's picture, listed in the Script's shot table.
_Avoid_: Scene, cut

**Caption cue**:
A stretch of caption text shown on screen from one time to another.
_Avoid_: Subtitle, caption line

### Visuals

**Design**:
A reusable, story-independent visual language, made of a specification and the kit that draws it.
_Avoid_: Style, look, theme

**Design library**:
All Designs and Proposed designs, each with a name, a description and pictures. See [docs/design-library.md](docs/design-library.md).

**Proposed design**:
A named look in the Design library that is not built yet, so no Episode can be made in it. The Researcher or the Owner adds it, several Ideas may refer to it, and a Design job, started by the Owner or by approving a Vision written for it, turns it into a Design.

**Design brief**:
A description, with references, of a Design that does not exist yet. Its format is in [docs/ideas.md](docs/ideas.md#design-brief).

**Design job**:
The work from a Design brief to an approved Design, started by an act of the owner. A Serial that refers to it meanwhile has a Design wait. See [docs/design-job.md](docs/design-job.md).
_Avoid_: Design task, design run

**Design wait**:
The time from the approval of a Serial's Vision until the Design of its Design job is approved, or the job is rejected. The Serial has not started production and counts as paused. See [docs/design-job.md](docs/design-job.md#a-serial-that-waits).
_Avoid_: Design block, hold

**Serial assets**:
The characters, places and props made for one Serial from its Design and reused across its Episodes.
_Avoid_: Design assets, episode design

### Shared memory

**Trend**:
An observed topic, visual, story, sound, hook or format that is drawing attention now, with its evidence and a stage: rising, peak or fading. A faded one is archived and may return.
_Avoid_: Hype, hot topic

**Collection**:
The raw data saved from one source at one time. It is not a Trend: nobody has judged it, and most of it never becomes one.
_Avoid_: Trend data, scrape, snapshot

**Analysis**:
One run of the Researcher over the newly collected data and the web, which updates the Trends.
_Avoid_: Research run, scan

**Suggestion**:
A proposed improvement, with evidence from published Episodes, that the owner has not accepted yet.
_Avoid_: Feedback, recommendation

**Lesson**:
A Suggestion the owner accepted, which every role then follows.
_Avoid_: Rule, best practice

### Roles

**Owner**:
The one human who runs the factory, answers Escalations and publishes the drafts.
_Avoid_: User, admin

**Safety checker**:
The role that judges each Idea against the content policy before the Director sees it.
_Avoid_: Moderator, filter

**Researcher**:
The role that keeps Trends current and writes Ideas and Design briefs.

**Feedback analyst**:
The role that studies published Episodes and their viewers and writes Suggestions.
_Avoid_: Feedback agent

**Script writer**:
The role that writes each Episode's Script from the Vision.

**Sound producer**:
The role that makes an Episode's voice and sound effects.

**Animator**:
The role that makes Serial assets and animates Episodes in the Serial's Design.

**Post-producer**:
The role that combines voice, sound effects and visuals into the finished Episode and writes its description and hashtags.

**Director**:
The role that turns Ideas into Visions and approves each Script and each finished Episode.

**Escalation**:
A Decision raised because the factory cannot go on by itself. While one is open on an Episode, neither that Episode nor any later one of its Serial is produced. While one is open on a whole Serial, none of its Episodes is.
_Avoid_: Interrupt, block

**Decision**:
A question the Owner has to answer: an approval or an Escalation. It is open until the first answer: approve, reject or request changes.
_Avoid_: Task, ticket

**Notifier**:
A way the Owner is told about Decisions by the process that opens or answers them. The Telegram bot is not one: it reads Decisions from the database.
_Avoid_: Channel

### Production

**Good backup**:
A backup file whose every entry is as its manifest lists it. Only good backups count and are removed when old.
_Avoid_: Valid backup, snapshot

**Channel**:
The outlet that Serials are made for. Everything the pipeline records belongs to one.
_Avoid_: Account, tenant

**Step run**:
One round of one step of the production line, with its status. A finished one holds the step's result and is never changed or run again.
_Avoid_: Job, stage

**Fix round**:
One return of a finished or failed video to the role that has to repair it.
_Avoid_: Revision, retry

**Plan wait**:
The time during which the Claude plan is used up, so that no role starts.
_Avoid_: Pause, sleep

**Agent run**:
One attempt of a role through Claude Code, with what it used and how it ended.
_Avoid_: Session, call

**Board**:
The view of every Serial and Episode: its status, its current step and what it waits for.
_Avoid_: Dashboard, which is the software factory's page

**Activity**:
The Step runs that are running now. Without a running Worker there is none.
_Avoid_: Progress

**Worker**:
The process that runs the pipeline again and again, started by `serve` beside the local API. The Render worker is something else.
_Avoid_: Daemon, scheduler

**Owner secret**:
The value that shows the local API that a request to change something comes from the Owner.
_Avoid_: Password, token

**Publication**:
The record of one Episode on one platform, from the draft sent to the confirmed post.
_Avoid_: Post, upload

**Draft**:
An Episode's video in the TikTok inbox, waiting for the Owner to publish it.

**Draft attempt**:
One try to send a Draft, recorded before the request: sent, refused or unknown.

**Publishing slot**:
The time from which the calendar lets the next Draft be sent.
_Avoid_: Schedule

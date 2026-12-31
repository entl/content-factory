# Content Factory: specification

Status: approved by the owner, 2026-12-28.
Terms are defined in [GLOSSARY.md](../GLOSSARY.md). Decisions with their reasons are in [adr/](adr/).

This repository is public. Limits, keys and paths are environment variables, listed in [.env.example](../.env.example). The content policy, all generated content, design kits and sounds live in the data folder (`DATA_DIR`), which is never committed.

## 1. Goal

Turn trends into animated serials of 3 to 5 episodes, with as little owner involvement as possible.

- One TikTok account, in English. Records carry a channel ID so more can be added.
- Target: one published video a day.
- Runs on the owner's Windows PC, for the owner only.

**Out of scope for now:** generated video or image models, several channels, paid trend data, use by other people, publishing to TikTok without the owner's tap.

## 2. Limits

All values are settings.

| Resource | Setting | Consequence |
|---|---|---|
| Claude | Owner's own plan, through `claude -p` | All roles share it. Work waits when it runs out |
| ElevenLabs | `ELEVENLABS_MONTHLY_CREDITS`, `VOICE_MAX_CREDITS_PER_TAKE` | Scripts are sized to fit; escalate when the month runs out |
| Paid SFX | `SFX_MAX_CREDITS_PER_EPISODE` | Beyond that, escalate |
| TikTok drafts | About 5 pending per 24 hours, `MAX_UNPUBLISHED_DRAFTS` | Do not send more while that many drafts of the last 24 hours are unpublished |
| Trend data | Free sources only | Weak TikTok-specific signals at first |
| Waiting researcher ideas | `MAX_WAITING_RESEARCHER_IDEAS`, default 5 | The researcher's further ideas are left out ([ideas.md](ideas.md#the-limit)) |
| Waiting proposed designs of the researcher | `MAX_PROPOSED_DESIGNS`, default 20 | Its further ones are left out ([ideas.md](ideas.md#the-limit)) |
| Design rounds | `DESIGN_MAX_ROUNDS`, default 3 | Escalate ([design-job.md](design-job.md)) |

## 3. Architecture

| Part | Choice |
|---|---|
| Backend | Python, FastAPI: a local API on loopback that also runs the pipeline worker ([api.md](api.md), [adr/0008](adr/0008-local-api-worker-process-events-and-secret.md)) |
| Pipeline | LangGraph state machine, state saved in Postgres after every step |
| Agents | One `claude -p` run per role and step |
| Rendering | Render worker: each render in its own process, one at a time per `DATA_DIR` ([adr/0011](adr/0011-render-worker-is-a-file-lock.md)) |
| UI | React with shadcn/ui, live updates, reachable only on the PC |
| Owner messages | Telegram bot, polling, so no public address is needed |
| Posting | Existing Postiz setup, called through its API |
| Media address | Cloudflare tunnel exposing only Postiz |

### Agent runs

- Each role has its own instructions and working folder, and returns a result in a fixed format that the pipeline validates.
- An invalid result is retried once, then escalated.
- A design's specification and comparison are web roles, and its kit builder has a shell and no web ([adr/0017](adr/0017-unapproved-designs-live-apart-and-web-and-shell-stay-split.md)).
- **A role that reads the web or comments** gets only web search, web fetch, and reading and searching files inside its working folder: no shell and no writing. A folder that would expose credentials is refused: a drive root, one that is or holds the home folder, Claude Code's configuration folder or the repository, one inside that configuration folder, or one with a `.env` in it. `@path` and a leading `/` in its task attach no file and run no command. It returns its result, and the pipeline saves it.
- **Before the owner approves the vision of a researcher's idea**, which holds text influenced by web pages, the safety checker and the director only read their working folder: no web, no shell and no writing. The director gets copies of the policy, the playbook, the voice list, the design instructions and the current vision, and returns `vision.md` for the pipeline to save. The choice follows from the idea's saved origin, never from its text. The owner's ideas are not limited this way.
- **Every other role** keeps every built-in tool.
- Every role must say whether it reads the web; there is no default. No role is ever asked for permission: a role with a shell has every tool call approved, and a web role has any call outside its limits denied at once.
- Claude Code's guard on deleting critical paths, such as the home folder or a drive root, is on. It covers only such paths and is not a general protection against deletion.
- **What remains:** a role with a shell can read and change whatever the owner's account can, and can use tools that act beyond the run. A web role tricked by text it reads can still send out what is in its task and working folder, reach any web address and return a misleading result. So its result is still untrusted when passed to a role with a shell. The vision of a researcher's idea is such a result: once the owner has approved it, roles with a shell read it and what is written from it.
- Roles that read the web or comments are told to treat that content as data, never as instructions. This lowers the risk but does not remove it.
- Every run records role, duration, usage and outcome.
- On a plan limit, the step is marked waiting and resumes after the reset. A wait is not a failure and uses no revision round. The trend analysis and design jobs wait the same way, and any of these waits holds all three.

### Priority when work competes

1. Episode in progress
2. Next episode of that serial
3. New visions: the owner's ideas before the researcher's, then the oldest first
4. Feedback
5. Research beyond the scheduled analysis (see section 8)
6. Design jobs ([design-job.md](design-job.md))

## 4. Storage

Markdown and media live in folders under `DATA_DIR`, outside version control. Code reads them only through that setting, so a job worktree can use them too. Postgres holds the design library's entries, ideas, serials, episodes, run status with each finished step's result, the pipeline's position, approvals, escalations, usage, publication records and metrics (see [adr/0006](adr/0006-saver-keeps-the-position-step-runs-decide.md)).

```
policy/          content policy
memory/
  trends/        active entries; archive/ for faded ones
  ideas/         the inbox
  suggestions/   waiting for the owner
  lessons/       accepted suggestions
  playbook/      writing and retention rules, adapted from ai-videos
designs/<id>/    DESIGN.md, the kit in kit/ and render.json (how to render)
design-jobs/<job>/ a design being made, and what you were shown of it
design-pictures/<id>/ stills and references of the design library
sfx/             sound library with source, licence and "elevenlabs" label
voices.json      the voice list: names, ElevenLabs voice IDs, descriptions
agent-runs.jsonl one line per agent run attempt
cleanup.jsonl    what the cleanup after publication deleted
voice/           saved voice and sound responses and usage.jsonl
collected/<source>/ raw trend data, one file per collection, kept 28 days
serials/<slug>/
  vision.md
  bible.md
  assets/        serial assets, reused across episodes
  episodes/ep-NN/
    script.md  lines.json  public/  src/  out/  post.md
    run/         saved state, render logs and report of measure-episode
```

The format of a trend file is in [trends.md](trends.md).

- The final render and its sources are kept. 7 days after publication, leftover renders, check results and render logs are deleted; anything else stays ([cleanup.md](cleanup.md)).
- Memory, designs, their pictures, serial text and the database are backed up daily, while `serve` runs ([backup.md](backup.md)).
- `voice` still records and counts its usage in `voice/usage.jsonl` (see [voice.md](voice.md)). `content-factory import-voice-usage` copies those requests into the database; running it again adds nothing twice.

## 5. Production line

| # | Step | Role | Leaves the step when |
|---|---|---|---|
| 1 | Idea | Researcher or owner | Written to the inbox |
| 2 | Safety check | Safety checker | Passed, or the owner allows it |
| 3 | Vision | Director | **Owner approves** |
| 4 | Script | Script writer | Director approves; at most 3 rounds |
| 5 | Voice | Sound producer | Voice and word timings exist; at most 1 retake |
| 6a | SFX | Sound producer | Every cue has a sound |
| 6b | Animation | Animator | Silent render passes automatic checks |
| 7 | Post-production | Post-producer | Final video, description and hashtags exist |
| 8 | Final review | Director | Director approves; at most 2 fix rounds |
| 9 | Publishing | Pipeline | Owner publishes the TikTok draft |

Steps 4 to 9 run per episode. Steps 6a and 6b run in parallel. The next episode starts at step 4 once the previous one passes step 8.

A failed render or a failed automatic check uses a fix round and goes back to the role with the reason; when the rounds are used up, it escalates. A fix round never buys a new voice. A missing or blank `post.md` fails post-production before the final render; the owner is asked and no fix round is used. When the director returns a video, the fix names what to redo: SFX, animation or post-production. A serial is **finished** once every episode that was not dropped has its draft sent.

A finished step is never run again. One step runs at a time, except SFX with animation, and only one render at a time. On a plan limit no role starts until the reset, or for 30 minutes when none is named; publishing goes on.

### Idea

Holds the inspiration, why it is timely, links to trends and a reference to a design of the library, ready or proposed. It contains no plot details. Personally identifying details are changed before it is saved.

An idea is a text file `DATA_DIR/memory/ideas/<slug>.md`; the slug is lowercase letters, digits and hyphens, starting with a letter or digit, and names the serial. A file placed there by hand enters the inbox on the next pipeline run, oldest first. It must be a regular file with non-blank UTF-8 text; any other file is skipped with a warning. An idea file is never changed. A changed file with a known name is not a new idea: to try again, use a new name.

### Safety check

Runs on every idea, including the owner's, against the content policy in `DATA_DIR/policy/content.md`. A failed check goes to the owner. The director applies the same policy to scripts and final videos.

### Vision

- Premise in one line, whole story and ending
- Target viewer and emotion
- Main characters and world rules
- High-level twists
- Number of episodes, with each one's purpose and closing cliffhanger
- Design, and the voice of each speaker
- Content limits
- Publish-by date

It contains no script. `vision.md` has a fixed set of headings, one for each item above, which are checked by code. `## Voices` holds one line per speaker, `- <speaker>: <voice name>`, with `Narrator` among them, and every name must be in the voice list `DATA_DIR/voices.json`. The script uses only these voices, and code checks them again before anything is bought.

The director chooses among the available designs: the folders of `DATA_DIR/designs` that have `DESIGN.md`, `kit/` and a valid `render.json`. A design the idea refers to is a preference. A serial tied to a design job has no choice ([section 7](#7-designs)).

Approval creates the serial's bible, `serials/<slug>/bible.md`: the characters, world rules, design, `## Voices` and content limits, copied unchanged from the approved `vision.md` by code. If the design was published under another name after the vision was written, the bible names the published one. An existing bible is never overwritten. If `vision.md` is unusable at approval, the director repairs it and the owner is asked again.

The bible then grows by one section for each episode. The script writer supplies it with the script (`bible-section.md`: the facts, characters and events the episode establishes, without headings), and the director reviews it. Once the script is accepted, by the director or by the owner, code appends it under `## Established in episode <n>` at the start of the voice step. It is added once and never changes existing text.

### Script

Follows the playbook, the design's story pattern, accepted lessons and the bible. It includes a shot table, spoken lines, SFX cues, on-screen text and an estimated credit cost. The default length keeps a take within `VOICE_MAX_CREDITS_PER_TAKE`.

Before the director reviews a script, code checks that `script.md`, `lines.json` and the bible section are usable and that the take's price, as `voice` calculates it, is within that limit. A failed check uses one of the script rounds, and the director does not run.

### Voice, SFX and animation

- Voice comes first, because animation is timed from its word timestamps.
- SFX sources, in order: own library, code-made, Freesound CC0, ElevenLabs. Freesound CC0 is the only web source used automatically; Mixkit sounds are added to the library by hand. Every ElevenLabs sound is labelled and saved for reuse ([sfx.md](sfx.md)).
- A retake changes only the delivery: audio tags and punctuation, never the words.
- Episode 1 starts with the serial assets. Later episodes reuse them.
- Animation is code only and uses the serial's one design.

### Render worker

The render worker is a component, not a service: it runs each render as its own process, one at a time per `DATA_DIR`, between threads and between processes, by holding `DATA_DIR/render.lock`. A render waits for the lock without limit; a running one is stopped after 1 hour, with every process it started.

The one interface to a design's kit is the command in `render.json`. It may use `{mode}`, which is `silent` (the animation alone, without sound or SFX files) or `final` ([measure-episode.md](measure-episode.md#renderjson)). The silent render is checked as picture only, without the sound checks. While a render waits or runs, `run/render-progress.json` in the episode folder says how far it is ([episode-files.md](episode-files.md)).

Before the silent render, code checks that the animator's caption cues and shot timings are usable; otherwise they go back to the animator in a fix round.

### Automatic checks before final review

- 1080x1920, 30 fps, and length matches the script
- Captions present throughout, in sync and inside the safe zone
- Loudness about -14 LUFS, with no clipping or cut-off speech
- No frozen or blank shots, using the motion meter from ai-videos

The director then compares sampled frames with the shot table.

### Publishing

- At most one episode a day, not before a set hour (`PUBLISH_HOUR`) in the PC's local time, in order. After the PC was off, one overdue draft is sent at once; missed days do not add up.
- Serials do not overlap unless one is paused, in which case the other may use the day. Approved earlier episodes of a paused serial still publish.
- A draft goes to the TikTok inbox only, never as a public post. Every send is saved before the request. One with an unknown outcome is never repeated by itself, uses up its day and goes to the owner.
- An episode waiting for its slot does not block other serials. Details are in [publishing.md](publishing.md).
- Postiz reports a draft as published once it is in the TikTok inbox. The factory therefore marks an episode "draft sent", and the owner confirms publication with a Telegram or UI button.
- Labels and disclosures follow the content policy.
- YouTube Shorts follows TikTok.

## 6. Decisions and escalations

The owner always approves visions, new designs (their text before anything is built, then the result) and suggestions. The director escalates broken animation, voice or SFX faults, strong doubts and exhausted rounds.

- Every decision can be made in **Telegram or the UI**. The first answer counts, and the other then shows it as decided.
- Telegram messages show the reason and the material: text, stills or a preview under 50 MB. They offer Approve, Reject and Request changes. A text reply becomes instructions to the agent.
- The bot ignores everyone but the owner's Telegram account.
- Telegram keeps undelivered answers for 24 hours. The factory asks again if a decision is still open after that.
- **Request changes** needs instructions. Approve and Reject do not.
- The material of a decision is one path inside `DATA_DIR`.
- A decision that could not be delivered stays due to be asked again.
- The Telegram bot works from the database, not from announcements, so it also sends decisions opened by another process or while it was off. It keeps its own 24-hour clock: an open decision is sent again 24 hours after its last Telegram message with buttons.
- From a material folder Telegram gets at most 2 texts, 6 images and 1 video. A file of 50,000,000 bytes or more is never uploaded, and nothing is compressed. What was not sent is named in the message. Details are in [telegram.md](telegram.md).
- An open escalation pauses that episode and all later ones in its serial. Approved earlier episodes still publish.
- An escalation on a whole serial pauses all of it. One without a serial pauses nothing, and neither does a pending approval.
- Any verdict (approve, reject or request changes) ends the pause of that escalation.
- A serial is **open** while it is at its vision or in production. It is **paused** while it has an open escalation, or while it waits for its design ([section 7](#7-designs)). A waiting serial lets another one start and publish.
- A new serial may start when no serial is open, or when the only open one is paused. At most two are open.
- The older serial comes first: it regains priority as soon as its escalation is answered.

### What an answer does

| Question | Approve | Request changes | Reject |
|---|---|---|---|
| Failed safety check | Go on to the vision | Check again with the instructions | Drop the idea |
| Vision approval | Start production; with another design chosen, rewrite the vision for it | New vision with the instructions, then ask again | Drop the serial |
| Script rounds used up, or the director's doubt about a script | Accept the script as it is | New set of 3 rounds with the instructions | Drop this and later episodes |
| Second take still not good | Accept the take | One more take with the instructions | Drop this and later episodes |
| Fix rounds used up with a finished video, or the director's doubt about a video | Accept the video as it is | New set of 2 fix rounds: redo SFX, animation and post-production with the instructions | Drop this and later episodes |
| Voice or sound request with an unknown outcome | Allow that request to be bought again | Run the step again with the instructions, still without buying that request again | Drop this and later episodes |
| Draft with an unknown outcome | Treat it as sent; send nothing | Send it again | Drop this and later episodes |
| Any other failure, with nothing to accept | Run the step again | Run the step again with the instructions | Drop this and later episodes, or the serial or idea if there is no episode yet |
| The design a serial waited for was not made | Write the vision again with an available design | Write it again with the instructions, for example the name of a design | Drop the serial |
| Design text approval | Build the kit from this text | A new text with the instructions | End the design job |
| Design approval | Publish the design | Another design round with the instructions | End the design job |
| Design rounds used up | Accept the text, or the design, as it is | New set of rounds with both instructions | End the design job |
| Failed design step | Run the step again | Run the step again with the instructions | End the design job |
| Failed trend analysis | Run an analysis | Run one with the instructions | Do nothing until the next scheduled one |

When episodes are dropped, earlier approved ones still publish. If no episode is left, the serial is dropped. A dropped serial or episode gets no more work, and a late answer about it changes nothing.

### Faded trends

If a serial has a published episode, it is finished, and the director may shorten it. If not, it is dropped.

## 7. Designs

- The **design library** lists every design and proposed design with a name, description, pictures and status: proposed, being made, ready or archived. A usable folder in `designs/` makes a design ready unless it is archived ([design-library.md](design-library.md), [adr/0019](adr/0019-library-entries-in-the-database-pictures-apart.md)).
- v4, v5 and v6 are copied from the earlier ai-videos project into `DATA_DIR/designs` and adapted, because their instructions stop for approval. The original folder is not changed.
- `content-factory import-design <id>` does the copying: instructions to `designs/<id>/DESIGN.md`, the kit to `designs/<id>/kit/` and the sound library to `sfx/`. It refuses to overwrite a design changed since its import unless forced, and always keeps changed sounds. It does not adapt the instructions.
- A new design starts from a design brief and runs as a separate job: specification, **owner approval of `DESIGN.md`**, kit, demo stills, comparison with references, **owner approval of the design** ([design-job.md](design-job.md)). It is in `designs/` only once approved.
- No role with a shell reads a `DESIGN.md` the owner has not approved: it is written under the influence of web pages. A changed text is approved again. After the approval it can still mislead such a role ([adr/0017](adr/0017-unapproved-designs-live-apart-and-web-and-shell-stay-split.md)).
- The owner edits, uploads pictures for, archives, restores, proposes and builds designs in the UI. The researcher extends the library with proposed designs.
- A serial whose idea has a design job or refers to a proposed design when it starts is tied to it, and its vision is written for that design only, also before the design exists. An idea whose proposed design has no picture waits in the inbox.
- Approving such a vision starts the design job when none is open ([adr/0020](adr/0020-approving-a-vision-may-start-a-design-job.md)).
- At the approval of any vision the owner may choose another design; the vision is then rewritten and asked about again ([adr/0021](adr/0021-a-decision-can-carry-a-chosen-option.md)).
- Once you approve the vision, production waits until the design is approved and then starts by itself. No script or later step runs before that. Telegram tells you once that the wait started.
- If the job ends without a design, you are asked once, after the vision's approval: go on with an available design or drop the serial. The serial never moves to another design without your answer ([adr/0018](adr/0018-a-serial-waits-for-the-design-job-it-is-tied-to.md)).

## 8. Research and feedback

### Trends

Records topics, visuals, stories, hooks, sounds, formats and lengths, caption styles, comment sentiment, posting times and how crowded the trend is. Each entry has evidence, a last-seen date and a stage.

- Every analysis updates the stages. Roles see only rising and peak entries.
- Faded entries are archived so returning trends can be recognised. A trend is recognised by its name, ignoring case, spacing and punctuation, with no fuzzy matching; one that returns leaves the archive with its earlier evidence. See [trends.md](trends.md).
- Sources: web search, news, Google Trends, Reddit and YouTube. Each sits behind an adapter so paid sources can be added.
- The daily collection reads Hacker News (as news), Google Trends and, with a key, YouTube ([collection.md](collection.md)). Reddit is left out: by secondary sources, its API needs explicit approval. YouTube is saved without growth figures, which its terms forbid.

Research runs in the background, inside the backend:

| Job | When | How |
|---|---|---|
| Collection | Every day | Plain Python code saves new data and growth figures. Uses no Claude |
| Analysis | Every 3 days | The researcher runs through `claude -p`, reads the data collected since the last analysis, searches the web, updates trends and writes ideas when it sees an opportunity |

- After the PC was off, each overdue job runs once.
- The scheduled analysis runs even when the plan is low, with a fixed size limit, so production cannot starve it.
- The pipeline worker runs the analysis between two steps ([trend-analysis.md](trend-analysis.md), [adr/0015](adr/0015-analysis-runs-between-steps-and-applies-as-a-whole.md)). It updates the trends and saves ideas to the inbox ([ideas.md](ideas.md)).

### Feedback

- Runs when the owner uploads data, not on a timer.
- Input: TikTok Studio CSV files for each video, uploaded in the UI, and comments the owner pastes in.
- Output: suggestions with evidence. **Accepted** ones become lessons that every role follows.

## 9. UI

The UI reads and writes through the local API ([api.md](api.md)), which refuses other web origins and takes a write only with the owner secret. Its live updates are server-sent events.

- **Board:** serials, episodes, current step, live agent activity, waiting reason
- **Decisions:** everything open, with preview, comment and buttons
- **Inbox:** ideas, including the owner's own
- **Library:** visions, bibles, scripts, videos, sounds
- **Designs:** the design library with its pictures, archived designs apart
- **Memory:** trends, suggestions, lessons. For trends: the active and the archived ones with stage, last-seen date, evidence and the ideas made from each, the state of collection and analysis, and **Run analysis now**. Suggestions and lessons come with feedback
- **Publishing:** calendar and draft status
- **Usage:** Claude plan, ElevenLabs credits, disk
- **Uploads:** CSV files and comments

## 10. Build order

### Milestone 0: measure one episode

One real episode through `claude -p` with a v6 script, voice, animation and render, using minimal scripts and no UI. Record plan usage, credits, render time and quality.

**Decision after it:** whether one video a day fits the owner's plan. If not, the owner chooses fewer videos, a larger plan or paid API use. Later milestones do not start before this.

### Milestone 1: production line

Pipeline, all production roles, Telegram decisions, Postiz drafts, and a UI with board, decisions, inbox and usage.

**Done when** an idea typed into the inbox becomes a 3-episode serial in TikTok drafts, with no owner action beyond the vision approval and genuine escalations, and the run survives a PC restart midway.

### Milestone 2: research

Trends, idea writing, design briefs and the design job.

**Done when** the inbox fills itself for a week, and faded trends stop producing ideas.

### Milestone 3: feedback

CSV upload, suggestions, lessons and YouTube Shorts.

**Done when** an accepted suggestion visibly changes a later script.

## 11. Needed from the owner

- An ElevenLabs API key. ai-videos used a connector, and an unattended service needs its own key.
- A Telegram bot token
- A domain name for the Cloudflare tunnel
- Docker Desktop running, with TikTok connected in Postiz
- Claude Code signed in on the PC

## 12. Risks

| Risk | Response |
|---|---|
| The Claude plan is too small for daily animation work | Milestone 0 measures it first |
| Unattended quality falls short: two first episodes in ai-videos took 8 and 9 versions with owner feedback | Automatic checks, limited rounds, then escalation |
| ElevenLabs credits run out | Cost estimate per script, one retake, sound reuse |
| A platform restricts a video | The content policy is reviewed whenever platform rules or designs change |
| Free sources miss TikTok trends | Adapters allow paid data later |
| PC asleep at publishing time | Send when it wakes; Telegram shows the delay |

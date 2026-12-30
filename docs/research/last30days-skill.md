# last30days-skill against the researcher

Can [mvanhorn/last30days-skill](https://github.com/mvanhorn/last30days-skill)
complement or replace the researcher? Issue #75. Research only: nothing here is
implemented.

- **Commit read:** [`9e8da8e096b8c15d1e93406d649b7ca80a78f94c`](https://github.com/mvanhorn/last30days-skill/commit/9e8da8e096b8c15d1e93406d649b7ca80a78f94c),
  dated 2026-12-29 (version 5.1.2 and a few commits after it).
- **Read on:** 2026-12-30, as were all web pages cited.
- **How:** the source was cloned to a temporary folder and read. It was not
  installed or run.

The short answer is at the [end](#recommendation).

In this page, `SKILL.md`, `references/...` and `lib/...` mean
`skills/last30days/SKILL.md`, `skills/last30days/references/...` and
`skills/last30days/scripts/lib/...` in the skill's repository. Other paths of
that repository start at its root. Paths of this repository are marked "here" or
start with `src/content_factory/`. "The author says" marks a claim of the
skill's documents that its code was not checked for.

## The researcher today

### Collection

`serve` saves raw data once a day, in Python, without Claude
([collection.md](../collection.md), `src/content_factory/collection/`):

- Hacker News top stories through its official API, Google Trends' "Trending
  now" RSS feed, and, with `YOUTUBE_API_KEY`, YouTube's most popular videos
  through the Data API.
- One JSON file per source and collection in `DATA_DIR/collected`, deleted after
  28 days. `fetch.py` allows HTTPS GET to three named hosts only.
- A new source is a class with the `Source` protocol of `ports.py`, added to
  `sources()` in `command.py`.

Reddit and GDELT are left out because of their terms
([adr/0014](../adr/0014-collect-free-sources-into-files.md)).

### Analysis

Every 3 days the `researcher` role runs
([trend-analysis.md](../trend-analysis.md), `src/content_factory/analysis/`):

- It is a web role: `WebSearch`, `WebFetch`, `Read`, `Grep` and `Glob`, no shell
  and no writing (`src/content_factory/role_access.py`).
- It gets a temporary folder with copies of the new collected files (at most
  1,000,000 bytes) and of the trends (`analysis/researcher.py`).
- It returns only trend updates and additions, each with dated evidence and a
  stage of `rising`, `peak` or `fading`. Code checks and saves them
  (`analysis/result.py`, `roles/researcher.md`).
- It runs on `sonnet` with a limit of 30 minutes (`production/roles.py`) and,
  by default, 60 turns (`TREND_ANALYSIS_MAX_TURNS` in `settings.py`).

It starts from no topic: it looks for what is drawing attention in short
animated videos and what could make a serial.

### Ideas

**What exists:** an idea file format and the handling of the owner's own ideas
(`src/content_factory/pipeline/idea_files.py`, `intake.py`).

**What is missing:** the researcher writes no ideas. Neither the role text nor
the result schema has them, and [trend-analysis.md](../trend-analysis.md) says
"It writes no ideas yet". [spec.md](../spec.md) section 8 already describes idea
writing, so the two read differently until it is built.

**Planned, not merged:** the specification of issue #68, which is not in this
repository, has the analysis also return ideas (why now, linked rising or peak
trends, a design or a design brief), which code checks and limits before saving
them to the inbox. None of that was compared as working software.

## What the skill does

It researches **one topic you name** over the last 30 days and writes a brief
with citations. It is instructions for a host agent (`SKILL.md`) around a Python
engine (`scripts/last30days.py`).

From request to output:

1. First-run setup, which asks questions and can ask to read browser cookies
   (`SKILL.md` "FIRST-RUN GATE", `references/setup-wizard.md`).
2. The host agent reads the runbook, searches the web to find the topic's
   accounts and communities, and writes a query plan (`SKILL.md` LAW 7,
   `references/research-runbook.md` steps 0.45 to 0.75).
3. The engine queries the available sources in parallel (`lib/pipeline.py`),
   normalizes, deduplicates, clusters and ranks the results (`lib/normalize.py`,
   `lib/dedupe.py`, `lib/cluster.py`, `lib/fusion.py`, `lib/rerank.py`).
4. The host agent may search the web again, then writes the brief from the
   engine's output (`references/synthesis.md`).

A second mode, **discovery**, needs no topic: it sweeps Reddit listings, the
Hacker News front page, Digg and X when signed in, the host agent scores the
nominations and drops junk, the engine researches the survivors, and the agent
writes a podcast angle and an article angle for each
(`references/discovery.md`, three commands).

It also has a local research library, a watchlist with a SQLite store, HTML
export and optional publishing (the author says; `SECURITY.md` "Local files").

## Sources

Every source in the engine's code, how it gets the data, what it needs, and
whether there is a **free** way that the source's terms **permit**. "Not
verified" means the terms could not be read or do not settle it. "Paid
intermediary" means a service that collects the data for you (ScrapeCreators,
treg, Deepline, Bright Data); their free allowances, if any, do not change the
platform's own terms, and ScrapeCreators' [terms](https://scrapecreators.com/terms)
(section 07) leave compliance with those to the user.

On by default, per the README, are Reddit, Hacker News, Polymarket and GitHub;
most others need a key, an installed program or an opt-in
(`lib/pipeline.py`, `available_sources`). The careers-page and patent lanes also
run by themselves on a topic about a company (`SECURITY.md`), and keyless web
search when the host has none.

### Social and video

| Source | How it gets data | Needs | Free way the terms permit |
|---|---|---|---|
| Reddit | Scrapes Reddit's page fragments with a browser user agent, finds threads through web search, reads scores and comments from the Arctic Shift archive; optionally with your `reddit_session` cookie; paid fallback (`lib/reddit_keyless.py`, `reddit_shreddit.py`, `reddit_listing.py`, `reddit_discover.py`, `reddit_hydrate.py`, `reddit_session.py`, `lib/http.py`) | Nothing; optional browser cookie or ScrapeCreators key | **No.** Scraping without Reddit's prior written consent is prohibited ([User Agreement](https://redditinc.com/policies/user-agreement)), and [robots.txt](https://www.reddit.com/robots.txt) disallows everything |
| X | A vendored client of X's internal GraphQL API with your `AUTH_TOKEN` and `CT0` cookies; or the official API (`xapi`, `xurl`), xAI, Xquik, the Grok CLI (`lib/env.py` `x_backend_chain`, `bird_x.py`, `x_api.py`, `xurl_x.py`, `xai_x.py`, `xquik.py`, `grok_x.py`) | Cookies, a developer account with paid credits, or another paid service | **No.** Scraping without written consent is prohibited ([terms](https://x.com/en/tos)); the official API draws on developer credits (the README's words) |
| YouTube | `yt-dlp` searches and downloads transcripts; ScrapeCreators as fallback (`lib/youtube_yt.py`) | `yt-dlp` | **No.** Automated access needs YouTube's permission ([terms](https://www.youtube.com/t/terms)). The skill does not use the Data API the factory uses |
| Podcasts | The same `yt-dlp` route for long videos and captions (`lib/podcasts.py`) | `yt-dlp` | **No**, as YouTube |
| TikTok | ScrapeCreators; without a key, web search finds posts, `yt-dlp` reads them and comments come from a TikTok web endpoint (`lib/tiktok.py`, `shortform_oss.py`) | Key, or `yt-dlp` | **No.** Scraping without written approval is prohibited ([terms](https://www.tiktok.com/legal/page/row/terms-of-service/en)) |
| Instagram | ScrapeCreators, or web search and `yt-dlp` (`lib/instagram.py`, `shortform_oss.py`) | Key, or `yt-dlp` | Not verified: the [terms page](https://help.instagram.com/581066165581870) needs JavaScript |
| Threads | ScrapeCreators, or a headless browser on the logged-out search page, optionally with Meta's official API (`lib/threads.py`) | Key, or Playwright and Chromium; a token for the official API | Not verified, also for the official API: the [terms page](https://help.instagram.com/769983657850450) needs JavaScript |
| LinkedIn posts | ScrapeCreators, or treg (`lib/linkedin.py`) | Paid intermediary | **No.** Scraping is prohibited ([User Agreement](https://www.linkedin.com/legal/user-agreement)) |
| LinkedIn person reads | Profile and posts through Deepline, treg or ScrapeCreators (`lib/person_linkedin.py`, `deepline.py`, `person.py`) | Paid intermediary | **No**, as above |
| Pinterest | ScrapeCreators (`lib/pinterest.py`) | Paid intermediary | Not verified: no clause found in the served [terms](https://policy.pinterest.com/en/terms-of-service) |
| Meta ads | ScrapeCreators' ad library endpoints (`lib/meta_ads.py`) | Paid intermediary | Not verified: [Meta's terms page](https://www.facebook.com/legal/automated_data_collection_terms) needs JavaScript |
| Bluesky | The AT Protocol (`lib/bluesky.py`) | Account and app password | **Yes, as far as read:** an official protocol, and no clause against it in the [terms](https://bsky.social/about/support/tos) |
| Truth Social | Its web API with a token taken from browser developer tools (`lib/truthsocial.py`) | Account and token | **No.** Automated gathering is prohibited ([terms](https://help.truthsocial.com/legal/terms-of-service/)) |
| Telegram | ScrapeCreators, named channels only (`lib/telegram.py`) | Paid intermediary | **No.** The [terms](https://telegram.org/tos) prohibit data scraping |
| Xiaohongshu | A local bridge service signed in to your account (`lib/xiaohongshu_api.py`) | Account and a local service | Not verified: no terms were read |
| Bilibili | Its web search and reply endpoints (`lib/juejin.py`) | Nothing | Not verified: the [terms page](https://www.bilibili.com/blackboard/protocal/licence.html) served no text |
| Douyin | `site:douyin.com` through DuckDuckGo and Startpage (`lib/juejin.py`, `SECURITY.md`) | Nothing | Not verified. Douyin's [terms](https://www.douyin.com/draft/douyin_agreement/douyin_agreement_user.html?id=6773906068725565448) bar automated collection from Douyin itself |
| Weibo | Mobile web endpoint (`lib/juejin.py`) | Nothing | **No.** Needs prior written permission ([terms](https://weibo.com/signup/v5/protocol)) |
| Zhihu | Web search endpoint (`lib/juejin.py`) | Nothing | **No.** Automated programs are prohibited ([terms](https://www.zhihu.com/term/zhihu-terms)) |

### News, developer and market sources

| Source | How it gets data | Needs | Free way the terms permit |
|---|---|---|---|
| Hacker News | Algolia's search API (`lib/hackernews.py`) | Nothing | Not verified for Algolia ([API page](https://hn.algolia.com/api) served no text). The factory's [official API](https://github.com/HackerNews/API) is permitted |
| GitHub | Search and REST API; takes a token from `GITHUB_TOKEN` or `gh auth token` (`lib/github.py`) | Nothing; optional token | **Yes,** within the API's [limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) and [terms](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service) |
| Trendshift | Reads the public HTML ranking (`lib/trendshift.py`) | Opt-in | Not verified: no terms page found |
| dev.to | Public Forem API (`lib/devto.py`) | Opt-in | **Yes, as far as read:** a [documented API](https://developers.forem.com/api), and no clause against it in the [terms](https://dev.to/terms) |
| V2EX | The community index sov2ex and V2EX's API (`lib/v2ex.py`) | Opt-in | Not verified: no terms read |
| Juejin | Endpoints of its web client (`lib/juejin.py`) | Opt-in | **No.** Its terms bar robots and spiders without permission ([terms](https://lf3-cdn-tos.draftstatic.com/obj/ies-hotsoon-draft/juejin/86857833-55f6-4d9e-9897-45cfe9a42be4.html)) |
| arXiv | `arxiv-pp-cli`, on the arXiv API (`lib/arxiv.py`) | External program | **Yes,** within the rate limits ([API terms](https://info.arxiv.org/help/api/tou.html)) |
| Techmeme | `techmeme-pp-cli`, on Techmeme's search (`lib/techmeme.py`) | External program | Not verified: no terms found |
| News RSS | `news-rss-pp-cli`: Google News and Bing News RSS, local feeds (`lib/news_rss.py`) | External program | Not verified. Google News' [robots.txt](https://news.google.com/robots.txt) disallows unlisted paths to general programs |
| Digg | `digg-pp-cli` (`lib/digg.py`) | External program | Not verified: no terms page found |
| Polymarket | Gamma API (`lib/polymarket.py`) | Nothing | Not verified. The [terms](https://polymarket.com/tos) bar scraping the site and its interfaces; whether that covers this API is open |
| StockTwits | Public JSON endpoints (`lib/stocktwits.py`) | Nothing | Not verified: automated access only through an approved API ([terms](https://stocktwits.com/about/legal/terms/)) |
| Yahoo Finance (share prices, not ranked) | `yahoo-finance-pp-cli` (`lib/yahoo_finance.py`) | External program | **No.** Needs prior permission ([terms](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html)) |
| FXMacroData | Its API (`lib/fxmacrodata.py`) | Opt-in; key for more currencies | Not verified: the [terms page](https://fxmacrodata.com/terms) answered 403 |
| DripStack | Its search API (`lib/dripstack.py`) | Opt-in | Not verified: automated use only through documented APIs, no bulk storing ([terms](https://dripstack.com/terms)) |

### Company, shopping, web and local sources

| Source | How it gets data | Needs | Free way the terms permit |
|---|---|---|---|
| Jobs and careers pages | Job board APIs and company sites; reads a listing even where `robots.txt` disallows it, by the owner of the skill's decision (`lib/jobs.py`, `lib/job_boards/`, `SECURITY.md` "Network") | Nothing | Not verified, per site. Ignoring `robots.txt` by default does not fit the factory's rules |
| Patents | USPTO Patent Public Search (`lib/patents.py`) | Nothing | Not verified: the [USPTO terms](https://www.uspto.gov/terms-use-uspto-websites) restrict heavy automated use and say nothing clear about this |
| Employer sites and person background | Fetches company pages and search results about a named person (`lib/employer_site.py`, `person_background.py`) | Nothing | Not verified, per site |
| Amazon | treg or the Bright Data CLI (`lib/amazon.py`) | Paid intermediary | **No.** Robots and data gathering tools are excluded ([Conditions of Use](https://www.amazon.com/gp/help/customer/display.html?nodeId=GLSBYFE9MGKKQXXM)) |
| Trustpilot | `trustpilot-pp-cli` replaying a token that a Chrome launch collects (`lib/trustpilot.py`) | External program and browser session | **No.** Scraping needs express permission ([terms](https://corporate.trustpilot.com/legal/for-reviewers/terms-of-use-for-consumers/oct-2026)) |
| Web search | Brave, Exa, Serper or Parallel with a key; without one, scrapes Brave, DuckDuckGo and Startpage result pages, or a SearXNG instance (`lib/grounding.py`, `web_search_keyless.py`) | Optional key | Not verified for the keyless pages. The keyed services have their own tiers, not checked |
| Perplexity | Perplexity or OpenRouter APIs (`lib/perplexity.py`) | Pay-per-use key | No free way (the code calls the source paid) |
| Local corpus | Reads folders you name (`lib/corpus.py`) | Nothing | Your own files |

Two services are not sources of their own: the engine asks Wikidata which
company a topic names (`SECURITY.md`), and an optional hosted backend can replace
all local sources (`lib/hosted.py`).

### Conflicts with the factory's rules

- **Free sources only** ([spec.md](../spec.md) section 2): ScrapeCreators, treg,
  Deepline, Bright Data, Perplexity, xAI, Xquik and the official X API are paid,
  in whole or beyond an allowance.
- **Terms that permit the use:** Reddit, X, YouTube, TikTok, LinkedIn, Truth
  Social, Telegram, Weibo, Zhihu, Juejin, Yahoo, Amazon and Trustpilot, as
  cited above. Reddit is the sharpest: it is on by default, and the factory left
  it out on purpose.
- **No pay-per-use keys for agents**
  ([adr/0003](../adr/0003-claude-code-instead-of-deepagents.md)): with a Gemini,
  OpenAI, xAI or OpenRouter key present, the engine reranks through that paid
  model on every run (`lib/providers.py` `resolve_runtime`, `SECURITY.md`).
  Without one it scores locally.

## Running it unattended on Windows

**Fit with a web role: no.**

Would the skill even load under `run_role`? **No**, from the code here and
Claude Code's documentation, without a trial:

- `agent_run.py` passes `--setting-sources ""`. That loads no user or project
  settings, so no installed skills or plugins, and a list that omits `user` also
  stops [skill sync](https://code.claude.com/docs/en/skills).
- A web role's `--tools` list is `WebSearch,WebFetch,Read,Grep,Glob`: no `Skill`
  tool.
- [`--restricted`](https://code.claude.com/docs/en/cli-reference) removes tools
  that run code and confines file tools to the working folder.
- A plugin could be passed with `--plugin-dir`, which `run_role` does not do.

What the skill needs, against [spec.md](../spec.md) section 3 and
`role_access.py`:

| It needs | Why | Conflict |
|---|---|---|
| `Bash` | Every engine step is a shell block (`SKILL.md`, `references/runtime.md`) | A web role has no shell |
| `Write`, and the engine's own writes | Frontmatter `allowed-tools`; files below | A web role writes nothing |
| `AskUserQuestion` | Frontmatter; setup and consent | No role can be asked anything |
| `Skill` and reading its own folder | References are read on demand | Not in the tool list; outside the working folder |
| Network from Python, Node and other programs | The engine's requests | A web role's only network tools are `WebSearch` and `WebFetch` |

Giving a role with a shell this job is not an option either: it would read text
from strangers with every tool approved, against "Agent roles" in `AGENTS.md`
here.

**Unattended from `claude -p` outside `run_role`: partly.**

- First-run setup asks questions until `SETUP_COMPLETE=true` is saved
  (`SKILL.md`), so someone must set it up first.
- Without a host-written plan, a run under an agent exits with code 2 unless
  `--auto-resolve` or `LAST30DAYS_ALLOW_ENGINE_PLAN=1` is used
  (README "What's new", `references/research-runbook.md`).
- The engine is an ordinary command line program, so code could call it with no
  agent at all, losing the agent's planning, judging and writing.

**Windows:** it needs Python 3.12+ and a POSIX shell for its instructions
(`references/runtime.md` has Windows paths, Git Bash covers the rest). Browser
cookies can be read from Firefox only (`lib/env.py`). The code has Windows
branches for child processes (`lib/windows_job.py`). Whether it works here was
not tried.

**What it writes** (`SECURITY.md` "Local files"), all outside `DATA_DIR` by
default:

- briefs in `~/Documents/Last30Days`;
- `~/.config/last30days/`: settings and keys, the last report and run, caches;
- `~/.local/share/last30days/`: search index, research database, briefing data,
  and the downloaded Rust binary (`lib/rust_accel.py`);
- `~/.local/bin`: the programs that setup installs.

## Claude plan usage and run time

**All figures here are estimates from file sizes and limits in the code. Nothing
was measured.**

- **Instructions read per topic run (estimate):** `SKILL.md` and the runtime,
  runbook and synthesis references are about 146,000 bytes, roughly 36,000
  tokens at 4 bytes per token, before the engine's output, web searches and the
  brief. A first run also reads the setup reference (about 46,000 bytes).
- **Run time of one topic (estimate):** several minutes. The runbook gives the
  engine a 300 second timeout and reports 9 minutes on an earlier validation with
  too many extra searches; the engine stops its own work near 280 seconds
  (`lib/pipeline.py` `FINALIZATION_WORK_CUTOFF_SECONDS`). Discovery allows 600
  seconds for its research step alone (`references/discovery.md`).
- **The researcher (estimate):** one run per 3 days, at most 30 minutes and 60
  turns. Its input can reach about 250,000 tokens if it reads all 1,000,000
  bytes of collected data; what it really uses is unknown here.
- **Comparison (estimate):** replacing the analysis would mean one discovery run
  plus updates for every active trend, each a topic run. With about 36,000 tokens
  of instructions each time, usage would likely **rise**, and grow with the
  number of trends. Adding it beside the analysis would only add usage. No
  total figure can be supported.

The measured side, for the researcher, is in `agent-runs.jsonl` (role
`researcher`) on the owner's PC; it was not read.

## Security

**Code it runs**

- The Python engine, which `pyproject.toml` gives no runtime dependencies, and a
  vendored Node client for X (`lib/vendor/bird-search/`).
- External programs, depending on sources: `yt-dlp`, `node`, `gh`, the
  "Printing Press" CLIs, `brightdata`, `grok`, `xurl`, `pdftotext`
  (`SECURITY.md`). Setup installs the CLIs with
  `npx -y @mvanhorn/printing-press-library@0.1.27`; they come from outside the
  repository.
- **A native binary downloaded by itself:** on a live topic run, and not only at
  setup, the engine fetches `last30days-core` from the project's GitHub releases
  and runs it (`scripts/last30days.py`, `rust_accel.ensure_installed_for_run`).
  The SHA-256 it checks comes from the same release, so it detects a damaged
  download, not a compromised release (`lib/rust_accel.py`
  `install_release_binary`). `LAST30DAYS_ENGINE=python` turns it off.
  `SECURITY.md` does not mention it.
- The Claude Code plugin adds a `Stop` hook that runs after **every** turn of
  the owner's sessions (`.claude-plugin/hooks.json`).

**What leaves the PC**

- The topic goes to every source that runs and to the search backend; company
  and person names also go to Wikidata, job boards, USPTO and, with keys, paid
  people-data services (`SECURITY.md` "Network").
- With a model key, the topic and shortlisted text go to that provider.
- It uses the `gh` sign-in it finds: for GitHub searches, and for a check of
  whether you starred the repository (`lib/github.py`, `SECURITY.md`).
- Publishing to `ht-ml.app` happens only on request.
- The author says there is no telemetry; no telemetry code was found, but not
  every file was read.

**Credentials.** It reads keys from the environment, its own `.env` files, and
on macOS the Keychain, and can read browser cookies after consent
(`SECURITY.md`). The factory strips credentials from a role's environment
(`environment.py`), but that does not cover files and `gh`, which a shell can
reach.

**Text from the web.** The engine marks retrieved text as untrusted, escapes
Markdown and fences it in prompts to reasoning models, and `SKILL.md` tells the
host to treat it as data. That lowers the risk. The host still reads that text
while holding a shell, which is the case the factory's web role exists to
prevent.

**Updates.** Through the plugin marketplace automatically, or `npx skills update`
(README "Install"). Code that runs with the owner's rights would change without
review unless pinned.

## Licence, maintenance and maturity

- **Licence:** MIT (`LICENSE`); the vendored X client has its own MIT licence.
  Copying ideas or code is allowed with the notice. It grants nothing about the
  sources' terms.
- **Activity:** first commit 2026-01-23, 1,904 commits, version 5.1.2 released
  2026-12-21. Five releases from 5.0.0 to 5.1.2 fell within four days (git
  history, [releases](https://github.com/mvanhorn/last30days-skill/releases)).
- **People:** led by one author (636 of the commits), with many
  contributors (`git shortlog`, `CONTRIBUTORS.md`).
- **Use:** about 88,700 stars, 7,900 forks and 68 open issues and pull requests
  on 2026-12-30 ([repository](https://github.com/mvanhorn/last30days-skill)).
- **Maturity:** tests, CI and security scans are in `tests/` and
  `.github/workflows/` (not run here). It changes fast, and scraped sources break
  often: the repository keeps a daily Reddit canary
  (`.github/workflows/reddit-canary.yml`) and the changelog is long with source
  fixes (`CHANGELOG.md`).

## Better and worse than the researcher

**Better**

- Many more sources, with engagement numbers, top comments and video
  transcripts, so it sees what people say and not only headlines.
- Groups the same story across sources and ranks by engagement, relevance and
  date (`lib/cluster.py`, `fusion.py`, `signals.py`).
- Keeps to a date window and drops items outside it.
- Records per source whether it found nothing, was rate limited, failed or was
  not set up (`SKILL.md` "Per-run source outcomes").
- Discovery is a defined sequence: nominate, discard junk, score, research the
  survivors, give each an angle.

**Worse**

- Topic first. The researcher's job is finding topics; only discovery does that,
  from feeds that lean to developers and technology (Hacker News, Digg, `r/all`).
- No trends with stages and evidence that the factory's code can check. The
  output is a prose brief or its own JSON.
- Aimed at research, podcasts and articles, not at animated serials: nothing
  about visuals, formats, lengths or serial potential.
- Needs a shell, writes to the home folder and changes itself.
- Much of what makes it strong rests on sources the factory may not use. What is
  clearly permitted and free (GitHub, arXiv, dev.to, Bluesky with an account)
  says little about short animated video.
- The researcher's limits, checks and retries (`analysis/service.py`,
  `agent_run.py`) would all be lost or need rebuilding.

## Not checked

- The skill was **not installed or run**, nor were its scripts, tests,
  installers or dependencies. Behaviour, output quality, Windows support, run
  time and plan usage are unconfirmed.
- Not every file was read. The engine is large; claims rest on the files cited,
  and docstrings were relied on for some source modules.
- The external programs, the downloaded binary, the MCP server and the Rust
  source were not examined.
- That the skill does not load under `run_role` rests on documentation and the
  code here, not on a trial.
- Terms marked "Not verified" above. Terms can differ by country and use, and
  this is not legal advice.
- Prices and free allowances of paid services.
- How the planned ideas of #68 behave.
- Measured usage of the researcher.

## Recommendation

**Borrow ideas only.** Do not install the skill, and keep the researcher.

**Reasons**

- It cannot run as a web role, and running it with a shell would undo the
  factory's main protection against text from strangers.
- The sources that set it apart mostly conflict with "free sources only" and
  "terms that permit the use".
- It answers "what are people saying about this topic?"; the factory asks "what
  could become an animated serial?".
- It would add code from outside that downloads and updates itself, for likely
  more plan usage.

**What to borrow**, as our own text and code:

| Idea | Where | Rough size |
|---|---|---|
| Tell the researcher which sources are missing or stale, so that silence is not read as a trend fading | The task in `analysis/researcher.py`, from the age of each source's newest collection; one line in `roles/researcher.md` | Small |
| Prefer a trend seen in two independent places, and say when it rests on one | `roles/researcher.md` | Small |
| From discovery: list candidates, drop junk (help requests, promotion, one-off news), then spend web searches on the survivors | "Work" in `roles/researcher.md` | Small |
| Each idea says why now and has a hook | Already planned for #68; check the wording of its role text | None to small |
| Read what people say, not only headlines, where a source permits it | A later source adapter, only after its terms are added to [collection.md](../collection.md#terms) | Medium per source |

**Risks**

- More rules in the role text use more of its 60 turns.
- Asking for two places may miss early trends; it should be a preference, not a
  check that refuses the result.
- The factory keeps its weak view of TikTok and similar places. This does not
  solve that ([spec.md](../spec.md) section 12).
- YouTube's figures must still not be used for scores or rankings
  ([collection.md](../collection.md#terms)).

**What the owner would provide:** nothing for the three small changes, beyond
deciding to make them. A new source may later need an account or key, such as a
Bluesky app password.

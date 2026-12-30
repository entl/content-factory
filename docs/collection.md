# Daily collection of trend data

While `serve` runs, it saves raw data from free sources to
`DATA_DIR/collected`. It only collects, using no Claude and spending nothing; the
[trend analysis](trend-analysis.md) reads these files.

`serve --api-only` never collects. It makes no request and deletes nothing.

## What is collected

| Source (folder) | What | Figures | Growth |
|---|---|---|---|
| Hacker News (`hacker-news`), as news | the first 100 top stories | `score`, `comments` | yes |
| Google Trends (`google-trends`) | the "Trending now" RSS feed for the US, with up to 5 news headlines per trend | `traffic_lower_bound` | yes |
| YouTube (`youtube`), with a key | the 50 most popular videos in the US | `views`, `likes`, `comments` | **no** |

- `traffic_lower_bound` is the lower bound of the range Google gives: `1000+`
  becomes 1000. Its change is the change of a lower bound, not of the traffic.
- A story that left the top list of Hacker News is read once more in the next
  collection, so that its growth is known. It is marked `followed`.
- Since July 2025 YouTube's most popular chart shows trending music, movies and
  gaming.
- A figure the source does not give is left out.

User names, descriptions, comments and pictures are not stored.

## When

Each source is collected when it has no saved collection or its newest one is at
least 24 hours old. This comes from the saved files, so it holds across
restarts, and after a pause an overdue source is collected once. A collection
dated in the future does not count.

A source that fails is tried again about an hour later; the others are not
affected. A source whose setting is missing is skipped, and the log says so once
per start of `serve`. The log has one line for each saved collection and each
failure.

The Memory page shows where each source stands
([api.md](api.md#trends-and-research)). A source's last failure, its time and
reason, is kept in memory only. A restart loses it: a source that is due then
shows as not checked yet, never as fine, and is tried soon.

Stopping `serve` interrupts a collection between two requests; nothing is saved
for the interrupted source.

## Where and in which format

One UTF-8 JSON file per source and collection:
`DATA_DIR/collected/<source>/<UTC time>.json`, for example
`collected/google-trends/20300101T120000000000Z.json`.

```json
{
  "version": 1,
  "source": "google-trends",
  "collected_at": "2030-01-01T12:00:00+00:00",
  "attribution": "Google Trends (https://trends.google.com)",
  "items": [
    {
      "id": "made-up fox parade",
      "title": "Made-up fox parade",
      "link": "https://trends.google.com/trending/rss?geo=US",
      "published_at": "2030-01-01T04:00:00-08:00",
      "figures": {"traffic_lower_bound": 2000},
      "growth": {
        "traffic_lower_bound": {
          "previous": 1000,
          "since": "2029-12-31T12:00:00+00:00",
          "change": 1000
        }
      },
      "headlines": [
        {"title": "...", "source": "...", "link": "https://example.com/a"}
      ]
    }
  ]
}
```

- `growth` compares with the previous collection of the same source. A figure
  with nothing to compare with has no growth, which is not zero.
- `link` is null unless it is an `http` or `https` address of at most 2,000
  characters.
- **The text is untrusted.** Strangers wrote it. Control characters are removed
  and a title is cut at 500 characters, but it may still hold instructions aimed
  at an AI. A role that reads these files runs with `reads_web=True` (see
  [AGENTS.md](../AGENTS.md#agent-roles)).

## How long it is kept

Collections older than 28 days are deleted at every check, about once a minute,
also for a source that is skipped, fails or no longer exists. The age comes from
the file name. What an interrupted write left is deleted too. Other files,
folders and whatever a link leads to are left alone.

**Nothing is deleted while `serve` is off or runs with `--api-only`**; it happens
at the next full start.

The daily [backup](backup.md) leaves `collected/` out.

## Requests

Only HTTPS to `hacker-news.firebaseio.com`, `trends.google.com` and
`www.googleapis.com`, one request at a time, with a timeout of 15 seconds, no
redirects and at most 2,000,000 bytes per answer. Links found in the data are
never opened.

| Source | Requests per collection |
|---|---|
| Hacker News | at most 201, at least 0.1 seconds apart |
| Google Trends | 1 |
| YouTube | 1 (1 unit of the daily quota of 10,000) |

## The YouTube key

Optional. Without `YOUTUBE_API_KEY`, nothing is collected from YouTube. Read
the terms below first.

1. In [Google Cloud Console](https://console.cloud.google.com), create a project.
2. Under "APIs & Services", "Library", enable **YouTube Data API v3**.
3. Under "APIs & Services", "Credentials", create an **API key**.
4. Edit the key and, under "API restrictions", restrict it to YouTube Data API
   v3.
5. Set it as `YOUTUBE_API_KEY` in `.env` and start `serve` again.

The key is sent in a request header and is never logged or saved.

## Terms

Checked on 2026-12-29.

| Source | Found | Result |
|---|---|---|
| Hacker News API ([README](https://github.com/HackerNews/API)) | Public, no key, "There is currently no rate limit" | used |
| Google Trends "Trending now" RSS ([help page](https://support.google.com/trends/answer/3076011)) | Offered as an export; `robots.txt` does not disallow the feed. The information may be used under Google's terms, with attribution ([help page](https://support.google.com/trends/answer/4365538)) | used |
| YouTube Data API ([developer policies](https://developers.google.com/youtube/terms/developer-policies), III.E.4) | Free key. Statistics and other public data may be stored for at most 30 days. Using the data "to create new or derived data or metrics" needs a separate approval | used, raw data only |
| Reddit | By secondary sources only, found on 2026-12-29: since November 2025 every API client needs explicit approval, commercial use needs a contract, and, by [one trade article](https://www.cpomagazine.com/digital/reddits-2026-api-changes-what-enterprise-data-and-privacy-teams-need-to-know/), new requests for public API access closed on 2026-10-31. Reddit's own pages were not read. So there is no free access that the factory can simply use | left out |
| GDELT | Its terms could not be found, its API answered 429, and GDELT itself advised using other files instead of its search APIs for now | left out |

About news: Hacker News is the only source that is there for news, and it leans
to technology. The headlines in the Google Trends feed add some general news. A
general news source can be added through the same adapter interface (see
[Adding a source](#adding-a-source)).

About YouTube:

- YouTube's files have **no growth** and no other calculated figure, because of
  the ban on derived data and metrics.
- **The ban also applies to whatever later reads these files.** An analysis must
  not calculate growth, rankings or other metrics from YouTube's figures without
  YouTube's approval.
- The same policy asks each API client to show its users a privacy policy. Its
  text does not settle whether this applies to a tool whose only user is its
  owner. Judge this before adding a key.

## Adding a source

1. Check its terms and add it to the table above.
2. Add one module in `src/content_factory/collection/` with a class that has
   what `ports.Source` asks for: a fixed `name` (also its folder), an
   `attribution`, `shows_growth`, `missing_setting` and `collect`. Call the
   checkpoint before each request and use `fetch.HttpsHost` for requests.
3. Add one entry to `sources()` in `command.py`.

# Publishing: Postiz, the tunnel and the calendar

The factory sends a finished episode to Postiz, and Postiz puts the video in the
TikTok inbox of your account as a draft. The factory never posts publicly: you
publish the draft yourself, in TikTok.

No command runs the pipeline yet, so nothing is sent until one does.

## Postiz

1. Run Postiz as its own documentation says, with Docker, on `localhost:4007`.
2. In the TikTok developer portal, create an app with the Content Posting API.
   Put its key and secret in Postiz as `TIKTOK_CLIENT_ID` and
   `TIKTOK_CLIENT_SECRET`.
3. Set the app's redirect (callback) address to
   `<FRONTEND_URL>/integrations/social/tiktok`, where `FRONTEND_URL` is the
   `https` address of the tunnel below. Set Postiz's `FRONTEND_URL` and
   `NEXT_PUBLIC_BACKEND_URL` to that address.
4. Create your account in Postiz and connect TikTok. Keep exactly one TikTok
   channel enabled.
5. Create an API key in Postiz's settings (Public API).
6. In the factory's `.env` set `POSTIZ_API_KEY`. `POSTIZ_URL` stays the local
   address, `http://localhost:4007`: the factory does not use the tunnel. Plain
   `http` is accepted only for this PC.

| Setting | Meaning |
|---|---|
| `POSTIZ_URL` | Postiz's address, without a path |
| `POSTIZ_API_KEY` | Its API key |
| `PUBLISH_HOUR` | No draft before this hour, this PC's time (0 to 23, default 18) |
| `MAX_UNPUBLISHED_DRAFTS` | Default 5 |

## Cloudflare tunnel

TikTok needs an `https` callback, and Postiz reads its own uploaded media by its
public address. The tunnel gives Postiz that address and nothing else.

Create a named tunnel with `cloudflared` and give it one hostname. In its
configuration list that hostname to Postiz, and a catch-all that answers 404:

```yaml
ingress:
  - hostname: postiz.example.com
    service: http://localhost:4007
  - service: http_status:404
```

Add no other rule. Postgres (the factory's and Postiz's own), Redis, the
factory and every other local service stay unexposed.

## Keeping strangers out

The hostname is on the public internet, so:

1. After your account exists, set `DISABLE_REGISTRATION=true` in Postiz and
   restart it.
2. Put Cloudflare Access on the hostname, with a policy that allows only you.
3. Open the uploads path and nothing else to others: add an Access application
   for `postiz.example.com/uploads/*` with a bypass policy. Postiz fetches the
   video from there without a login, and so would TikTok if it had to fetch
   media. Uploaded files have random names.

## The calendar

- At most one draft a day, not before `PUBLISH_HOUR`. An episode finished later
  in the evening goes the same day.
- After the PC was off, one overdue draft is sent at once. Missed days do not
  add up.
- Nothing is sent while `MAX_UNPUBLISHED_DRAFTS` drafts of the last 24 hours
  are unpublished. Confirm publication in Telegram to free a place.
- Episodes go in order, and the older serial goes first unless it is paused with
  nothing approved to send.

## When the outcome is unknown

Every send is saved before the request goes out. A timeout, a broken
connection, an unclear reply, a stop of the PC in the middle, or a post that
Postiz reports as failed or does not deliver within 10 minutes, is **unknown**.
Such a draft is never sent again by itself, and it counts as that day's draft.
Look in the TikTok inbox and in Postiz, then answer:

| Answer | Effect |
|---|---|
| Approve | It is treated as sent; nothing is sent |
| Request changes (any instructions) | It is sent again, in the next free slot |
| Reject | This episode and the later ones are dropped |

## What you do in TikTok

1. Open the notification in the inbox and publish the draft. TikTok discards a
   draft that is not published in time.
2. Set the AI label and the other disclosures your content policy asks for.
   The factory cannot set them on a draft.
3. Check the caption. Postiz says TikTok drops it from a video sent to the
   inbox, so expect to paste it from the episode's `post.md`.
4. Confirm publication in Telegram.

## Not yet confirmed by a real request

No request has been made to a real Postiz or TikTok. The request shapes come
from Postiz's documentation and source. On the first real draft, check:

- the status code and reply of `POST /api/public/v1/posts` (the documentation
  says 200; any 2xx with one `postId` is accepted);
- that the `postId` of that reply is the `id` of the post in `GET /posts`, and
  that its state becomes `PUBLISHED` once the video is in the inbox;
- how special characters such as `<`, `>` and `&`, and line breaks, come out in
  Postiz;
- whether the caption reaches the TikTok inbox;
- the largest upload that Postiz, and a proxy in front of it, accept.

If a reply differs, the draft is reported as unknown or failed, not sent twice.

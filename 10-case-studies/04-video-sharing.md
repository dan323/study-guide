# Design a Video-Sharing Platform

## Prompt

"Design a service where people can upload videos and other people can watch them."

## Try it first

Give yourself 45 minutes before reading on. Produce:

- The questions you would ask, and the assumptions you would proceed with.
- Numbers for delivery bandwidth, daily storage growth and encoding compute.
- The path of one video from the uploader's disk to a viewer's screen.
- An answer for each of these: the upload drops at 90%, an encoder dies
  halfway, one video suddenly gets millions of viewers, and the view count
  must survive a consumer restart.

## Requirements

| Question to ask | How the answer changes the design |
|---|---|
| On-demand only, or live too? | Live replaces the batch encoding pipeline with a streaming one and makes latency a first-class goal. Assumed: on-demand only. |
| How soon after upload must a video be watchable? | "Seconds" forces progressive encoding and early publishing. Assumed: a low-resolution version within a few minutes for typical videos, full quality later. |
| Maximum length and size? | Multi-hour files make resumable upload and chunked encoding mandatory. Assumed: up to 4 hours and 50 GB. |
| Which devices and networks? | Variable mobile networks require adaptive bitrate. Old devices constrain codecs. Assumed: phones, browsers, TVs, with H.264 as the baseline every client plays. |
| Public, private, paid? | Access control at the CDN edge, not only at the API. Assumed: public and private, no DRM. |
| How exact and how fresh must view counts be? | Money paid per view needs an auditable pipeline. A displayed counter tolerates delay. Assumed: display counts may lag by about a minute, and payout figures are recomputed offline from raw events. |
| One region or worldwide? | Worldwide viewing needs a CDN. Assumed: viewers worldwide, metadata writes in one region. |

Out of scope: recommendations, search, comments, ads, content moderation
(it would be another stage that gates publishing).

## Estimation

All inputs below are assumptions to state aloud.

**Delivery.** 100 million daily viewers, 30 minutes each, 3 Mbps average
delivered bitrate.

```text
Bytes per viewer per day = 1,800 s x 3 Mbit/s = 5,400 Mbit = 675 MB
Total per day            = 675 MB x 100M      = 67.5 PB
Average egress           = 67.5e15 x 8 / 86,400 = 6.25 Tbit/s
Peak (assume 2x)         = 12.5 Tbit/s, about 4.2M concurrent viewers
```

No single origin serves this. A CDN is part of the design from the start,
and its bill is probably the largest line item:

```text
67.5 PB/day x 30 = 2.025e9 GB/month
At an assumed negotiated $0.02/GB: about $40M/month
```

Public list prices are higher than this assumption at low volume. The point
is the sensitivity: **cutting delivered bytes by 10% saves about $4M a
month**, which can justify a lot of encoding compute.

**Uploads.** 500,000 videos a day, 10 minutes each, 8 Mbps source.

```text
One source file = 600 s x 8 Mbit/s = 4,800 Mbit = 600 MB
Sources per day = 600 MB x 500,000 = 300 TB
Ingest          = 300e12 x 8 / 86,400 = 28 Gbit/s average, 83 Gbit/s at 3x peak
```

**Storage.** An encoding ladder of 0.4, 0.8, 1.4, 2.8 and 5.0 Mbps (240p to
1080p) totals 10.4 Mbps of video (audio adds a little), so renditions of one video take
600 x 10.4 / 8 = 780 MB, or 390 TB a day. With sources, 690 TB a day, about
250 PB a year. Object storage prices already include its internal
redundancy, so do not multiply by 3 again. At this size, moving cold data to
cheaper tiers matters.

**Encoding.** Assume the whole H.264 ladder costs 10 core-seconds per second
of source. Real figures vary several-fold with preset, resolution and
hardware, so measure before buying.

```text
Source video per day = 500,000 x 600 s = 3e8 s
Average              = 3e8 x 10 / 86,400 = about 35,000 cores busy
Peak arrival (3x)    = about 104,000 cores' worth of work per second
```

**Views.** At 10 views per viewer per day, 1 billion views a day is about
11,600 view events a second on average and 23,000 at a 2x peak.

## API and data model

```text
POST /uploads                        header Idempotency-Key
     {"filename": "a.mp4", "size_bytes": 600000000, "visibility": "private"}
     rejected if size_bytes is above 50 GB
     -> {"upload_id", "video_id", "part_size"}
POST /uploads/{upload_id}/part-urls  {"part_numbers": [1, 2, 3]}
     -> presigned PUT URLs
GET  /uploads/{upload_id}/parts      -> parts the store already holds
POST /uploads/{upload_id}/complete   {"parts": [{"number": 1, "etag": "abc"}]}
GET  /videos/{video_id}/playback     -> manifest URL plus a short-lived edge token
POST /videos/{video_id}/views        {"session_id": "5f0c", "watched_ms": 31000}
PATCH  /videos/{video_id}            {"visibility": "public"}
DELETE /videos/{video_id}            -> removes the video
```

Every endpoint that takes an `upload_id` or a private `video_id` checks
ownership or permission. Changing or removing any video requires ownership
or an operator role.

```sql
CREATE TABLE videos (
    video_id     uuid PRIMARY KEY,
    owner_id     bigint NOT NULL,
    status       text NOT NULL CHECK (status IN
                 ('uploading', 'processing', 'ready', 'failed', 'removed')),
    visibility   text NOT NULL CHECK (visibility IN ('public', 'private')),
    generation   int NOT NULL DEFAULT 1,  -- bumped on every re-encode
    manifest_key text,
    manifest_generation int NOT NULL DEFAULT 0,  -- what manifest_key points at
    manifest_rank       int NOT NULL DEFAULT 0,  -- 0 none, 1 early, 2 full
    removed_at     timestamptz,
    takedown       boolean NOT NULL DEFAULT false,  -- needs an edge deny rule
    cleanup_due_at timestamptz,  -- removal work still owed from this time
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON videos (cleanup_due_at) WHERE cleanup_due_at IS NOT NULL;

CREATE TABLE uploads (
    upload_id         uuid PRIMARY KEY,
    video_id          uuid NOT NULL REFERENCES videos,
    owner_id          bigint NOT NULL,
    idempotency_key   text NOT NULL,
    request_hash      text NOT NULL,
    object_key        text NOT NULL,
    size_bytes        bigint NOT NULL  -- declared by the client
                      CHECK (size_bytes BETWEEN 1 AND 50000000000),
    storage_upload_id text,
    part_size         bigint NOT NULL,
    parts             jsonb,           -- the client's part numbers and ETags
    state             text NOT NULL CHECK (state IN
                      ('initiating', 'open', 'completing', 'completed', 'aborted')),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    UNIQUE (owner_id, idempotency_key),
    CHECK (state <> 'completing' OR parts IS NOT NULL)
);

CREATE TABLE transcode_tasks (
    video_id    uuid NOT NULL REFERENCES videos,
    generation  int NOT NULL,
    rendition   text NOT NULL,   -- '360p', '720p', 'audio', 'split', 'package'
    chunk_no    int NOT NULL,
    state       text NOT NULL CHECK (state IN
                ('blocked', 'pending', 'leased', 'done', 'failed', 'skipped')),
    priority    int NOT NULL,   -- 100 high tier, 10 normal tier
    pending_since timestamptz,  -- set when the task becomes pending
    lease_token uuid,          -- new random value on every claim
    lease_until timestamptz,
    attempts    int NOT NULL DEFAULT 0,
    output_key  text,
    PRIMARY KEY (video_id, generation, rendition, chunk_no),
    CHECK (state <> 'pending' OR pending_since IS NOT NULL)
);
CREATE INDEX ON transcode_tasks (priority DESC, pending_since)
    WHERE state = 'pending';
CREATE INDEX ON transcode_tasks (lease_until) WHERE state = 'leased';

CREATE TABLE outbox (
    event_id     uuid PRIMARY KEY,
    event_type   text NOT NULL,
    payload      jsonb NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz
);
CREATE INDEX ON outbox (created_at) WHERE published_at IS NULL;

CREATE TABLE view_counts (
    video_id     uuid NOT NULL,
    window_start timestamptz NOT NULL,
    partition_id int NOT NULL,   -- event log partition that produced the row
    views        bigint NOT NULL,
    PRIMARY KEY (video_id, window_start, partition_id)
);

CREATE TABLE view_counts_hourly (   -- old windows, rolled up
    video_id   uuid NOT NULL,
    hour_start timestamptz NOT NULL,
    views      bigint NOT NULL,
    PRIMARY KEY (video_id, hour_start)
);
```

Video bytes never go in the database. They live in object storage under keys
that include `video_id` and `generation`.

## Baseline design

<a id="fig-cs-video-baseline"></a>
**Figure 10.4.1: baseline with one application server, one worker and direct file download**

```mermaid
flowchart LR
    U["Uploader"] -->|"one HTTP request"| App["Application server"]
    App --> Disk["Server disk"]
    App --> DB["Database"]
    Disk --> W["Single encoder<br/>(one MP4 output)"]
    W --> Disk
    V["Viewer"] -->|"download MP4"| App
```

The server receives the file, writes it to disk, a background job produces
one MP4, and viewers download it with HTTP range requests. For an internal
tool with a few hundred users this is a reasonable design. Say so, then
break it.

## Stress it

### Round 1: uploads fail and the application server is a pipe

A 600 MB source on a 10 Mbps uplink takes 4,800 / 10 = 480 seconds. One
dropped connection at minute 7 restarts from zero. At peak, proxying uploads
also pushes 83 Gbit/s through application servers, and each deploy kills the
uploads in flight.

**Fix:** the client uploads parts directly to object storage using presigned
URLs (multipart upload). The application server handles only control calls.
In S3, parts are 5 MiB to 5 GiB (the last may be smaller) with at most
10,000 per upload, so choose `part_size` as the larger of 8 MiB and
`size / 10,000` rounded up. A 600 MB file is 72 parts of 8 MiB. To resume,
the client asks which parts exist and sends only the missing ones. It also
keeps its own list of part numbers and ETags, because S3 says not to build
the completion request from a part listing. A part whose ETag the client has
lost is uploaded again.

The size limit has to hold before the bytes arrive, because stored parts are
billed. `POST /uploads` rejects a `size_bytes` above 50 GB. `part-urls` signs
URLs only while the upload is `open`, only for part numbers 1 to
ceil(`size_bytes` / `part_size`), and with each part's exact `Content-Length`
in the signature (`part_size`, or the remainder for the last). A request must
send signed headers as signed, but test that your storage also rejects a body
of another length, and do not let the limit rest on it alone. Without it, a
client could put up to 5 GiB into each of those part numbers. So a job also
lists the parts of `open` uploads, adds up their sizes and, if the total
exceeds `size_bytes`, moves the upload to `aborted`, only if it is still
`open`, and aborts it in storage. If that call fails, the lifecycle rule for
incomplete uploads removes the parts later. A client can complete an upload
before the job sees it, so the size check after completion also deletes an
oversized object. Uploading a part number again replaces that part. This bounds one upload. A
per-owner quota has to bound how many uploads one account opens.

<a id="fig-cs-video-resumable-upload"></a>
**Figure 10.4.2: resumable multipart upload with a recoverable completion state**

```mermaid
sequenceDiagram
    participant C as Client
    participant API as Upload API
    participant DB as Database
    participant S as Object storage

    C->>API: POST /uploads (Idempotency-Key)
    API->>DB: insert upload, state initiating, unique key
    API->>S: create multipart upload
    API->>DB: save storage id, state open
    API-->>C: upload_id, part_size
    C->>API: request part URLs
    API-->>C: presigned URLs
    C->>S: PUT parts in parallel, retry failed parts
    C->>API: complete (part list)
    API->>DB: state open to completing, save part list
    API->>S: complete multipart upload
    API->>DB: one transaction, completed + processing + outbox row
    API-->>C: accepted
```

The order matters at both ends:

- **Initiation.** `INSERT ... ON CONFLICT (owner_id, idempotency_key) DO
  NOTHING` claims the key atomically in state `initiating`, in the same
  transaction that inserts the `videos` row first. If the upload insert does
  nothing, roll back, which discards that `videos` row, and read the
  existing upload. A different `request_hash` is rejected. If the row is still
  `initiating`, the retry creates a storage upload and saves it with
  `UPDATE uploads SET storage_upload_id = $2, state = 'open' WHERE
  upload_id = $1 AND state = 'initiating'`. A caller that updates zero rows
  aborts its own storage upload.
- **Completion.** `completing` is a pending state, not a done marker. The
  same update that enters it saves the part list: `SET state = 'completing',
  parts = $2 ... WHERE upload_id = $1 AND state = 'open'`. A reconciler picks
  up rows stuck there, checks whether the object exists, and either runs the
  final transaction or retries the storage call with the saved list. The
  final transaction is conditional on `state = 'completing'`, so two
  finishers produce one outbox row. It locks the `videos` row first, as
  removal does, so the two cannot deadlock. It moves the video to
  `processing` only from `uploading`, so it cannot revive a removed video.
- **Rejected completion.** Not every storage error is worth retrying. If
  storage rejects the list (`InvalidPart`, `InvalidPartOrder`,
  `EntityTooSmall`), return the row to `open`, conditional on `completing`
  and the same saved list, and tell the client to fix its parts. If storage
  no longer knows the upload (`NoSuchUpload`), check for the object again,
  because another finisher may have just completed it. If there is none,
  mark the upload `aborted`.

The outbox pattern (section 02
chapter 5) gets the "start encoding" event out without a dual write. It can
be delivered more than once. The consumer locks the `videos` row, ignores an
event for a video that has failed, been removed or already published that
generation in full, and otherwise inserts tasks under their primary key with
`ON CONFLICT DO NOTHING`.

**Cost:** more client logic, CORS and URL-expiry handling, and abandoned
parts that are billed until removed. Add a lifecycle rule that aborts
incomplete multipart uploads after a few days, and tell a client resuming
later than that to start again. Uploaded files are untrusted: after
completion, check the object's size against `uploads.size_bytes` again as a
backstop and check its type, fail the video on a mismatch (cancelling any
tasks it already has, as described in the deep dive), and run decoders in a
sandbox. The transaction that fails it for a mismatch also sets `removed_at`
and `cleanup_due_at`, so the removal worker (deep dive) deletes the stored
object and retries until it succeeds.

### Round 2: encoding falls behind

With one worker, a queue forms at once. Even with a fleet, one machine per
video is slow for long files: a 2-hour video at 10 core-seconds per second
on 32 cores takes 7,200 x 10 / 32 = 2,250 s, about 38 minutes, assuming the
encoder uses all cores well (it usually does not).

**Fix:** split the source into chunks at keyframe boundaries (about one
minute each), encode each (rendition, chunk) pair as an independent task,
then package. A 2-hour video becomes 120 chunks per rendition. A failure
loses one chunk, not an hour. Audio is encoded as one separate track, which
avoids audible gaps at chunk joins.

<a id="fig-cs-video-transcode-dag"></a>
**Figure 10.4.3: transcoding graph from source to published manifest**

```mermaid
flowchart TD
    Src["Source object"] --> Split["split and probe"]
    Split --> Low["360p tasks<br/>(high tier)"]
    Split --> High["240p, 480p, 720p, 1080p tasks<br/>(normal tier)"]
    Split --> Aud["audio task<br/>(high tier)"]
    Low --> P1["package and publish<br/>early manifest (high tier)"]
    Aud --> P1
    High --> P2["package and publish<br/>full manifest"]
    P1 --> P2
```

A fleet of 50,000 cores covers the 35,000-core average but not the peak of
104,000. During a 4-hour peak the backlog grows by
(104,000 - 50,000) x 14,400 = 7.8e8 core-seconds. If off-peak arrivals are
about 20,000 cores' worth, the spare 30,000 cores drain it in about 7 hours.
That is unacceptable for a creator waiting to publish, but acceptable for
1080p. So schedule in two tiers. Everything the early manifest needs (split,
360p, audio and early packaging) goes in the high tier, as does the short
full packaging task. The other renditions are normal. Assume 360p costs 1
core-second per source second, which is about 10,400 cores at peak. Split,
audio and packaging add some more (measure it), and the tier still fits well
inside 50,000. The early publish becomes possible without buying peak
capacity.

The delay is still chunk time plus queueing plus packaging. Autoscale on the
age of the oldest pending task, not on CPU
(section 05 chapter 10).
Preemptible instances suit this work because tasks are short and repeatable.

**Cost:** a task graph with its own state, more small objects, and encoder
settings that must force aligned keyframes and consistent quality across
chunks. Very short videos should skip splitting. Strict tiers can starve the
normal one if the high tier ever fills the fleet, so watch the oldest pending
age in each tier. Within a tier, take the task that has been pending longest,
so no rendition is passed over for ever. Do not raise old normal tasks into
the high tier: an hours-old 1080p backlog would then delay every new upload.

### Round 3: 12.5 Tbit/s of delivery, on bad networks

Serving from origin is impossible, and a single 5 Mbps MP4 stalls on a
2 Mbps connection while wasting bytes on a viewer who leaves after 20
seconds.

**Fix, part one: adaptive bitrate.** Package each rendition into short
segments (4 seconds here, with a keyframe at the start of each, aligned
across renditions). The player reads a master playlist, then picks a
rendition per segment from its measured throughput and buffer level. This
is HLS. DASH works the same way.

```text
#EXTM3U
#EXT-X-INDEPENDENT-SEGMENTS
#EXT-X-STREAM-INF:BANDWIDTH=1000000,RESOLUTION=640x360,CODECS="avc1.4d401e,mp4a.40.2"
360p/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=3400000,RESOLUTION=1280x720,CODECS="avc1.4d401f,mp4a.40.2"
720p/index.m3u8
```

This is a shortened example with audio muxed into each variant. With the
single audio track from round 2, declare it with `EXT-X-MEDIA` and reference
it from each variant.

**Fix, part two: CDN with immutable URLs** and request collapsing. Segment
keys contain `video_id/generation/package_attempt/rendition/segment`, where
`package_attempt` is the packaging task's `chunk_no` and `lease_token`. Two
attempts never write the same key, so keys never change and can be cached for
a long time. The playlists sit under the same prefix. The price is that 360p
and audio segments are stored twice, once by each packaging task, until
cleanup. After the full publish, delete the per-chunk encoder outputs. A day
later (longer than the longest video, for players still on the early
manifest), delete the early package's prefix and those of failed or stale
attempts. The storage estimate counts only what remains. A re-encode writes
a new generation. No purge is needed for updates (see
section 04 chapter 6).

At peak, 4.2M viewers fetching a 4-second segment each make about 1M
video segment requests a second, and separate audio segments add about as
many again. What the origin sees depends on the **byte hit
ratio**:

```text
95% hit ratio: 12.5 Tbit/s x 0.05 = 625 Gbit/s to origin
99% hit ratio: 12.5 Tbit/s x 0.01 = 125 Gbit/s to origin
```

Going from 95% to 99% cuts origin load five times. A mid-tier cache (an
origin shield) lets many edge locations share one upstream fetch.

<a id="fig-cs-video-delivery"></a>
**Figure 10.4.4: playback path through edge cache, shield and object storage**

```mermaid
flowchart LR
    P["Player"] -->|"playback request"| API["Playback API"]
    API -->|"manifest URL and token"| P
    P -->|"playlists and segments"| E["CDN edge"]
    E -->|"miss"| Sh["Origin shield"]
    Sh -->|"miss"| S["Object storage<br/>(private)"]
```

**Cost:** many times more objects and requests, a player that needs tuning,
and longer segments versus shorter is a real trade: shorter adapts faster
and starts sooner but means more requests and worse compression.

### Round 4: the view counter

`UPDATE videos SET views = views + 1` for 23,000 events a second is
survivable only if evenly spread. It is not: assume one popular video gets
20,000 of them, all queuing on one row lock.

**Fix:** accept events into a durable log, aggregate in a stream processor,
and write windowed counts. Partition the log by `session_id`, not
`video_id`, so a hot video spreads over all partitions and duplicates of one
session still meet in the same partition
(section 01 chapter 8).

<a id="fig-cs-video-view-counting"></a>
**Figure 10.4.5: view events aggregated per partition and summed on read**

```mermaid
flowchart LR
    P["Players"] --> I["Ingest API"]
    I --> L["Event log<br/>(partitioned by session)"]
    L --> A["Stream processor<br/>(dedup, window counts)"]
    A --> T["view_counts table"]
    T --> C["Cached total per video"]
    L --> Raw["Raw event archive"]
    Raw --> B["Offline recount<br/>(payouts, fraud)"]
```

**Cost:** counts lag, a new moving part, and a number that can differ from
the offline recount. Publish which one is authoritative for money.

## Deep dive

### Publishing correctly when every worker can retry

Workers crash, stall and come back. A worker claims a task with a lease:

```sql
UPDATE transcode_tasks t
SET state = 'leased', lease_token = gen_random_uuid(),
    lease_until = now() + interval '5 minutes', attempts = t.attempts + 1
WHERE (t.video_id, t.generation, t.rendition, t.chunk_no) = (
    SELECT video_id, generation, rendition, chunk_no
    FROM transcode_tasks
    WHERE state = 'pending'
    ORDER BY priority DESC, pending_since
    FOR UPDATE SKIP LOCKED
    LIMIT 1
)
RETURNING t.*;
```

`SKIP LOCKED` lets many workers claim without waiting on each other, and the
partial index on pending tasks spares each claim a scan and sort of the whole
table. That matters: 500,000 videos x 10 chunks x 5 renditions is 25 million
new rows a day and about 300 claims a second. Move the rows of long-finished
videos to an archive. The worker writes output to a key that includes its
`lease_token`, **then** records success:

```sql
UPDATE transcode_tasks
SET state = 'done', output_key = $6
WHERE video_id = $1 AND generation = $2 AND rendition = $3 AND chunk_no = $4
  AND state = 'leased' AND lease_token = $5;
```

- A stale worker whose lease was taken over updates zero rows. Its output is
  an orphan object and cannot overwrite the winner's file.
- The token is random rather than a counter. A failover to an asynchronous
  replica can lose a claim, and a counter would then issue the same value
  again, giving two workers the same output key and letting the stale one pass
  the check.
- A crash between upload and update leaves the task `leased`. After it
  expires, a sweeper returns it to `pending` (only if it is still `leased`),
  keeping `pending_since`, so it runs again soon. Work can be done twice, and
  one result is recorded.
- Long tasks extend the lease with a heartbeat conditional on
  `state = 'leased'` and the token.
- A task that keeps crashing the decoder is a poison message
  (section 02 chapter 4).
  When its fifth lease expires, the sweeper marks it `failed` instead and
  keeps the input for inspection.
- A failed 240p, 480p, 720p or 1080p chunk drops that rendition: all its
  tasks become `skipped`, the unblock check below runs again, and the master
  playlist leaves it out. A failed split, audio, 360p or packaging task fails
  the video if nothing is published yet. Otherwise the published manifest
  stays. Either way that generation can no longer finish, so the transaction
  that records the failure locks the `videos` row first and also marks the
  generation's `blocked`, `pending` and `leased` tasks `failed`. No more of
  them are claimed. A worker already running one stops when its heartbeat
  updates zero rows, and its result is rejected.

The first task is `split`. Once it knows the chunk count, it inserts the rest
in the same token-conditional transaction that marks it `done`. Every
transaction that inserts tasks (the outbox consumer, split and a re-encode)
starts with `SELECT status FROM videos WHERE video_id = $1 FOR UPDATE` and
inserts nothing for a removed or failed video. Removal takes the same lock,
so it either sees the new tasks or prevents them. The two
`package` tasks are chunk 0 (early) and chunk 1 (full). Downstream tasks
start `blocked`. After finishing, a transaction locks the `videos` row, checks
whether every input of the next stage is `done` or `skipped`, and moves that
stage to `pending`, setting `pending_since`. The lock matters: without it, the
last two chunks can each see the other as unfinished and nobody unblocks
packaging. The update is conditional on `state = 'blocked'`, and a periodic
sweeper covers a worker that dies between the two transactions. Every
transaction that takes both locks takes the `videos` row first.

Publishing needs the same fence. A packager uploads all segments, then the
media playlists, then the master playlist, all under its own attempt prefix.
A CDN can cache a 404, so never hand out a URL before the object exists. Only
then does one transaction record success and switch the manifest:

```sql
BEGIN;
SELECT 1 FROM videos WHERE video_id = $1 FOR UPDATE;

UPDATE transcode_tasks
SET state = 'done', output_key = $5
WHERE video_id = $1 AND generation = $2 AND rendition = 'package'
  AND chunk_no = $3 AND state = 'leased' AND lease_token = $4;
-- zero rows: ROLLBACK, this attempt is stale

UPDATE videos
SET manifest_key = $5, manifest_generation = $2, manifest_rank = $6,
    status = 'ready'
WHERE video_id = $1 AND generation = $2
  AND status IN ('processing', 'ready')
  AND (manifest_generation, manifest_rank) < ($2, $6);
COMMIT;
```

`$6` is 1 for the early package and 2 for the full one, so an early manifest
never replaces a full one of the same generation. A re-encode of a published
video creates no early package task, so viewers keep the old full manifest
until the new full one is ready.

### View counting that survives restarts

Define a view first: for example, 30 seconds watched (or the whole video if
shorter), once per session per video. That is a product rule, and a client
reporting `watched_ms` can lie, so rate-limit and check plausibility
server-side.

- The client can retry and the log can redeliver. The processor deduplicates
  on (`video_id`, `session_id`) with a bounded retention, say 24 hours. A
  duplicate arriving later counts again. That limit is part of the
  definition.
- Windows are assigned from the log's append timestamp, so replaying the log
  assigns the same window.
- The processor checkpoints dedup state, window counts and input offsets
  together. After a crash it restores the checkpoint and reprocesses.
- The sink **sets** the value rather than adding to it:
  `INSERT ... ON CONFLICT (video_id, window_start, partition_id) DO UPDATE
  SET views = EXCLUDED.views`. Replaying a window rewrites the row instead
  of doubling it. During a replay a row can briefly go backwards, and an old
  processor that is still alive must be fenced off.
- Changing the partition count moves sessions between partitions, which
  breaks both dedup and the row key. Over-provision partitions up front, or
  cut over to a new topic at a window boundary.

The displayed total is the sum over both count tables, read in one statement
and cached for a few seconds. A job moves old rows into `view_counts_hourly`,
deleting them and adding their sum in one transaction. It must only touch
windows that no replay can write again: older than the oldest checkpoint you
would restore, in every partition, so a lagging processor delays the rollup.
Otherwise a replay reinserts a deleted row and those views count twice. To
recount from further back, build into fresh tables. For unique viewers, Redis
HyperLogLog gives an estimate in small fixed memory
(section 03 chapter 7). It is not
suitable for payouts.

### Where to spend encoding compute

A newer codec (AV1 for example) lowers bitrate at higher encoding cost.
Assume 30% fewer bytes, 10 times the H.264 encoding cost, $0.02 per
core-hour, and an average view of 3 minutes (30 minutes / 10 views).

```text
Extra encode, 10-min video = 600 s x 100 = 60,000 core-s = 16.7 core-h = $0.33
Bytes per view             = 180 s x 3 Mbit/s / 8 = 67.5 MB
Saving per view            = 30% x 67.5 MB x $0.02/GB = $0.0004
Break-even                 = 0.33 / 0.0004 = about 800 views
```

If only 60% of viewers can decode it, break-even is about 1,400 views
(ignoring the extra storage). So encode H.264 for everything, and re-encode
with the better codec only when a video passes a view threshold. The new
generation's master playlist must list both codecs, each variant with its
`CODECS` string, or viewers who cannot decode the new one lose playback. It
can point at the existing H.264 and audio playlists, which must then be
kept. Encode the new variants with the same segment boundaries. This rests
on views being heavily skewed toward a small share of videos, which you
should confirm from data. The same skew argues for moving old, unwatched
sources and top renditions to colder storage.

### Cache behavior for private and removed videos

The playback API checks permission and returns a short-lived signed cookie
or URL scoped to the video's path prefix. Public videos get one too. The edge
validates it on every request, including cache hits, and the token is kept
**out of the cache key**, otherwise each viewer gets a private cache entry and
the hit ratio collapses
(section 06 chapter 5). Object storage
accepts reads only from the CDN.

Changing a video from public to private needs no purge: the API stops issuing
tokens to people without permission, and cached segments are useless without
one. Access ends when the last token expires, plus the time any cached
permission data stays stale. Players of long videos renew the token while the
permission holds. At 4.2M concurrent viewers and a 5-minute lifetime that is
about 14,000 renewals a second. Token-free public URLs would avoid this, but
then every switch to private needs an edge deny rule that stays in place.

Removing a video takes several calls to storage and the CDN, and a crash
between them must not leave the video stored or cached. So the removal records
that the work is owed, in the same transaction:

```sql
BEGIN;
SELECT 1 FROM videos WHERE video_id = $1 FOR UPDATE;

UPDATE videos
SET status = 'removed', removed_at = COALESCE(removed_at, now()),
    takedown = takedown OR $2, cleanup_due_at = now()
WHERE video_id = $1;

UPDATE transcode_tasks SET state = 'failed'
WHERE video_id = $1 AND state IN ('blocked', 'pending', 'leased');

UPDATE uploads SET state = 'aborted', updated_at = now()
WHERE video_id = $1 AND state IN ('initiating', 'open', 'completing');
COMMIT;
```

Workers can no longer record results, `complete` is rejected, and the API
stops issuing tokens. A removal worker polls every few seconds for rows
whose `cleanup_due_at` has passed and runs these steps:

1. Abort the multipart upload in storage, if one was saved and still exists.
2. If waiting for tokens to expire is not acceptable (`takedown`, a legal
   request), add an edge deny rule for the video's prefix.
3. Delete the objects, including the source, **then** purge the shield, then
   the edge. Purging first would let the next miss fetch the object again and
   cache it with a long TTL.

Every step is safe to repeat. A pass counts only if every call succeeded.
Otherwise the row stays due and is retried, so alert on rows that stay overdue.
One pass is not enough: a stalled worker can still upload an orphan, a
completion call already in flight can still create the source, and a fetch in
flight during a purge can leave a cached copy. So a pass that starts less than
a day after `removed_at` schedules another for that time, and a later pass
clears `cleanup_due_at`:

```sql
-- $2: the takedown value this pass read; $3: it started a day or more
-- after removed_at
UPDATE videos
SET cleanup_due_at = CASE WHEN $3 THEN NULL
                          ELSE removed_at + interval '1 day' END
WHERE video_id = $1 AND takedown = $2;
```

The `takedown` condition keeps a pass from cancelling a takedown that arrived
while it ran. An orphan written after the last pass stays in storage,
unreachable without a token. Finding such objects takes a periodic audit of
keys against removed videos.

Access ends within a bounded window, not instantly. Bytes already on a
viewer's device cannot be recalled.

Object storage records neither visibility nor removal, so a failover must
not lose those writes. Commit removals and visibility changes to a
synchronous standby (in PostgreSQL, `synchronous_commit` can be set per
transaction), report success only after it confirms, and fail over only to
that standby. The removal transaction carries the cleanup state, so it
survives the failover too. The cost is that these requests stall while the
standby is unavailable.

## Failure modes

| What fails | Effect | Handling |
|---|---|---|
| Upload API | New and completing uploads stall, part PUTs with issued URLs continue | Stateless replicas, client retries with backoff and jitter (section 05 chapter 7) |
| Playback API | No new or renewed tokens, so playback stops as tokens expire | Stateless replicas in several zones, and players renew well before expiry |
| Metadata database | No uploads, task claims or new playback tokens | Replica with failover, short metadata cache for public playback. An asynchronous replica can lose recent writes on failover. Reconcile uploads and manifests against object storage. Removals and visibility changes need a synchronous standby |
| Outbox relay | Videos sit in `processing` | Alert on the age (`created_at`) of the oldest unpublished row. It resumes where it left off |
| Encoder | Task lease expires | The sweeper returns it to `pending` and another worker retries |
| Object storage in one region | Cache misses fail, cached content still plays | Cross-region replication for popular content if the availability target needs it |
| CDN edge or region | Viewers in that area rerouted, more origin misses | Shield and collapsing limit the surge. A second CDN is the answer to a provider-wide outage |
| Newly popular video | Many simultaneous misses on the same segments | Request collapsing and shield (section 05 chapter 4 on thundering herds) |
| Stream processor | View counts freeze | Restore checkpoint and catch up, provided log retention exceeds the outage |
| Event log unavailable | View events cannot be accepted | Client buffers briefly. Playback must not depend on it, and some views may be lost |

## Rejected options

| Option | Why not here | What would make it right |
|---|---|---|
| Video blobs in the database | Cost, backup size, no CDN-friendly delivery | Tiny clips at tiny scale with a need for one backup unit |
| Proxying uploads through application servers | 83 Gbit/s at peak and fragile long requests | Small files, or bytes that must be inspected inline |
| Progressive MP4 download | No adaptation to bandwidth | Short clips on reliable networks |
| Encoding renditions on demand at first view | Start-up delay and a compute spike exactly when popular | A very large catalog that is almost never watched |
| Running your own edge network | Large fixed cost and operational burden | Traffic large enough that the CDN bill exceeds the cost of building, which 2 EB a month may well be |
| A synchronous counter increment per view | Hot-row contention, duplicates on retry | Low traffic, approximate counts acceptable |
| Peer-to-peer delivery | Unpredictable quality, mobile upload and privacy costs | Very large simultaneous audiences on good networks |

## Common Interview Questions

- Why upload directly to object storage, and how does a client resume after
  losing 90% of an upload?
- An encoder stalls, loses its lease and then wakes up. What stops it from
  overwriting segments or rolling the manifest back?
- How can a video be watchable in a few minutes when the fleet is smaller
  than the peak encoding load?
- What goes into the CDN cache key, and how does a private or removed video
  stop being served?
- How does the view count stay correct when the stream processor restarts and
  replays the log?

## Staff-level Follow-ups

- **Live streaming.** Segments are produced as the stream arrives, playlists
  change constantly and need very short TTLs, and encoding must keep up with
  real time. Low-latency variants use partial segments.
- **Watchable within seconds of upload.** Start encoding the first chunks
  while later parts are still uploading. This depends on the container
  layout: an MP4 with its index at the end cannot be decoded early.
- **Paid content.** Add DRM with a license service. Signed URLs control who
  can fetch, not what they do with the bytes.
- **Exact view counts for payments.** Reconcile from the raw archive with
  stronger fraud filtering, close each period after a stated lateness limit,
  and record adjustments afterward.
- **Data residency.** Keep sources and renditions in region, which conflicts
  with a global cache and needs per-video distribution rules.
- **Cost must fall by half.** Trim the ladder for rarely watched videos,
  tune bitrate per title, cap default resolution on small screens, raise hit
  ratio, and negotiate or move delivery.

## Common Mistakes

- Sending upload bytes through the application server and having no resume.
- Treating "upload complete" as "video ready".
- Marking a task or upload done before the output durably exists.
- One encoding job per video, so one crash repeats hours of work.
- Saying "add a CDN" without cache keys, immutable URLs, hit ratio or cost.
- Putting a per-user token in the cache key.
- Partitioning view events by `video_id` and creating a hot partition.
- Promising exact view counts from a pipeline with retries and bounded
  deduplication.

## Red Flags

- Workers overwrite a shared output key, or set the manifest without checking
  that their lease is still current.
- Priorities with unbounded aging, so an old backlog delays new uploads.
- Purging the CDN while the origin still serves the object.
- Deleting fine-grained view rows that a replay can still write again.

## Key Takeaways

- Delivery dominates: estimate egress and its cost first, then let it drive
  codec, ladder and caching decisions.
- Keep video bytes off your application servers in both directions.
- Make encoding a graph of small retryable tasks with leases, and publish
  only after every referenced object exists, in a transaction fenced by the
  lease token.
- Immutable, versioned segment URLs turn cache invalidation into a problem
  you only face for removals. Edge tokens on every video handle changes of
  visibility.
- A view count is a defined, approximate, delayed aggregate. State the
  definition and the authoritative source.

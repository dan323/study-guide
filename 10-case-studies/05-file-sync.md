# Design a Cloud File Storage and Sync Platform

## Prompt

"Design a service that keeps a user's files in the cloud and in sync across all their devices."

## Try it first

Spend 45 minutes (section 05 chapter 1) before reading on. Work out:

- What is uploaded when one byte changes in a 1 GB file?
- How does a device that was offline for a week learn what changed?
- Two devices edit the same file offline. What does each user see afterwards?
- When is it safe to delete stored bytes, given that uploads are running at the same time?
- If two users store the same file, do you keep one copy? What does that reveal?

## Requirements

| Question to ask | How the answer changes the design | Assumed here |
|---|---|---|
| Sync files, or co-edit documents live? | Live co-editing needs operation merging (OT or CRDTs), a different system | Sync whole files, no merging |
| Shared folders? | Permissions and ordering become per folder, not per user | Yes |
| Largest file? | Large files force chunked, resumable transfer | 50 GB |
| Version history and trash? | Decides what garbage collection may delete | 30 days |
| Offline edits? | Conflicts become a normal case | Yes |
| May the provider read file contents? | End-to-end encryption removes server-side previews and search and limits deduplication | Encrypted at rest, provider holds the keys |
| How fast must a change appear elsewhere? | Seconds needs push, minutes allows polling | A few seconds for online devices |

The unit used throughout is the **namespace**: a user's private root, or one shared folder. Permissions, ordering, sharding and deduplication all follow it. Non-goals: previews, search, real-time co-editing.

## Estimation

Assumptions: 50 million users, 10 GB stored each including retained versions, 10 million daily active users, each making 20 file changes and uploading 20 MB per day, peak three times the average.

```
Logical storage   = 50M x 10 GB                = 500 PB
Commits           = 10M x 20 / 86,400          ~ 2,300/s average, ~7,000/s peak
Upload bandwidth  = 10M x 20 MB / 86,400       ~ 2.3 GB/s = 18.5 Gbit/s average
                                               ~ 56 Gbit/s peak
Connected devices = assume 10M at once
Polling every 30s = 10M / 30                   ~ 333,000 requests/s
Stored chunks     = 450 PB / 2 MB average      ~ 225 billion index rows
```

The 450 PB assumes deduplication inside a namespace saves 10%. The 2 MB average stored chunk reflects many files being smaller than the target chunk size.

What these decide:

- At an assumed $0.02 per GB-month, 450 PB costs about $9 million a month. If global, cross-user deduplication saved 30% instead (350 PB, $7 million), the difference is about $2 million a month. Both savings ratios are assumptions to measure, and the gap is what you weigh against the security problem below.
- Polling costs about 140 times the average commit rate, almost all of it answering "nothing changed".
- 225 billion rows do not fit one database.

## API and data model

```
POST /v1/namespaces/{ns}/chunks:prepare   {"chunks":[{"sha256":"<hex>","length":4194304}]}
     -> per chunk: "present", or a presigned upload URL
POST /v1/namespaces/{ns}/commits          (below)
GET  /v1/namespaces/{ns}/changes?cursor=  -> journal entries, new cursor
GET  /v1/namespaces/{ns}/files            -> paginated full listing
GET  /v1/namespaces/{ns}/files/{file}/versions/{v}/download
     -> manifest plus short-lived download URLs
GET  /v1/notifications                    (long poll or WebSocket)
```

```json
{
  "commit_id": "0b8f6c1e-5a43-4d0e-9a57-2f1d7c9e4b10",
  "file_id": "7d9a2f64-1c3b-4e8a-b0d5-6a1f9e2c8d47",
  "epoch": 1,
  "base_version": 41,
  "chunks": [
    {"sha256": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08", "length": 4194304}
  ]
}
```

`epoch` names the namespace history that `base_version` came from. It changes only if history is lost (see Failure modes). The `changes` cursor carries it too, and responses return the current one.

Downloads are authorised by file and version, never by chunk hash alone. Otherwise knowing a hash would be enough to fetch the content.

All tables are sharded by `namespace_id` (PostgreSQL syntax):

```sql
CREATE TABLE namespaces (
  namespace_id bigint PRIMARY KEY,
  epoch        int    NOT NULL DEFAULT 1,  -- bumped if history is ever lost
  head_seq     bigint NOT NULL DEFAULT 0,
  log_floor    bigint NOT NULL DEFAULT 0   -- journal entries <= this are pruned
);
CREATE TABLE chunks (
  namespace_id bigint NOT NULL, chunk_hash bytea NOT NULL,
  length int NOT NULL,
  object_key    text        NOT NULL,      -- unique per row, never reused
  state text NOT NULL CHECK (state IN ('pending','ready')),
  protect_until timestamptz NOT NULL, PRIMARY KEY (namespace_id, chunk_hash)
);
CREATE TABLE manifests (
  namespace_id bigint NOT NULL, manifest_id uuid NOT NULL, size bigint NOT NULL,
  PRIMARY KEY (namespace_id, manifest_id)
);
CREATE TABLE manifest_chunks (
  namespace_id bigint NOT NULL, manifest_id uuid NOT NULL, idx int NOT NULL,
  chunk_hash bytea NOT NULL, PRIMARY KEY (namespace_id, manifest_id, idx),
  FOREIGN KEY (namespace_id, manifest_id) REFERENCES manifests ON DELETE CASCADE,
  FOREIGN KEY (namespace_id, chunk_hash) REFERENCES chunks
);
CREATE INDEX ON manifest_chunks (namespace_id, chunk_hash);
CREATE TABLE files (
  namespace_id bigint NOT NULL, file_id uuid NOT NULL,
  parent_id    uuid    NOT NULL,           -- a fixed root id at the top level
  name         text    NOT NULL,           -- as the user typed it
  name_key     text    NOT NULL,           -- name, Unicode-normalised and case-folded
  manifest_id  uuid,                       -- NULL for folders
  version      bigint  NOT NULL,           -- seq of the last change
  deleted_at   timestamptz,                -- when trashed, NULL means live
  PRIMARY KEY (namespace_id, file_id),
  FOREIGN KEY (namespace_id, manifest_id) REFERENCES manifests
);
CREATE UNIQUE INDEX ON files (namespace_id, parent_id, name_key) WHERE deleted_at IS NULL;
CREATE TABLE file_versions (
  namespace_id bigint NOT NULL, file_id uuid NOT NULL, version bigint NOT NULL,
  manifest_id uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  superseded_at timestamptz,               -- when replaced, NULL while current
  PRIMARY KEY (namespace_id, file_id, version),
  FOREIGN KEY (namespace_id, manifest_id) REFERENCES manifests
);
CREATE INDEX ON files (namespace_id, manifest_id);
CREATE INDEX ON file_versions (namespace_id, manifest_id);
CREATE UNIQUE INDEX ON file_versions (namespace_id, file_id) WHERE superseded_at IS NULL;
CREATE TABLE journal (
  namespace_id bigint NOT NULL, seq bigint NOT NULL, file_id uuid NOT NULL,
  state        jsonb  NOT NULL,            -- the file's state after this change
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (namespace_id, seq)
);
CREATE TABLE commits (
  namespace_id bigint NOT NULL, commit_id uuid NOT NULL, result_seq bigint,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (namespace_id, commit_id)
);
CREATE TABLE outbox (
  id bigserial PRIMARY KEY, namespace_id bigint NOT NULL, kind text NOT NULL,
  payload jsonb NOT NULL, not_before timestamptz NOT NULL DEFAULT now()
);
```

## Baseline design

Clients upload each changed file whole to an application server, which writes it to object storage (section 06 chapter 2) and updates a row in one database. Clients poll for changes. This is enough for a small team, and it already has the right split: bytes in object storage, names and versions in a database.

## Stress it

### Round 1: bytes through the application

**Breaks:** the application tier carries 56 Gbit/s of upload at peak, plus downloads. Worse, a 50 GB upload that fails at 90% starts again: at 20 Mbit/s the whole file takes 50 x 8,000 / 20 = 20,000 seconds, about 5.6 hours.

**Fix:** split files into chunks, name each by its SHA-256, and have clients transfer chunks directly to and from object storage using presigned URLs. A file version is a **manifest**: the ordered list of chunk hashes. A resumed upload asks `prepare` again and sends only what is missing.

The URL must sign the expected `x-amz-checksum-sha256`. S3 then rejects a body that does not match it, so a buggy or hostile client cannot store wrong bytes under a hash that others will trust. Verify your provider does the same, otherwise verify server-side before marking a chunk usable.

<a id="fig-cs-sync-upload"></a>
**Figure 10.5.1: upload protocol, with the commit as the only step that makes a version visible**

```mermaid
sequenceDiagram
    participant C as Client
    participant M as Metadata service
    participant S as Object storage
    C->>M: prepare (chunk hashes)
    M->>M: upsert pending rows, extend protect_until
    M-->>C: present, or upload URL per chunk
    C->>S: PUT chunk with signed checksum
    S-->>C: 200 after checksum matches
    C->>M: commit (commit_id, epoch, base_version, manifest)
    M->>S: HEAD objects of pending chunks
    M->>M: one transaction, chunks ready, version and journal written
    M-->>C: new version and seq
```

`prepare` claims each chunk in one atomic statement, so two devices uploading the same new chunk share one row and one object key:

```sql
INSERT INTO chunks (namespace_id, chunk_hash, length, object_key, state, protect_until)
VALUES ($1, $2, $3, $4, 'pending', now() + interval '7 days')
ON CONFLICT (namespace_id, chunk_hash)
DO UPDATE SET protect_until = excluded.protect_until
RETURNING state, object_key;
```

A `pending` row is recoverable: the server answers with an upload URL again. It becomes `ready` only after the server has seen the object. Both uploaders may write the same key, which is harmless because the checksum forces identical bytes.

**Costs:** a much smarter client, a chunk index, and abandoned uploads to clean up.

### Round 2: small edits re-send large files

**Breaks:** with fixed 4 MiB chunks, appending to a 1 GiB file re-sends one or two chunks, but inserting one byte at the start shifts every boundary and re-sends all 256.

**Fix:** **content-defined chunking** (for example FastCDC): place boundaries where a rolling hash of the bytes matches a pattern, with minimum 1 MiB, target 4 MiB and maximum 16 MiB. Boundaries then move with the content, and an insertion usually changes only the chunks near it.

**Costs:** client CPU for hashing, variable chunk sizes, and parameters that every client must share. Changing them later means old and new chunks stop matching. Compressed or encrypted files often change throughout after a small edit, so no chunking scheme helps there.

### Round 3: polling

**Breaks:** 333,000 requests per second of mostly empty answers, and halving the delay doubles it.

**Fix:** each online device holds one long-poll or WebSocket connection to a notification gateway, subscribed to its namespaces. A commit writes an `outbox` row in the same transaction (section 02 chapter 5). A relay publishes "namespace N is now at seq S" to the gateways with subscribers.

The message is only a **hint**. The data always comes from `changes?cursor=`, so a lost, duplicated or reordered notification cannot corrupt state, only delay it. A device subscribes first and then reads `changes`, which closes the gap between the two. It also polls every 10 minutes in case a hint was lost: 10M / 600 is about 17,000 requests per second.

<a id="fig-cs-sync-notify"></a>
**Figure 10.5.2: notification as a hint, the journal as the source of truth**

```mermaid
sequenceDiagram
    participant A as Device A
    participant M as Metadata shard
    participant G as Gateway
    participant B as Device B
    B->>G: subscribe to namespace N
    B->>M: changes since cursor 40
    M-->>B: nothing new
    A->>M: commit
    M->>G: relay publishes seq 41 from outbox
    G-->>B: N is at 41
    B->>M: changes since cursor 40
    M-->>B: entry 41, new cursor 41
```

**Costs:** at an assumed 100,000 connections per node, 10 million devices need about 100 gateway nodes before headroom. After an outage they reconnect together, so clients need jittered backoff (section 05 chapter 7): spread over 5 minutes that is about 33,000 reconnects per second.

### Round 4: one metadata database

**Breaks:** 225 billion chunk rows at an assumed 150 bytes each is about 34 TB, and manifest rows at least double it. At 7,000 commits per second at peak, each writing many rows, one primary is not a plan.

**Fix:** shard by `namespace_id` (section 03 chapter 5). A commit touches one namespace, so it stays a single local transaction. At an assumed 2 TB per shard, 68 TB needs at least 34 shards, so start with many more logical shards than physical ones.

**Costs:**

- Moving a file between namespaces crosses shards. It becomes a saga (section 02 chapter 5): copy chunks, create in the destination, then delete from the source **only if the source `version` is still the one copied**. If it changed, bring the destination up to date and try again. If it was deleted meanwhile, keep the destination copy. A crash can leave the file in both places until the saga resumes, never in neither.
- Each namespace serialises its commits (see below). If a transaction holds the lock for an assumed 5 ms, one namespace takes about 200 commits per second. A bulk import must batch, for example 500 files per commit, which makes the batch atomic but holds the lock longer.
- One enormous shared folder can be hot. Splitting it would give up its single order.

## Deep dive

### Metadata consistency and conflicts

A commit is one transaction at Read Committed:

```sql
BEGIN;
INSERT INTO commits (namespace_id, commit_id) VALUES ($1, $2)
  ON CONFLICT DO NOTHING;
-- 0 rows: a retry. ROLLBACK and return the stored result_seq.

UPDATE namespaces SET head_seq = head_seq + 1
 WHERE namespace_id = $1 AND epoch = $10 RETURNING head_seq;  -- call it :seq
-- 0 rows: the client's history is stale. ROLLBACK and answer "resync".

UPDATE chunks SET state = 'ready'                         -- $9: object keys just verified
 WHERE namespace_id = $1 AND chunk_hash = ANY($3) AND object_key = ANY($9);
SELECT state FROM chunks
 WHERE namespace_id = $1 AND chunk_hash = ANY($3) FOR KEY SHARE;
-- a row missing for any distinct hash, or not 'ready': ROLLBACK

INSERT INTO manifests VALUES ($1, $4, $5);
INSERT INTO manifest_chunks
SELECT $1, $4, t.ord - 1, t.h
  FROM unnest($3::bytea[]) WITH ORDINALITY AS t(h, ord);  -- fails if a chunk row is gone

UPDATE files SET manifest_id = $4, version = :seq
 WHERE namespace_id = $1 AND file_id = $6 AND version = $7 AND deleted_at IS NULL;
-- 0 rows: conflict, ROLLBACK

UPDATE file_versions SET superseded_at = now()            -- retention starts here
 WHERE namespace_id = $1 AND file_id = $6 AND superseded_at IS NULL;

INSERT INTO file_versions (namespace_id, file_id, version, manifest_id)
VALUES ($1, $6, :seq, $4);
INSERT INTO journal VALUES ($1, :seq, $6, $8);
UPDATE commits SET result_seq = :seq WHERE namespace_id = $1 AND commit_id = $2;
INSERT INTO outbox (namespace_id, kind, payload)
VALUES ($1, 'notify', jsonb_build_object('seq', :seq));
COMMIT;
```

This edits an existing file. Creates, renames and deletes have the same frame with a different `files` statement: a delete sets `deleted_at`, and restoring from the trash clears it.

A folder delete stamps the folder and every descendant that is still live (`deleted_at IS NULL`) with one timestamp, read after taking the namespace lock. Items already in the trash keep their own, so their 30 days do not restart. Restoring the folder with its contents is one commit that reads the folder's value and clears `deleted_at` only on the folder and the descendants carrying it, so files the user had deleted earlier stay in the trash.

A commit that changes `n` files adds `n` to `head_seq` instead of 1 and writes one journal row per file, each with its own `seq`, which also becomes that file's `version`. `result_seq` stores the last one. The commit is atomic on the server, but a device that pages through `changes` may apply it over several pages.

A create, move or restore also checks, after taking the namespace lock, that the target folder is the root or a row with `deleted_at IS NULL`. Otherwise it rolls back and answers "folder deleted". Without this, an offline create could put a live file inside a trashed folder, and the purge would later remove its parent. A folder restored with its contents is restored from the top down.

The `commit_id` record and the change commit or roll back together, so a retry cannot find a marker for work that did not happen (section 05 chapter 3).

The `UPDATE namespaces` row lock is held until commit. Therefore `seq` values within a namespace become visible in increasing order with no later-filled gaps, and a cursor never skips an entry. A database sequence would not give this: a transaction holding number 41 can commit after 42 is already visible. Nothing orders changes **across** namespaces.

The chunk rows need care too. `HEAD` runs before the transaction, and meanwhile the sweeper (below) can delete an expired `pending` row and a new `prepare` can recreate it with a new `object_key`. Matching the verified keys leaves that new row `pending`, so the commit rolls back. `FOR KEY SHARE` stops the rows that passed the check from being deleted before the commit ends.

`base_version` is optimistic locking (section 03 chapter 3). When it fails, the client compares:

| What happened remotely | Client action |
|---|---|
| Only name or parent changed | Retry the content commit on the new version |
| Content changed | Keep the server's file, commit the local one as "report (conflicted copy, laptop).docx" |
| File deleted, local copy edited | Restore it with the edit as a new commit (a new file if already purged), because losing an edit is worse than an unwanted file |
| Another file took the same name (unique index violation) | Save under a conflict name |
| Target folder was deleted | Create, move or restore at the top level instead |

<a id="fig-cs-sync-conflict"></a>
**Figure 10.5.3: two offline edits of one version produce two files, not a silent overwrite**

```mermaid
sequenceDiagram
    participant L as Laptop
    participant S as Server
    participant P as Phone
    Note over L,P: both hold version 41 and edit offline
    P->>S: commit with base 41
    S-->>P: accepted as 42
    L->>S: commit with base 41
    S-->>L: rejected, current is 42
    L->>S: commit local content as a conflicted copy
    S-->>L: accepted as 43
    L->>S: fetch version 42 of the original
```

Do not pick a winner by modification time, since device clocks disagree (section 01 chapter 9). Vector clocks are unnecessary here because one server per namespace orders every accepted change.

Two more details:

- **Folder cycles.** Concurrently moving A into B and B into A passes both version checks. Inside the transaction, after taking the namespace lock, walk the new parent's ancestors and reject the move if the moved folder is among them. The lock makes this check safe.
- **Client apply.** Download to a temporary file and rename it into place. Before replacing, move the old file aside and confirm it still matches the last synced hash, otherwise keep it as a conflict copy. This narrows, but does not close, the race with a program still writing through an open handle. Advance the cursor only after applying, and ignore entries whose version is not newer than the local one within the same epoch, so re-applying is harmless.

### Retention of retry records and the journal

Both tables grow with every commit, so a job prunes them per namespace. Keep retry records for 7 days. A retry that arrives later is treated as a new commit: it fails its version check or finds the file already there, so the client reads `changes` before doing anything else, and at worst it is left with a duplicate copy. Keep the journal for longer than the offline window you support, here 90 days, and advance `log_floor` in the same statement as the prune:

```sql
DELETE FROM commits
 WHERE namespace_id = $1 AND created_at < now() - interval '7 days';

WITH gone AS (
  DELETE FROM journal
   WHERE namespace_id = $1 AND created_at < now() - interval '90 days'
  RETURNING seq
)
UPDATE namespaces SET log_floor = GREATEST(log_floor, (SELECT max(seq) FROM gone))
 WHERE namespace_id = $1;
```

### Safe garbage collection

Deleting a file must not delete chunks that another version uses, or that an upload in progress is about to use. A reference counter can drift with one missed or doubled update, and a drift downwards destroys data. Instead, derive liveness from the references themselves and let the database enforce it.

1. A job removes versions replaced more than 30 days ago, and purges files that have been in the trash for more than 30 days (SQL below).
2. Manifests referenced by no file and no version are deleted, which cascades to `manifest_chunks`. The foreign keys from `files` and `file_versions` stop a concurrent restore from losing its manifest.
3. A sweeper removes chunk rows that are unreferenced and past `protect_until`.

The age that matters in step 1 is time since replacement or deletion, not since creation. A version saved a year ago and overwritten a minute ago must survive another 30 days. The job takes the namespace lock first, as commits do, so a restore right at the 30-day limit runs wholly before or wholly after the purge:

```sql
BEGIN;
SELECT 1 FROM namespaces WHERE namespace_id = $1 FOR UPDATE;

DELETE FROM file_versions                  -- current versions have NULL and never match
 WHERE namespace_id = $1 AND superseded_at < now() - interval '30 days';

WITH purged AS (
  DELETE FROM files
   WHERE namespace_id = $1 AND deleted_at < now() - interval '30 days'
  RETURNING namespace_id, file_id
)
DELETE FROM file_versions v USING purged p
 WHERE v.namespace_id = p.namespace_id AND v.file_id = p.file_id;
COMMIT;
```

The sweeper in step 3, one chunk at a time:

```sql
WITH gone AS (
  DELETE FROM chunks c
   WHERE c.namespace_id = $1 AND c.chunk_hash = $2 AND c.protect_until < now()
     AND NOT EXISTS (SELECT 1 FROM manifest_chunks m
                      WHERE m.namespace_id = c.namespace_id AND m.chunk_hash = c.chunk_hash)
  RETURNING c.namespace_id, c.object_key
)
INSERT INTO outbox (namespace_id, kind, payload, not_before)
SELECT namespace_id, 'delete_object', jsonb_build_object('key', object_key),
       now() + interval '35 days'
  FROM gone;
```

<a id="fig-cs-sync-gc"></a>
**Figure 10.5.4: life of a chunk, from claim to physical deletion**

```mermaid
flowchart TD
    P["pending row<br/>(protect_until set)"] -->|"object verified"| R["ready row"]
    R -->|"referenced by a manifest"| L["live"]
    L -->|"last reference removed"| R
    P -->|"expired and unreferenced"| X["row deleted,<br/>object delete queued"]
    R -->|"expired and unreferenced"| X
    X -->|"after recovery window"| D["object deleted"]
```

The races resolve as follows:

- **`prepare` against the sweeper.** Both write the same row. If `prepare` goes first, the delete re-checks `protect_until` and skips. If the delete goes first, `prepare` inserts a fresh row with a new object key.
- **Commit against the sweeper.** The foreign key lets only one win. Either the delete fails with a violation, or the commit fails because the row is gone and the client runs `prepare` again.
- **Late object delete against a re-upload.** Impossible to confuse, because the new row has a different object key.

The 35-day delay assumes database backups are kept that long: restoring the metadata to an earlier point must not reference bytes already destroyed. It also means deleted data is not erased immediately, which your erasure policy has to state. A periodic comparison of the bucket inventory with the chunk rows finds leaked objects.

### Deduplication and its security caveat

Deduplicating **across users** tells the uploader something about strangers. If `prepare` answers "present" (or the upload is visibly skipped), anyone can test whether someone already stores a given file. By guessing variants of a templated document (a salary figure, a PIN) and seeing which is "present", an attacker can learn the secret field. Harnik, Pinkas and Shulman-Peleg described this side channel in 2010. If a hash alone lets a client add the chunk to their own file, the hash also becomes a key to the content.

This design deduplicates **only inside a namespace**. Anyone allowed to call `prepare` there can already read its files, so "present" reveals little beyond that (a purged but unswept chunk is the exception). The price is the storage difference in the estimate.

Convergent encryption (deriving the key from the content) allows deduplication of ciphertext but still lets anyone who can guess the plaintext confirm it. Envelope encryption (data encrypted with data keys, which are wrapped by a per-namespace master key) fits namespace-scoped deduplication, because everyone who shares a chunk is already allowed to decrypt it.

## Failure modes

| Failure | Effect | Handling |
|---|---|---|
| Client dies mid-upload | Pending rows and some objects, no visible version | Resume with `prepare`, or expire and sweep |
| Commit response lost | Client does not know the outcome | Retry with the same `commit_id` |
| Metadata shard primary dies | Its namespaces cannot commit | Fail over to a synchronous replica |
| Failover or restore loses commits | Clients hold cursors for history that no longer exists, and `seq` values get reused | Before accepting writes, set `epoch` to a value never used before. Cursors and commits with the old one are rejected, which forces a resync |
| Gateway or relay down | Changes arrive late | Periodic poll, and the relay resumes from the outbox |
| Object storage unavailable | No transfers, renames and deletes still work | Clients queue and retry with jitter |
| Cursor older than `log_floor` | Incremental sync impossible | Full resync (below) |
| Sweeper bug | Possible permanent data loss | Delayed physical delete, rate limit, alert on unusual volume |
| Buggy client or ransomware rewrites files | Bad versions sync everywhere | Version history, bulk restore, mass-change detection |

A full resync reads `head_seq` as S, pages through `files`, then applies journal entries after S. The listing is not a single snapshot, but the replay brings it up to date because each entry carries the resulting state and version. It only works if pruning keeps entries after S until the listing finishes, and the client never deletes unsynced local edits while resyncing.

After an epoch change there is one more rule: the client's stored version numbers mean nothing, so it discards them and compares content hashes. A local file that differs from the server's may be the only copy of a lost commit, so it is kept as a conflicted copy. A local file the server does not list is uploaded rather than deleted, at the price of sometimes bringing back a deleted file.

## Rejected options

| Option | Why not here | What would make it right |
|---|---|---|
| File bytes in the database | 450 PB, and backups and replication would carry it | Tiny files at small scale |
| Last writer wins | Silently loses edits | Machine-generated files where only the newest matters |
| Automatic merge (OT, CRDT) | Arbitrary binary formats cannot be merged generically | A co-editing product that owns the document format |
| Reference counts | Drift can destroy data | A store with no way to query references, with periodic recount |
| Global deduplication | Side channel | Public or non-sensitive content, or uploading all bytes and deduplicating invisibly server-side |
| Peer-to-peer only sync | Devices must be online together | Privacy-first LAN product. LAN transfer is also a useful addition here |
| One global change log | One ordering bottleneck for unrelated users | A small single-tenant deployment |

## Common Interview Questions

- Why split files into content-defined chunks, and when does that not help?
- How does a device learn what changed, and why is the notification only a hint?
- What happens when two devices edit the same file offline?
- How do you make a commit safe to retry after a lost response?
- How do you delete unused chunks while uploads are running, and when does the 30-day retention clock start?
- Why deduplicate only inside a namespace, and what does that cost?

## Staff-level Follow-ups

- **End-to-end encryption?** Clients manage and share keys, rekey on member removal, and the server loses previews, search and content checks. Checksums are then over ciphertext.
- **A file shared with millions of readers?** Put a CDN in front of chunk downloads (section 04 chapter 6). Chunks are immutable, which makes caching easy, but URL or token checks must still enforce access.
- **Member removed from a shared folder?** Stop issuing URLs and drop the subscription. Already issued URLs work until they expire, and downloaded files cannot be recalled.
- **Data residency?** Pin each namespace's metadata and chunks to a region, and treat cross-region moves like cross-shard moves.
- **Mostly media that never changes?** Content-defined chunking buys little, so fixed-size chunks and colder storage classes matter more.

## Common Mistakes

- Sending file bytes through application servers.
- Using fixed-size chunks and claiming small edits are cheap.
- Treating a push notification as the change itself, so one lost message means permanent divergence.
- Cursors based on timestamps or on sequence numbers that can become visible out of order.
- Checking "does this chunk exist?" and then inserting, instead of one atomic claim.
- Deleting chunks as soon as a file is deleted, or relying on a reference count with no protection for in-flight uploads.
- Proposing global deduplication without mentioning what it leaks.

## Red Flags

- "The newest modification time wins." It trusts device clocks and silently drops edits.
- "A background job deletes versions older than 30 days." Age since creation can purge a version a minute after it was overwritten.
- "After restoring a backup, clients just carry on." Version numbers get reused, so a stale `base_version` can overwrite other content.
- "The upload succeeded, so the chunk is there." The server has to verify the exact object it marks `ready`.

## Key Takeaways

- Separate immutable bytes (chunks in object storage) from mutable names (a transactional database).
- A version becomes visible in one transaction, after the exact objects it relies on are verified.
- Order changes per namespace, sync from a cursor, and treat notifications as hints.
- Detect conflicts with a base version, valid only within one history epoch, and keep both results.
- Garbage collection is where data is lost: start retention clocks at replacement or deletion, derive liveness from references, protect in-flight uploads, delay physical deletion.
- Deduplication scope is a security decision as much as a cost decision.

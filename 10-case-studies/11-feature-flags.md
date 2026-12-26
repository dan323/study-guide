# Design a Feature Flag Platform

## Prompt

"Design a system that lets our engineers turn features on and off without
deploying."

## Try it first

Spend 45 minutes before reading on. Work out:

- Where is a flag evaluated: in your service, or in the application's process?
- How does a change reach every running instance, and how long may it take?
- How does a user at 5% stay included at 25%?
- What does an application do when your platform is unreachable, both while
  running and while starting up?
- Who changed this flag, and which flags should no longer exist?

Section 05 chapter 8 covers what flags are and the types of flag. This
chapter designs the platform that serves them.

## Requirements

| Question to ask | How the answer changes the design |
|---|---|
| Who evaluates flags: backend services, browsers, mobile apps? | Backends can hold the whole ruleset. Browsers and phones must not receive rules or ID lists, so they need server-side evaluation. |
| How fast must a kill switch take effect? | Minutes allows plain polling. Seconds favours a push channel. "Before the next request, everywhere" forces a synchronous check, and its availability cost. |
| May the platform's outage affect applications? | If not, evaluation cannot depend on a live call, including at startup. |
| Is this also an experimentation platform? | Experiments need exposure events and analysis pipelines, which are far larger than flag delivery. |
| Do flags gate paid entitlements or security? | Then stale or default values have consequences, and safety-critical checks belong on the server with fail-closed defaults. |
| What audit and approval rules apply? | May require two-person approval and an append-only change history. |
| How large are targeting lists? | Hundreds of IDs fit in a ruleset. Millions do not. |

**Assumptions for this chapter:**

- 200 backend services, 5,000 running instances in total.
- 10 million client devices (browser and mobile) active per day.
- 2,000 flags, 3 environments, about 200 production changes per day.
- Goal: 95% of **connected** server instances apply a change within 10
  seconds. No bound is possible for a disconnected instance.
- A platform outage must not fail application requests.
- Experiment analysis is out of scope. The platform only reports exposure
  counts.

## Estimation

**Evaluation rate.** Assume the applications serve 100,000 requests per
second at peak and each request evaluates 20 flags:

```
100,000 x 20 = 2,000,000 evaluations per second
```

Even batched into one remote call per request, that is 100,000 calls per
second to the flag service, on the critical path of every application. This
drives local evaluation.

**Ruleset size.** Assume 1 KB per flag and 5:1 compression:

```
2,000 flags x 1 KB = 2 MB raw, about 400 KB compressed
```

It fits comfortably in memory, so every server SDK can hold all of it.
(Scoping by project would shrink it further.)

**Distribution cost of one change.**

```
Full snapshot to every instance:  5,000 x 400 KB = 2 GB per change
Per day:                          200 x 2 GB     = 400 GB
Only the changed flag (1 KB):     5,000 x 1 KB   = 5 MB per change
```

This drives deltas.

**Client traffic.** Assume 500,000 devices are open at peak and each
refreshes every 60 seconds: 500,000 / 60 is about 8,300 requests per second.
That needs its own horizontally scaled tier.

Control plane writes (200 per day) are negligible. One relational database
is plenty.

## API and data model

Management API (used by the UI and automation):

| Endpoint | Purpose |
|---|---|
| `GET /envs/{env}/flags/{key}` | Current definition and its `revision` |
| `POST /envs/{env}/flags` | Create a flag. Returns 409 if the key exists, archived or not |
| `PUT /envs/{env}/flags/{key}` | Replace it. Requires `If-Match: <revision>`, returns 412 if it moved and 409 if archived |
| `POST /envs/{env}/flags/{key}/kill` | Set `enabled` to false, with no revision check. Still increments `revision`. Returns 409 if archived |
| `GET /envs/{env}/flags/{key}/history` | Audit entries |

The revision check is optimistic locking (section 03 chapter 3): two people
editing the same flag cannot silently overwrite each other. The kill endpoint
skips the check because disabling is safe to repeat. It still increments the
revision, so an edit prepared before the kill gets 412 and cannot turn the
feature back on unnoticed.

SDK API (the environment comes from the SDK key):

| Endpoint | Purpose |
|---|---|
| `GET /sdk/current` | Pointer to the latest published `(epoch, version)`, with `ETag` |
| `GET /sdk/snapshots/{epoch}-{version}` | Full ruleset at a published version (immutable) |
| `GET /sdk/deltas/{epoch}-{version}` | The one change that made this version (immutable), or 404 if not retained |
| `GET /sdk/stream` | Server-sent events (a long-lived HTTP response) announcing new versions |
| `POST /client/evaluate` | Takes a context, returns only the resulting values |
| `POST /sdk/usage` | Aggregated evaluation counts |

A flag in the snapshot:

```json
{
  "key": "new-checkout",
  "type": "release",
  "ownerTeam": "checkout",
  "expiresAt": "2027-03-31",
  "enabled": true,
  "salt": "9f2c41d8",
  "offVariation": "off",
  "variations": { "off": false, "on": true },
  "rules": [
    {
      "clauses": [
        { "attribute": "country", "op": "in", "values": ["NZ", "IE"] },
        { "attribute": "appVersionCode", "op": "gte", "values": [420] }
      ],
      "serve": { "variation": "on" }
    }
  ],
  "fallthrough": {
    "bucketBy": "userId",
    "rollout": [
      { "variation": "on", "from": 0, "to": 5000 },
      { "variation": "off", "from": 5000, "to": 100000 }
    ]
  }
}
```

**Targeting semantics:** if `enabled` is false, serve `offVariation`.
Otherwise rules are tried in order and the first match wins. Clauses within a
rule are ANDed. If nothing matches, use `fallthrough`. A missing attribute
makes a clause false. Negated operators need care for that reason: decide
explicitly whether "not in" matches a missing attribute (here it does not).

Storage (PostgreSQL):

```sql
CREATE TABLE environment (
  id                bigint PRIMARY KEY,
  name              text   NOT NULL UNIQUE,
  epoch             integer NOT NULL DEFAULT 1,
  version           bigint NOT NULL DEFAULT 0,
  published_epoch   integer NOT NULL DEFAULT 0,
  published_version bigint NOT NULL DEFAULT 0
);

CREATE TABLE flag (
  env_id     bigint  NOT NULL REFERENCES environment(id),
  key        text    NOT NULL,
  definition jsonb   NOT NULL,
  revision   bigint  NOT NULL DEFAULT 1,
  archived   boolean NOT NULL DEFAULT false,
  PRIMARY KEY (env_id, key),
  CHECK (definition ->> 'ownerTeam' IS NOT NULL)
);

CREATE TABLE flag_change (
  env_id     bigint NOT NULL,
  version    bigint NOT NULL,
  flag_key   text   NOT NULL,
  actor      text   NOT NULL,
  approver   text,
  reason     text   NOT NULL,
  before_def jsonb,
  after_def  jsonb  NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (env_id, version),
  FOREIGN KEY (env_id, flag_key) REFERENCES flag (env_id, key)
);
```

`definition`, `before_def` and `after_def` hold the flag JSON shown above.
`before_def` is null for a new flag. The owner and expiry date are part of the
definition, so `POST` and `PUT` set them and the history records every change
to them. Archiving sets `"archived": true` in the definition, so it travels as
an ordinary change. It is final: there is no un-archive.

## Baseline design

A CRUD service over the `flag` table. Applications call
`GET /evaluate?flag=new-checkout&userId=42` whenever they need a value.

It is correct, always fresh and a few days of work. For one service with
light traffic it is a reasonable answer.

## Stress it

### Round 1: the flag service is on every request

**What breaks:** 2,000,000 evaluations per second, or 100,000 batched calls.
Each request gains a network round trip, and a slow or dead flag service
slows or fails every application at once.

**Fix:** local evaluation. The server SDK downloads the ruleset, keeps it in
memory and evaluates in-process. Evaluation is a map lookup, a few
comparisons and sometimes a hash. No network call.

**Cost:** values are stale until the next refresh. Evaluation logic now
exists once per SDK language and must agree exactly. Every instance holds the
rules, including any user IDs in them.

### Round 2: freshness against distribution load

**What breaks:** polling every 5 seconds meets the 10-second goal, and 5,000
/ 5 = 1,000 requests per second of mostly `304 Not Modified` is easy. The
problem is the other case: after each change every instance downloads the
whole snapshot, 2 GB per change.

**Fix:** version each environment and send deltas. A relay tier holds
streaming connections and announces `(epoch, version)`. The SDK fetches the
deltas between its own version and that one. Polling `/sdk/current` every 30
seconds stays on as a backstop, because a stream can die without either end
noticing.

<a id="fig-cs-flags-architecture"></a>
**Figure 10.11.1: control plane writes, data plane distributes and evaluates**

```mermaid
flowchart LR
    UI["Management UI and API"] --> DB[("PostgreSQL<br/>flags and change log")]
    DB --> Pub["Publisher"]
    Pub --> Store[("Object storage<br/>snapshots and deltas")]
    Store --> CDN["CDN"]
    Pub -->|"new version"| Relay["Relay tier"]
    Relay -->|"stream notice"| SDK["Server SDK<br/>local evaluation"]
    CDN -->|"fetch snapshot or delta"| SDK
    CDN -->|"snapshot"| Edge["Evaluation service"]
    Client["Browser and mobile"] -->|"context in, values out"| Edge
```

**Cost:** a fleet of long-lived connections to operate, and delta handling
with gaps to get right (first deep dive). If a minute of delay were
acceptable, skip the relays and poll.

### Round 3: everyone fetches at once

**What breaks:** a relay restarts, or a large deploy starts 1,000 instances.
They reconnect and download together. All 5,000 doing so is 2 GB at once,
and if the management database serves it, a rollout of the applications can
take down the control plane.

**Fix:**

- Publish immutable objects named by version,
  `snapshots/{env}/{epoch}-{version}` and `deltas/{env}/{epoch}-{version}`,
  served through a CDN (section 04 chapter 6). One small `current` pointer per
  environment has a TTL of a few seconds.
- Keep one delta per version, not one per pair of versions. A subscriber at
  version 37 that hears of 42 fetches deltas 38 to 42, and every subscriber
  behind it shares the same cached objects. If the gap is large (say more than
  50), the epoch differs or a delta returns 404, it fetches the snapshot.
- Reconnect and retry with exponential backoff and jitter (section 05 chapter
  7).
- SDKs never read the management database.

**Cost:** catching up takes one request per missed version. The pointer TTL
adds to propagation delay for instances that are only polling (a stream
notice already names the version). CDN objects need authentication at the
edge, since a ruleset is sensitive: the edge checks the SDK key on every
request, cache hits included, and rewrites the `/sdk/...` path to that
environment's object before the cache lookup. The environment is therefore
part of the cache key, so `1-42` in staging is never served to production.

### Round 4: a segment with a million users

**What breaks:** "enable for these beta users" grows to 1,000,000 IDs. At 36
bytes each that is 36 MB, against a 2 MB ruleset, held by every instance.

**Fix, in order of preference:**

1. Target an attribute the application already knows (`plan`, `betaCohort`)
   instead of listing IDs.
2. Keep large segments in a replicated key-value store. The SDK looks up
   membership by user ID and caches it (section 05 chapter 4).

**Cost:** option 2 puts a network call back into evaluation for those flags,
with its own cache, timeout and default. Make it an explicit opt-in. A bloom
filter (section 05 chapter 5) is compact but has false positives, so it
would enable the feature for some users who are not in the segment. That is
unacceptable for entitlements.

## Deep dive

### 1. Propagating configuration without going backwards

The write transaction, at PostgreSQL's default `READ COMMITTED` level:

1. Bump the environment version. The row lock is held until commit, so changes
   to one environment are serialized and versions become visible in order,
   without gaps.

   ```sql
   UPDATE environment SET version = version + 1
   WHERE id = $1 RETURNING version;
   ```

2. Read the current definition (`before_def`), then write the flag and its
   revision together:

   ```sql
   UPDATE flag
   SET definition = $4, revision = revision + 1,
       archived = COALESCE(($4::jsonb ->> 'archived')::boolean, false)
   WHERE env_id = $1 AND key = $2 AND revision = $3 AND NOT archived;
   ```

   Zero rows means the revision moved (412) or the flag is archived (409): roll
   back. Create runs an `INSERT` here instead, which sets `archived` from the
   definition with the same expression as the `UPDATE`, and the primary key
   rejects an existing key. `/kill` sets `enabled` to false in the stored
   definition and increments `revision`, without the `revision = $3` condition
   but still with `NOT archived`.
3. Insert the `flag_change` row with that version.
4. Commit.

The publisher compares the pair `(epoch, version)` with
`(published_epoch, published_version)` and acts when the first is greater:

1. Read the `current` pointer and its `ETag` from storage, not through the CDN.
2. After that, read the environment row, all its flags and the unpublished
   `flag_change` rows in one `REPEATABLE READ` transaction (section 03 chapter
   2), so they match one version. If the pointer is ahead of this pair, the
   database has gone backwards: stop and alert, without uploading anything.
3. Upload one delta for each unpublished version of this epoch, and the
   snapshot. Re-uploading the same version is harmless.
4. Only if the new pair is greater than the one the pointer holds, replace the
   pointer on condition that the `ETag` is unchanged (for the first publish,
   that no pointer exists). If the condition fails, start again at step 1.
5. **Only then** record the pair, never moving it backwards:

   ```sql
   UPDATE environment SET published_epoch = $2, published_version = $3
   WHERE id = $1 AND (published_epoch, published_version) < ($2, $3);
   ```

The comparison in step 4 matters when two publishers overlap, after a failover
or a long pause. "Unchanged since I read it" alone would let one holding
version 42 overwrite a pointer that already says 43, which could undo a kill
switch. A crash at any step leaves the recorded pair behind, so the work is
redone. Relays learn of new versions from the publisher and also re-read the
pointer, so a lost notice only delays.

<a id="fig-cs-flags-propagation"></a>
**Figure 10.11.2: a change reaching a connected SDK, with gap recovery**

```mermaid
sequenceDiagram
    participant A as Admin API
    participant D as Database
    participant P as Publisher
    participant C as CDN and storage
    participant R as Relay
    participant S as SDK at version 41
    A->>D: commit change as version 42
    P->>C: read current pointer
    P->>D: read consistent snapshot
    P->>C: upload delta 42 and snapshot 42
    P->>C: move pointer forward to 42
    P->>D: record 42 as published
    P->>R: version 42 available
    R->>S: stream notice for version 42
    S->>C: get delta 42
    alt delta available
        C-->>S: change 42
    else no longer retained
        C-->>S: 404 Not Found
        S->>C: get snapshot 42
        C-->>S: full ruleset
    end
    S->>S: swap in new ruleset atomically
```

The SDK applies delta `n` only to a ruleset at version `n - 1` of the same
epoch, builds a new immutable ruleset and swaps one reference. It accepts a
ruleset only if its `(epoch, version)` is greater than the one it holds.

Restoring the database from a backup needs care, because the restored flags
predate every later kill and archive. An operator works in this order:

1. Keep writes closed and stop the publisher.
2. Set `epoch` higher than the one in the `current` pointer. The backup may
   predate an earlier increase, so adding one to the restored value is not
   enough.
3. Compare the restored flags with the snapshot that the pointer names and with
   the shipped audit copy (see below). Through the normal write transaction,
   re-apply at least every kill, rollout reduction and archive made after the
   backup. A flag created and archived since then is created again as archived,
   so its key stays taken.
4. Start the publisher, then reopen writes.

The new pair is greater than the published one, so the publisher uploads a
snapshot and moves the pointer even if nothing needed re-applying. A change
that was neither published nor copied before the loss appears in neither
source, so check incident records and ask flag owners too.

Without the increase, publishers and SDKs would reject the restored, lower
version numbers. A pointer ahead of the database is the sign of a forgotten
increase: alert on it. The publisher's check in step 2 of its loop only works
while the database is still behind the pointer, so it does not replace this
procedure.

What this guarantees, precisely:

- One running instance never moves to an older `(epoch, version)` (monotonic
  reads within that process, section 01 chapter 5).
- Different instances can be on different versions at the same moment.
- A service that needs several flags to agree within one request reads them
  all from one ruleset reference.
- Across services, a request can see different values. If that matters,
  evaluate once at the entry point and pass the decision downstream.

So two flags that must change together should be one flag, and code must
tolerate old and new behaviour running side by side during a change.

### 2. Stable percentage rollout

Random choice per evaluation would flicker. Storing each user's assignment
would need a database lookup. Instead compute it:

```python
import hashlib

def bucket(salt: str, unit_id: str) -> int:
    digest = hashlib.sha256(f"{salt}:{unit_id}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % 100_000
```

The SDK serves the variation whose `[from, to)` range holds the bucket, and
`offVariation` if the context lacks the `bucketBy` attribute. With salt `9f2c41d8`, `user-42` lands in bucket 12624, `user-7` in 29013 and
`user-1001` in 51740. All are outside the 5% range `[0, 5000)`. At 25%
(`[0, 25000)`) `user-42` joins. Publish such test vectors and run them
against every SDK.

- **Monotonic ramp:** growing the `on` range from the bottom only adds users.
  Rolling back and ramping again picks the same users.
- **Per-flag salt:** otherwise the same unlucky 1% gets every new feature
  first. The salt is stored with the flag, not derived from anything editable.
- **Variants:** store explicit ranges. Re-dividing all ranges by new weights
  moves users between variants and contaminates an experiment.
- **Unit:** `bucketBy` can be a user, account or device. Bucket by account
  when colleagues must see the same UI. A pre-login flow needs a device ID,
  and switching the unit at login can flip the user's variant.
- **Precision:** percentages are approximate. With independent, uniform
  buckets, 1% of 1,000 users has mean 10 and standard deviation about 3. It
  is also a share of units, not of traffic: one heavy account can be most of
  the load.

<a id="fig-cs-flags-evaluation"></a>
**Figure 10.11.3: evaluation order for one flag**

```mermaid
flowchart TD
    Start["variation(key, context, default)"] --> Known{"Flag in ruleset<br/>and not archived?"}
    Known -->|"no"| Def["Return code default"]
    Known -->|"yes"| On{"Enabled?"}
    On -->|"no"| Off["Serve offVariation"]
    On -->|"yes"| Rule{"First matching rule?"}
    Rule -->|"found"| Serve["Serve that rule's variation"]
    Rule -->|"none"| Unit{"Context has the<br/>bucketBy attribute?"}
    Unit -->|"no"| Off
    Unit -->|"yes"| Hash["Bucket the unit ID<br/>and pick the range"]
```

A ramp is a process, not only arithmetic. Hold at 1%, 5% and 25%, compare
error rate and latency of the `on` group against the `off` group, not against
last week, and define who may advance. Section 05 chapter 9 applies the same
idea to whole deployments.

## Failure modes

The SDK resolves its ruleset from the first of these that works, and keeps
improving it in the background:

<a id="fig-cs-flags-fallback"></a>
**Figure 10.11.4: where a starting SDK gets its values**

```mermaid
flowchart TD
    Boot["SDK starts"] --> Live{"CDN snapshot fetched<br/>before init timeout?"}
    Live -->|"yes"| Use["Use latest ruleset"]
    Live -->|"no"| Disk{"Saved copy on disk?"}
    Disk -->|"yes"| Last["Use last known good"]
    Disk -->|"no"| File{"Bootstrap file in build?"}
    File -->|"yes"| Baked["Use build-time ruleset"]
    File -->|"no"| Code["Use code defaults"]
```

| Failure | Behaviour |
|---|---|
| Database or management API down | No changes possible, including kill switches. Published snapshots keep serving. |
| Publisher down | Changes commit but do not propagate. Alert when `(epoch, version)` stays ahead of the published pair, and on for how long. |
| Relay down | SDKs reconnect with backoff and fall back to polling. |
| CDN and relays unreachable | Running instances keep their in-memory ruleset. New ones use the ladder above. |
| One instance silently stuck | It serves old values. SDKs report their version, and you alert on lagging instances (section 08 chapter 7). |
| Corrupt or truncated snapshot or delta | Verify a signature and schema before swapping. Keep the old ruleset on failure. |
| Bad but valid change | Every instance applies it within seconds. Require approval, validate rules on write, and revert by writing a new version. |

Points that are easy to miss:

- **Initialisation must time out** (for example 2 seconds). Blocking startup
  on the platform makes its outage an application outage.
- **Code defaults are the last line.** Choose the safe value: the old code
  path for a release flag, deny for an entitlement. For a kill switch, name it
  so that the default is the state you want during a flag outage.
- **Fallbacks can undo a kill switch.** A new container with no disk copy and
  an old bootstrap file can re-enable a feature disabled yesterday. For
  dangerous paths, remove the code or push a configuration override through
  your deploy system. Do not rely on the flag platform alone during its own
  outage.
- **Clients lag.** A browser or phone keeps cached values until it refreshes,
  and an offline phone indefinitely. Anything that must be disabled has to be
  enforced on the server.

### Audit and stale flags

Every change is recorded in the same transaction that makes it, so there is
no change without a history row. Revoke `UPDATE` and `DELETE` on
`flag_change` from the application's database role, and ship a copy to
separate storage, since a database administrator can still alter it. For
production, require `approver` to differ from `actor`. Allow an audited
break-glass path for kill switches.

Do not log every evaluation: at 2,000,000 per second that is far more data
than the flags are worth. Each instance counts by flag and variation and
reports once a minute, which is 5,000 / 60, about 83 reports per second.
Counts from a crashed instance are lost, so they are indicators, not an audit
record.

Stale flag signals:

- A release flag past `expiresAt`.
- Serving one variation to everyone, unchanged for 30 days.
- No evaluations for 30 days. A quarterly job can look like this.
- No reference found in code by a repository scan. Dynamically built keys can
  hide from a scan.

None of these alone justifies automatic deletion. Open a ticket for the
owner. Order matters for removal:

Remove in this order: delete the check from the code, deploy everywhere, wait
for evaluations to reach zero, then archive. Archiving first makes old code
receive its default, usually `false`, which silently turns a launched feature
off. Old mobile versions may evaluate a flag for months. Never reuse an
archived key: old code would obey the new flag.

## Rejected options

| Option | Why not here | What would make it right |
|---|---|---|
| Remote evaluation on every request | Latency and a shared dependency | Few evaluations, or rules too sensitive or large to ship |
| Polling only | Seconds-level goal needs frequent polls, full downloads without delta support | A minute of delay is fine. It is much simpler |
| Publishing changes through a message broker to every application | Every service needs broker access, and late starters still need a snapshot | An internal platform where all services already consume from one broker |
| Storing flags in a consensus store that applications watch | Couples thousands of clients to a small cluster, no targeting logic | A few hundred instances and simple boolean switches |
| Flags as environment variables or config files | Change requires a restart or deploy | Changes are rare and the deploy pipeline is fast |
| Sending rules to browsers | Leaks unreleased feature names and targeted IDs, and users can edit them | Public, non-sensitive rules in an offline-first app |
| Stored per-user assignments | A lookup and a huge table | Assignments must survive rule changes, as in some long experiments |

## Staff-level Follow-ups

- **"A kill switch must act within 1 second."** Keep streaming, remove the
  fetch from the path by sending the delta on the stream itself, and
  measure from commit to applied. It still cannot reach a partitioned
  instance. If stale operation is unacceptable there, the instance must
  disable the path when it has not heard from the platform recently (a
  lease), which trades availability for safety.
- **"Multiple regions."** One writable control plane, snapshots replicated to
  storage and relays in each region. Reads survive the loss of the home
  region. Writes wait for failover, which needs the restore steps from the
  first deep dive if committed versions may have been lost.
- **"Add A/B testing."** Log exposure when a user actually reaches the
  variant, deduplicate downstream, and check that observed group sizes match
  the intended split. This is a data pipeline project.
- **"Sell it to other companies."** Tenant isolation, per-tenant rate limits
  and SDK keys, and client keys treated as public.

## Common Interview Questions

- **Why evaluate in the application's process?** A remote call adds latency
  and makes every request depend on the flag service. The price is staleness
  and one evaluator per SDK language.
- **How does a user at 5% stay included at 25%?** Hash the flag's salt with
  the unit ID into a bucket and grow the range from the bottom.
- **What does an instance use if the platform is down while it starts?** After
  a bounded wait: the disk copy, then the bootstrap file, then the code
  default.
- **Two people edit a flag while a third kills it. What happens?** Every write
  increments the revision, so edits built on an older one get 412.
- **Why push notices and also poll?** The stream gives low delay, and polling
  finds what a silently dead stream or a lost notice missed.
- **Why can browsers not use the server SDK?** They would receive the rules
  and targeted IDs, so they send a context and get back only values.

## Common Mistakes

- Calling the flag service on every evaluation.
- Handling an outage at runtime but not at startup.
- Using `random()` for percentages, or one salt for every flag.
- Saying changes are "instant" or "consistent everywhere".
- Archiving a flag before the code that reads it is gone.
- Letting a publisher or a restore move versions backwards, or publish nothing.
- Publishing a restored database before re-applying the kills made since the
  backup.

## Red Flags

- A design where an application request fails when the flag service is down.
- Claiming a kill switch reaches every instance within a fixed time, including
  disconnected ones.
- Optimistic locking with a version column that some write path never
  increments.
- Shipping targeting rules or ID lists to browsers and phones.
- Enforcing an entitlement or a security control only through a client-side
  flag.

## Key Takeaways

- Keep evaluation local and distribute configuration. The platform can then
  fail without failing requests.
- Versioned immutable snapshots, deltas and a push notice give seconds of
  propagation to connected instances, with polling as a backstop.
- The guarantee is per instance and monotonic, not global.
- Every write bumps the flag's revision, and the published pointer only moves
  forward in `(epoch, version)`.
- Hashing a per-flag salt with a unit ID gives stable, monotonic rollouts
  with no stored assignments.
- Decide the fallback chain and every code default before the outage, and do
  not let a fallback silently undo a kill switch.
- Flags need owners, an audit trail and a removal order, or they accumulate.

# Jobs and CronJobs

## Motivation

Every controller so far keeps something running forever. A Deployment
treats a process that exits as a failure to be corrected, so putting a
database migration in one means the migration runs, exits successfully,
and is started again — indefinitely. Plenty of real work has an end:
migrations, backfills, report generation, nightly cleanup. It needs a
controller whose desired state is not "N processes exist" but "this work
has *completed*," with a defined answer for what happens when it fails.
That is a Job, and a CronJob is a Job created on a schedule.

## Intuition

A Deployment is a security guard post: it must be staffed at all times,
and someone leaving is a problem. A Job is a delivery: it is done once
the parcel arrives, a failed attempt is retried a limited number of
times, and eventually you give up and report it. A CronJob is a standing
order that creates a new delivery every morning — including, if nobody
thinks about it, while yesterday's van is still stuck in traffic.

## Deep explanation

### Job: run to completion

A Job creates Pods and tracks successful exits until the required number
of `completions` is reached. Its Pods must use `restartPolicy: Never` or
`OnFailure`; the default `Always` contradicts the idea of finishing.

- `OnFailure` restarts the failed container in place, in the same Pod.
- `Never` leaves the failed Pod behind and creates a new one, which is
  easier to debug because the logs remain.

`backoffLimit` (default 6) bounds retries, with exponentially increasing
delay between them — the same backoff reasoning as section 02 chapter 4.
`activeDeadlineSeconds` bounds total wall-clock time, catching the job
that hangs rather than fails. A **Pod failure policy** can distinguish
causes: fail immediately on an exit code that means "bad input," and
don't count a Pod evicted by a node drain against the retry budget.

<a id="fig-job-lifecycle"></a>
**Figure 7.4.1: a Job retries until it reaches its completion count or exhausts its limits**

```mermaid
flowchart TD
    Job["Job created"] --> Pod["Run Pod"]
    Pod -->|"exit 0"| Count{"Required completions<br/>reached?"}
    Count -->|"yes"| Done["Job Complete"]
    Count -->|"no"| Pod
    Pod -->|"non-zero exit"| Limit{"backoffLimit or<br/>deadline exceeded?"}
    Limit -->|"no"| Backoff["Wait with exponential backoff"]
    Backoff --> Pod
    Limit -->|"yes"| Failed["Job Failed"]
```

Finished Jobs and their Pods are kept until removed, so set
`ttlSecondsAfterFinished` or they accumulate in the API server.

### Parallelism

`parallelism` controls how many Pods run at once. With `completions`
set, this is a fixed-size batch. With `completionMode: Indexed`, each Pod
receives a distinct index, so a backfill over 100 ID ranges needs no
external coordinator: Pod *i* handles range *i*. An index is not a lock:
after a node failure or eviction, two Pods can run the same one for a
while, so processing a range must be safe to repeat and to run
concurrently. For work of unknown size, Pods instead pull from a queue and
exit when it is empty.

<a id="fig-job-indexed-parallelism"></a>
**Figure 7.4.2: an indexed Job partitions a backfill by handing each Pod a distinct index**

```mermaid
flowchart LR
    J["Job<br/>completions: 100<br/>parallelism: 3"] --> P0["index 0<br/>IDs 0-9999"]
    J --> P1["index 1<br/>IDs 10000-19999"]
    J --> P2["index 2<br/>IDs 20000-29999"]
    P0 -.->|"as slots free up"| Next["index 3 ... 99"]
```

### Not exactly-once: work can repeat or never run

A Pod can finish its work and die before its success is recorded; a node
can be partitioned while its Pod keeps running and a replacement starts
elsewhere. The opposite also happens: a deadline can expire before the container
starts, or a CronJob can miss a tick. A Job can therefore run your work
more than once, or not at all, and the work must be **idempotent** — section 02 chapter 3's argument,
unchanged. In practice that means upserts instead of inserts,
checkpointing progress so a retry resumes, and, for external side effects, recording the intent as *pending* under a
key that names the logical effect (customer and billing period, not the run,
since two Jobs can be created for one occurrence), sending it with that key as
the idempotency key where the remote service supports one, and marking it done
afterwards (the outbox
pattern, section 02 chapter 5). Merely recording the ID first is not
enough: a crash before the call would make every retry skip it. Without
remote idempotency, a pending record has to be reconciled, not blindly
resent.

### CronJob: a Job factory

A CronJob creates Job objects on a cron schedule, with an optional
`timeZone`. It manages Jobs; the Jobs manage Pods — the same layering as
Deployment over ReplicaSet. The settings that matter operationally:

| Setting | Question it answers |
|---|---|
| `concurrencyPolicy: Allow` (default) | Previous run still going: start another anyway |
| `concurrencyPolicy: Forbid` | Previous run still going: do not start now. It can still start late, once the previous run ends, if its deadline allows |
| `concurrencyPolicy: Replace` | Previous run still going: kill it, start fresh |
| `startingDeadlineSeconds` | How late a run may start before it counts as missed |
| `successfulJobsHistoryLimit`, `failedJobsHistoryLimit` | How many finished Jobs to keep |

<a id="fig-cronjob-concurrency"></a>
**Figure 7.4.3: what `concurrencyPolicy` does when a run overruns its interval**

```mermaid
flowchart TD
    Tick["Schedule fires"] --> Running{"Previous Job<br/>still running?"}
    Running -->|"no"| Create["Create new Job"]
    Running -->|"yes, Allow"| Overlap["Create it — runs overlap"]
    Running -->|"yes, Forbid"| Skip["Hold back: start late<br/>if the deadline allows, else miss"]
    Running -->|"yes, Replace"| Kill["Delete old Job,<br/>create new one"]
```

The Kubernetes documentation is explicit that scheduling is approximate:
occasionally two Jobs may be created for one tick, or none. If the controller finds more than 100 missed schedules since it last
acted, it records a warning; behavior here has differed between versions
and documentation, so don't read the warning as proof either way, and check
that new Jobs appear. Setting `startingDeadlineSeconds` narrows the window
over which misses are counted.

`Forbid` is not a strict lock either: a controller acting on stale status can
start a second Job. Work that must never overlap needs its own mutual
exclusion, with fencing (section 01 chapter 7).

The most damaging CronJob failure is silent: it stops running and nothing
alerts, because no process is failing. Alert on **time since last
success** (the dead man's switch pattern), not only on failed Jobs.

### Migrations as Jobs

Running schema migrations in an application's init container means every
replica races to migrate on every start. A dedicated Job run by the delivery pipeline before the rollout avoids that
race and fails visibly. It can still run the migration again after a
partial failure, so the migration tool must record completed steps and
handle half-applied ones safely. It
does not remove the need for backward-compatible, expand-then-contract
schema changes, since old and new Pods coexist during a rolling update
(section 05 chapter 9).

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| `restartPolicy: Never` | Failed Pods and logs preserved | Failed Pods accumulate |
| `restartPolicy: OnFailure` | Less churn, reuses the scheduled Pod | Earlier attempt logs are harder to recover |
| `Forbid` | Avoids overlap in normal operation | Runs are delayed or missed; a hung Job blocks all later ones |
| `Allow` | Every tick starts on time | Overlaps can contend or double-process |
| Indexed Job | Coordinator-free static partitioning | Uneven partitions leave stragglers |
| Queue workers | Natural load balancing | A queue to operate |

## When you would NOT reach for a Job

Work arriving continuously belongs in a long-running consumer, not a Job
per message — Pod startup costs seconds. Multi-step pipelines with
dependencies, branching, and partial replay outgrow Jobs and want a
workflow engine (Argo Workflows, Temporal, Airflow). And a small
scheduled function with no cluster dependencies may be cheaper to run as
a scheduled Lambda (section 06 chapter 3).

## Common Interview Questions

- Why can't a Deployment run a one-off task?
- What is the difference between `restartPolicy: Never` and `OnFailure`
  in a Job?
- What does each CronJob `concurrencyPolicy` do?
- Can you rely on a CronJob to run exactly once per tick?

## Staff-level Follow-ups

- "A nightly billing CronJob charged some customers twice. List the ways
  that can happen and redesign it so it cannot."
- "Design a backfill over two billion rows that can be paused, resumed,
  and throttled without harming production traffic."
- "A cleanup CronJob silently stopped three weeks ago. Why might that
  be, and what monitoring would have caught it?"
- "Where should database migrations run in your deployment pipeline, and
  what constraint does that place on schema changes?"

## Common Mistakes

- Assuming exactly-once execution and writing non-idempotent jobs.
- Leaving `concurrencyPolicy: Allow` on a job that cannot overlap.
- Using `Forbid` without `activeDeadlineSeconds`, so one hung run blocks
  the schedule forever.
- Never cleaning up finished Jobs.
- Alerting on failures but not on absence of success.

## Red Flags

- Runs batch work in a Deployment with a `sleep` loop without being able
  to justify it.
- Cannot explain why a Job might execute twice.
- Runs migrations from every application replica.
- Has no plan for a run that takes longer than its interval.

## Key Takeaways

- A Job's desired state is completion, bounded by `backoffLimit` and
  `activeDeadlineSeconds`.
- Jobs and CronJobs can run work twice or not at all; idempotency and
  detecting missed runs are the application's responsibility.
- `concurrencyPolicy` is a decision about overlapping runs that should be
  made deliberately.
- Monitor scheduled work by when it last succeeded.

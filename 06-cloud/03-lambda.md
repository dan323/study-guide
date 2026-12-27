# Lambda

## Motivation

Every compute model covered so far — EC2 instances, and by extension the
container platforms covered later in this section — requires deciding
in advance how much capacity to provision, and paying for that capacity
whether or not it's doing anything at a given moment. Lambda exists for
the workload shape where that assumption is the wrong one: code that
runs in short, event-triggered bursts (an image uploaded to S3, an API
request, a message arriving on a queue) with genuinely idle stretches in
between, where "provision a server and let it sit mostly idle" is pure
waste. Lambda's pitch is to remove the server from the equation
entirely — you supply a function, AWS runs it in response to events and
bills only for the compute actually consumed, down to the millisecond.
The Staff-level skill isn't knowing that Lambda exists; it's knowing
precisely where its execution model, concurrency model, and cost model
stop being a good fit, and being able to say so instead of reflexively
reaching for it because it's the fashionable default.

## Intuition

An EC2 instance is a full-time employee: you pay their salary whether
they're heads-down busy or waiting for the next task, and in exchange
they're instantly available with no ramp-up cost each time new work
arrives. Lambda is more like an on-call contractor pool: nobody is paid
while there's no work, and when a task shows up, someone is dispatched
to handle it — but the very first contractor dispatched on a quiet day
needs a few minutes to get set up at a desk that hasn't been used
recently (a **cold start**), while a contractor who just finished a
task and is still sitting at their desk can pick up the next one
immediately (a **warm** execution environment, reused). And critically,
the pool can dispatch as many contractors in parallel as there's work
for, up to some ceiling the building manager has agreed to staff for —
which is exactly Lambda's concurrency model.

## Deep explanation

### Invocation models: synchronous, asynchronous, and poll-based

A Lambda function is handler code plus configuration (allocated memory,
which proportionally determines CPU and network bandwidth; a timeout up
to 30 minutes on default compute; Lambda Managed Instances allow up to
90 minutes for asynchronous and event source mapping invocations (except
Amazon MQ and DocumentDB sources), and durable functions can span up to a
year across many invocations). How it gets invoked, and what happens if it
fails, depends entirely on which of three invocation models the triggering
event source uses:

<a id="fig-lambda-invocation-models"></a>
**Figure 6.3.1: three invocation models — synchronous, asynchronous (Lambda-managed queue), and poll-based (Lambda-managed poller)**

```mermaid
flowchart TD
    subgraph "Synchronous (e.g. API Gateway, ALB)"
        C1["Caller"] -->|"waits for response"| L1["Lambda function"]
        L1 -->|"response or error"| C1
    end
    subgraph "Asynchronous (e.g. S3 events, SNS)"
        C2["Event source"] -->|"fire and forget"| Q["Lambda's internal queue"]
        Q --> L2["Lambda function"]
        L2 -->|"failure after retries"| DLQ["Dead-letter queue /<br/>on-failure destination"]
    end
    subgraph "Poll-based (e.g. SQS, Kinesis, DynamoDB Streams)"
        Src["SQS/Kinesis/Streams"] -->|"Lambda-managed poller reads batches"| L3["Lambda function"]
        L3 -->|"batch item failures"| Src
    end
```

**Synchronous** invocation (API Gateway, an Application Load Balancer,
a direct SDK call) blocks the caller until the function returns — errors
propagate straight back to the caller, who is responsible for any retry.
**Asynchronous** invocation (S3 event notifications, SNS, EventBridge)
hands the event to a queue Lambda manages internally and returns
immediately to the source; Lambda retries a failing invocation on its
own schedule and, after exhausting retries, can route the event to a
dead-letter queue or an explicit on-failure destination (if neither is
configured, the event is simply discarded) — directly the
same dead-letter and poison-event handling covered in section 02
chapter 4, just implemented as a managed feature rather than something
you build yourself. **Poll-based** sources (SQS, Kinesis, DynamoDB
Streams) work in reverse: Lambda itself runs a managed poller that reads
batches from the source and invokes the function with each batch,
tracking checkpoints/offsets and managing how many parallel pollers run
against the source — the function never gets invoked "at" a rate the
source dictates directly, it's mediated entirely by Lambda's own poller
concurrency. With these sources, one failed record fails the whole batch
by default, so records that already succeeded are processed again; enable
`ReportBatchItemFailures` and return the failed item IDs to narrow the
retry. SQS then redelivers only those messages, but Kinesis and DynamoDB
streams resume from the lowest failed record and reprocess the later ones
too, so handlers must tolerate duplicates.

### The execution environment lifecycle, and where cold starts actually come from

Every invocation runs inside an **execution environment** — a sandboxed
runtime instance — that goes through two phases: **Init** (download the
code, start the language runtime, execute any code outside the handler
function, e.g. module-level imports and singleton setup) and **Invoke**
(run the handler itself, once per invocation). After a handler returns,
on default compute, AWS may **freeze** that execution environment rather than tearing it
down, and reuse it — still warm, Init already done — for a subsequent
invocation. Anything cached at module or global scope (a database
connection pool, a parsed config file) survives across warm
invocations, which is precisely why initializing expensive resources
outside the handler, not inside it, is the standard performance
practice. Lambda Managed Instances behave differently: an environment stays
active rather than freezing, and handles concurrent invocations, so this
one-at-a-time, cold-or-warm model describes default compute.

<a id="fig-lambda-cold-vs-warm-start"></a>
**Figure 6.3.2: a cold start pays for Init before Invoke; a warm start reuses a frozen environment and skips straight to Invoke**

```mermaid
sequenceDiagram
    participant Event as Triggering event
    participant Lambda as Lambda service

    Note over Lambda: Cold start - no warm environment available
    Event->>Lambda: invoke
    Lambda->>Lambda: Init phase (download code,<br/>start runtime, run module-level code)
    Lambda->>Lambda: Invoke phase (run handler)
    Lambda-->>Event: response

    Note over Lambda: Warm start - environment frozen from a prior invocation
    Event->>Lambda: invoke
    Lambda->>Lambda: Invoke phase only (Init already done)
    Lambda-->>Event: response
```

A **cold start** is exactly the added Init-phase latency paid when no
frozen environment is available — a new deployment, a scale-up beyond
the currently-warm pool, or simply a function that hasn't been invoked
recently enough for AWS to keep an environment around. Its magnitude
depends heavily on runtime (a JVM's cold start is materially heavier
than Node.js or Python's, due to JVM class loading and JIT warmup) and
package size. For latency-sensitive synchronous paths where even an
occasional multi-hundred-millisecond cold start is unacceptable,
**provisioned concurrency** pre-initializes a specified number of
execution environments and keeps them permanently warm — but it's
billed continuously for that reserved, always-on capacity whether or
not it's actively invoked, which reintroduces exactly the "pay for idle
capacity" cost Lambda's core pricing model exists to avoid. That
tension — provisioned concurrency buys back the cold-start latency at
the cost of buying back some of the always-provisioned economics of
EC2 — is a genuine, common Staff-level tradeoff discussion, not a
one-sided win.

### Concurrency, throttling, and reserved concurrency as a bulkhead

A function's concurrency is the number of invocations running at once. On
default compute each of those runs in its own execution environment. On
Lambda Managed Instances one environment serves several invocations at once,
so code must be safe for concurrent use of global state and connections. An AWS account has a regional concurrency
limit shared across every function in it (a soft limit, raisable via
support request). Because that pool is shared, one function under a
sudden traffic spike can consume enough of the account-wide limit to
throttle every other function sharing it — the identical shared-
resource-exhaustion failure mode section 05 chapter 7 describes for an
unbounded thread pool shared across dependencies. **Reserved
concurrency** fixes this the same way a bulkhead does: it both
guarantees a function a specific slice of the account's concurrency pool
(so it always has capacity, regardless of what else is happening) and
caps that function at that slice (so it can never consume more than its
allotted share, protecting every other function's own capacity from it).

When invocation demand exceeds available concurrency, the function is
**throttled** (an explicit 429-style error) — a synchronous caller sees
that error directly and must handle its own retry; an asynchronous
invocation is retried automatically by Lambda's internal queue; a
poll-based source sees no error from the caller's side, but it is not
harmless. With SQS, a throttled batch returns to the queue with a higher
receive count, so healthy messages can end up in the dead-letter queue:
set `maxReceiveCount` to at least 5, make the visibility timeout about
six times the function timeout plus any batching window, and limit the event
source mapping with its maximum concurrency setting. With Kinesis, records
that stay blocked past the stream's retention are lost.

### Execution role and shared code via layers

A Lambda function doesn't hold any embedded, long-lived credentials —
it's configured with an **execution role**, an IAM role it assumes
automatically on every invocation to obtain temporary credentials, the
same workload-identity mechanism section 06 chapter 1 describes for EC2
instance profiles and IRSA, applied here to a compute model with no
persistent instance at all. **Layers** let shared code or dependencies
(a common library, a set of native binaries) be packaged once and
attached to multiple functions, mounted at a fixed path at Init time,
avoiding duplicating the same dependency bundle into every function's
own deployment package — a packaging convenience, not a mechanism that
changes the cold-start or concurrency story above.

### Cost model, and the point where Lambda stops being cheap

Lambda bills per invocation plus **GB-seconds** — allocated memory
multiplied by execution duration — with genuinely zero charge while
idle. This is a fundamentally different economic shape from EC2 or a
container platform, which bill for provisioned capacity continuously,
regardless of utilization. For bursty, intermittent, or unpredictable
traffic, that difference is a real, substantial saving: an endpoint hit
a few times a minute doesn't need (and shouldn't pay for) a
continuously-running instance sized to handle it.

That advantage inverts at sustained, high, predictable throughput. A
fixed-capacity EC2 or container fleet, sized once for a steady known
load and left running, is typically cheaper per unit of work at that
volume than the equivalent sustained Lambda invocation cost, because
Lambda's per-invocation price bakes in the elasticity and
zero-idle-cost guarantee as a standing feature — a guarantee a
genuinely flat, predictable workload doesn't need and shouldn't pay a
premium for. Identifying this crossover point precisely — not just
knowing it exists — is exactly the same "cheapest option that satisfies
the actual requirement" judgment this section has returned to
repeatedly (IAM's least-privilege defaults, Aurora vs. RDS, storage
class selection), applied to the compute layer.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Lambda | Zero idle cost, scales to zero and to very high concurrency automatically, no server management | Cold starts, 30-minute max per invocation on default compute, per-invocation cost exceeds always-on compute at sustained high/predictable load |
| Provisioned concurrency | Eliminates cold start for latency-sensitive paths | Billed continuously for reserved capacity — reintroduces the idle-cost Lambda otherwise avoids |
| Reserved concurrency | Guarantees a function's capacity slice; caps its blast radius on the shared account pool | Reduces the concurrency pool available to every other function by that reserved amount |
| Always-on compute (EC2/ECS) at sustained high load | Cheaper per unit of steady, predictable throughput | Pays for provisioned capacity even during idle/low-traffic periods |

## When you would NOT reach for Lambda

Lambda is a poor fit for processes that genuinely need to run longer
than the 30-minute per-invocation cap of default compute (a long batch
job, a persistent streaming consumer holding open state), for workloads
needing consistently low latency on every single request without the
ongoing cost of provisioned concurrency, for workloads needing
specialized hardware Lambda doesn't support well, and — the case covered
above — for sustained, high, predictable throughput, where a right-sized
always-on fleet is simply cheaper. The pattern across all of these is
the same: Lambda's value proposition is specifically bursty,
unpredictable, or intermittent demand; reaching for it by default for a
workload with none of those characteristics trades away cost or latency
for a "serverless" label that isn't buying anything for that specific
shape of traffic.

## Common Interview Questions

- Explain the difference between synchronous, asynchronous, and
  poll-based Lambda invocation, including what happens on failure in
  each.
- What causes a cold start, and why is it worse for some runtimes than
  others?
- What's the difference between reserved concurrency and provisioned
  concurrency? They sound similar but solve different problems.
- When does Lambda stop being cheaper than an always-on EC2 or
  container fleet?
- How does a Lambda function obtain AWS credentials, and why doesn't it
  need any embedded in its code?

## Staff-level Follow-ups

- "A latency-sensitive synchronous API backed by Lambda is seeing p99
  spikes traced to cold starts. Walk through your options and their
  costs, including the ones that don't involve Lambda at all."
- "One function's traffic spike is throttling several unrelated
  functions in the same account. Diagnose why, and fix it."
- "A workload currently on Lambda has grown to sustained, predictable,
  high request volume. How would you decide whether to migrate it to
  an always-on compute platform, and what would you actually compare?"
- "Design error handling for a Lambda consuming from an SQS queue, such
  that one malformed message in a batch doesn't block or endlessly
  retry the rest of the batch."

## Common Mistakes

- Assuming Lambda is unconditionally cheaper than always-on compute,
  without checking whether the workload's traffic is actually bursty
  versus sustained and predictable.
- Initializing expensive resources (DB connections, SDK clients) inside
  the handler on every invocation instead of at module scope, losing
  the reuse benefit warm execution environments provide.
- Confusing reserved concurrency (a capacity guarantee/cap per function)
  with provisioned concurrency (pre-warmed environments to avoid cold
  starts) — they solve different problems and aren't interchangeable.
- Not setting reserved concurrency on any function in a shared account,
  allowing one function's traffic spike to starve every other
  function's available concurrency.
- Reaching for Lambda for a long-running or steady-state process it was
  never designed for, then fighting its execution-time limit or its
  cost profile at scale.

## Red Flags

- Cannot explain what specifically causes a cold start or why runtime
  choice affects its severity.
- Confuses reserved concurrency and provisioned concurrency.
- Cannot describe the difference in failure handling between
  synchronous, asynchronous, and poll-based invocation.
- Treats Lambda as strictly cheaper than always-on compute in every
  scenario, with no mention of the sustained-high-throughput crossover.
- Proposes Lambda for a workload requiring more than 30 minutes of
  continuous execution without acknowledging the 30-minute limit of
  default compute.

## Key Takeaways

- Invocation model determines failure handling: synchronous invocations
  push retry responsibility to the caller; asynchronous invocations
  retry automatically via an internal queue, and drop the event after
  that unless a dead-letter queue or on-failure destination is set;
  poll-based sources are mediated by Lambda's own managed poller.
- Cold starts come from the Init phase (runtime startup, module-level
  code) on a fresh execution environment; warm invocations reuse a
  frozen environment and skip straight to Invoke.
- Reserved concurrency is a bulkhead — guaranteeing and capping one
  function's share of the account's concurrency pool; provisioned
  concurrency is pre-warmed capacity that eliminates cold starts at the
  cost of continuous billing.
- Lambda's zero-idle-cost, scale-to-zero pricing wins for bursty or
  unpredictable traffic; a right-sized always-on fleet typically wins
  on cost at sustained, high, predictable throughput.
- A Lambda function assumes an IAM execution role automatically,
  obtaining temporary credentials with nothing embedded in its code —
  the same workload-identity principle as EC2 instance profiles,
  applied to a compute model with no persistent instance at all.

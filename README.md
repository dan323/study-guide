# Staff Engineering Interview Handbook

This is a technical handbook for senior engineers preparing for Staff Engineer
interviews at companies operating distributed systems at scale.

It is not a collection of interview flashcards. It is a textbook. Each
chapter derives its subject from the engineering problem that motivated it,
walks through why naive solutions break down under real constraints (network
partitions, clock skew, node failure, contention, cost), and only then names
and formalizes the accepted solution. The ordering is deliberate: an
interviewer at the Staff level is not testing whether you can recite that
Raft uses a randomized election timeout. They are testing whether you
understand why a distributed system needs leader election at all, what
happens when the mechanism fails, and what you would do differently given a
different set of constraints.

## Who this is for

You already know how to program. You have shipped production code, you
understand concurrency primitives (locks, threads, async I/O), and you can
reason about algorithmic complexity. What you likely have not had forced
practice with is:

- Reasoning about a system where the network itself is unreliable and you
  cannot distinguish a slow node from a dead one.
- Making explicit tradeoffs between consistency and availability under
  partition, and defending that choice in front of a room of principal
  engineers.
- Estimating capacity, cost, and failure modes for a system that does not
  exist yet, using only back-of-envelope math and domain judgment.
- Communicating a technical decision to stakeholders who disagree with you,
  and driving the org toward consensus without formal authority.

This handbook is built around closing exactly those gaps.

## How to use this repository

Read chapters in order within each numbered directory. Directories are
ordered roughly by dependency: distributed systems fundamentals before
messaging, messaging before case studies, case studies last because they
require everything before them.

Each chapter is self-contained enough to reference during an interview
review, but is written assuming you have read what came before it in the
same directory.

<a id="fig-handbook-section-dependencies"></a>
**Figure 0.0.1: dependency order between the handbook's sections**

```mermaid
flowchart TD
    DS["01 Distributed Systems<br/>(foundations)"] --> MSG["02 Messaging"]
    DS --> DB["03 Databases"]
    DS --> NET["04 Networking"]
    MSG --> SD["05 System Design"]
    DB --> SD
    NET --> SD
    SD --> CLOUD["06 Cloud"]
    SD --> K8S["07 Kubernetes"]
    CLOUD --> OBS["08 Observability"]
    K8S --> OBS
    OBS --> SEC["09 Security"]
    SEC --> CASE["10 Case Studies"]
    CASE --> STAFF["11 Staff Interview"]
```

## Repository structure

| Directory                 | Subject                                                                                                                                                                                                                                                                  |
|---------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `01-distributed-systems/` | Processes, threads, networking, failure models, CAP/PACELC, consensus, replication, partitioning, clocks                                                                                                                                                                 |
| `02-messaging/`           | Queues, pub/sub, Kafka, RabbitMQ, SQS, delivery semantics, outbox/inbox/saga, CQRS, event sourcing                                                                                                                                                                       |
| `03-databases/`           | ACID/BASE, MVCC, isolation levels, locking, replication, partitioning, PostgreSQL, Redis, Elasticsearch, MongoDB, Cassandra, ClickHouse                                                                                                                                  |
| `04-networking/`          | TCP/UDP, TLS, HTTP/1.1/2/3, gRPC, REST, DNS, CDN, load balancers, reverse proxies, connection pooling                                                                                                                                                                    |
| `05-system-design/`       | Interview methodology, capacity estimation, API design, caching, rate limiting, circuit breakers, deployment strategies                                                                                                                                                  |
| `06-cloud/`               | AWS primitives: IAM, EC2, S3, RDS/Aurora, Lambda, SQS/SNS, Kinesis, CloudFront, ECS/EKS — followed by GCP and Azure chapters mapping the same concepts onto each platform's equivalents and naming                                                                       |
| `07-kubernetes/`          | Pods, Deployments, Services, Ingress, StatefulSets, DaemonSets, Jobs, volumes, autoscaling, networking                                                                                                                                                                   |
| `08-observability/`       | Logging, metrics, tracing, Prometheus, Grafana, OpenTelemetry, Jaeger, SLIs/SLOs/SLAs                                                                                                                                                                                    |
| `09-security/`            | OAuth, OIDC, JWT, mTLS, secrets management, encryption, PCI, GDPR, authn/authz                                                                                                                                                                                           |
| `10-case-studies/`        | Full system designs: a microblogging/social feed platform, a mobile messaging platform, a ride-hailing platform, a video-sharing platform, a cloud file storage/sync platform, expense management, payments, ad platform, notifications, metrics platform, feature flags |
| `11-staff-interview/`     | What differentiates a Staff interview from a Senior interview: architecture reviews, driving consensus, tradeoff communication, migrations, incident response, postmortems, org design                                                                                   |
| `12-figure-index/`        | Every code example and diagram in the handbook, indexed by language (for examples) and by section (for diagrams), with hyperlinks back to each one                                                                                                                       |
| `assets/`                 | Shared diagrams and images referenced by chapters                                                                                                                                                                                                                        |

See [ROADMAP.md](ROADMAP.md) for what is written, in progress, and planned.
See [GLOSSARY.md](GLOSSARY.md) for terminology introduced across chapters.
See [12-figure-index/README.md](12-figure-index/README.md) for every code
example and diagram, indexed and linked.

## Conventions used throughout

- **Mermaid diagrams** are used for architecture, sequence, and state-machine
  diagrams. They render natively on GitHub.
- **Code examples** are shown in whichever of Python, Go, Java, Kotlin, or
  TypeScript best fits the concept — not all five for every example.
- **Comparison tables** are used whenever two technologies solve overlapping
  problems (Kafka vs RabbitMQ, Redis vs Memcached, Postgres vs Cassandra,
  REST vs gRPC, Kubernetes vs ECS) so the tradeoff is explicit rather than
  implied.
- Every chapter ends with **Common Interview Questions**, **Staff-level
  Follow-ups**, **Common Mistakes**, **Red Flags**, and **Key Takeaways**.

## Status

This handbook is under active construction. Chapters are added one at a
time, in depth, rather than stubbed out in bulk. Track progress in
[ROADMAP.md](ROADMAP.md).

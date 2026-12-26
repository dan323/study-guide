# Identity and Access Management (IAM)

## Motivation

Every other chapter in this section assumes a working answer to one
question: when a piece of code — a person at a terminal, an EC2 instance,
a Lambda function, a CI pipeline — calls a cloud API, how does the
provider decide whether that call is allowed? Get this wrong and every
other control you build (network isolation, encryption, careful service
boundaries) sits behind a door anyone can open. IAM is AWS's answer:
a system for deciding, per API call, whether a **principal** (who is
calling) is permitted to perform an **action** (what they're trying to
do) on a **resource** (what they're trying to do it to). It is not
optional infrastructure you bolt on for compliance later — it is the
authorization layer every other AWS service calls into on every single
request, and a Staff engineer is expected to reason about it with the
same precision as they reason about consensus or replication, because
a permissive IAM policy has the same blast-radius shape as an open
network port: it doesn't cause an incident on its own, but it turns
every other vulnerability into a worse one.

## Intuition

Think of an office building. A **badge** identifies who you are — that's
a principal. What the badge actually opens is a separate question,
answered by a **rule the building manages centrally**: "badges in group
Engineering open floors 2-4," "badge #4471 additionally opens the server
room." That central rule is a **policy**, and critically, it is not
attached to the door — it is attached to the badge (or, for some doors,
attached to the door itself, as a guest list the door maintains
independently of what any individual badge says). A **visitor badge**
that a host issues at the front desk, valid only for today and only for
the floor the host is on, is a **temporary role**: nobody had to
provision a permanent badge for the visitor, and the access evaporates
on its own at the end of the day whether or not anyone remembers to
revoke it. And above every individual manager's door rules sits a
**building-wide policy** — "no badge, including the CEO's, opens the
roof access door after a hurricane warning" — that overrides every
local decision underneath it. That's the shape of IAM: principals,
policies attached to identities or to resources, temporary credentials
that expire by construction rather than by someone remembering to revoke
them, and an organization-wide ceiling that no individual account can
grant its way around.

## Deep explanation

### Principals: users, roles, and why long-lived credentials are a liability

An **IAM user** represents a persistent identity — a person or an
application — with credentials (a password for console access, an
access key pair for programmatic access) that remain valid until someone
explicitly rotates or revokes them. That permanence is precisely the
problem: a leaked access key belonging to an IAM user is valid
indefinitely, works from anywhere, and grants whatever that user's
policies allow, with no built-in expiry to bound the damage while the
leak goes undetected.

An **IAM role** has no credentials of its own at all. Instead, a
principal (a person, an application, another AWS service) **assumes**
the role via AWS's Security Token Service (STS), which issues a
short-lived set of temporary credentials — typically valid for anywhere
from 15 minutes to a few hours — scoped to exactly the role's permission
policy. When those credentials expire, they simply stop working; there
is nothing to leak that remains dangerous past that window, and nothing
to remember to rotate.

<a id="fig-iam-user-vs-role-credentials"></a>
**Figure 6.1.1: a long-lived IAM user access key vs. a role's short-lived, auto-expiring STS credentials**

```mermaid
flowchart TD
    subgraph "IAM User (long-lived)"
        U["IAM User"] -->|"issued once"| K["Access key pair<br/>valid indefinitely<br/>until manually rotated"]
        K -->|"leaked key"| Risk["Usable by anyone,<br/>from anywhere,<br/>until someone notices"]
    end
    subgraph "IAM Role (temporary)"
        P["Principal<br/>(EC2 instance, Lambda,<br/>federated user)"] -->|"sts:AssumeRole"| STS["AWS STS"]
        STS -->|"issues"| T["Temporary credentials<br/>expire in 15min-hours"]
        T -->|"leaked credentials"| Bound["Usable only until<br/>the built-in expiry,<br/>whether or not anyone notices"]
    end
```

This is why the practical default in a mature AWS account is: **no
long-lived IAM user credentials for workloads at all.** EC2 instances,
Lambda functions, ECS tasks, and CI pipelines assume roles and receive
temporary credentials automatically — human operators use roles too,
assumed through federated single sign-on rather than IAM user passwords.
IAM users with access keys are reserved for the narrow cases that
genuinely can't assume a role (some third-party tools, break-glass
accounts), and even there, access key rotation and usage auditing become
mandatory operational overhead that role-based access simply doesn't
require.

### Policies: JSON documents evaluated per request, not per-door ACL entries

An IAM policy is a JSON document with one or more **statements**, each
specifying an `Effect` (`Allow` or `Deny`), one or more `Action`s (the
API calls the statement covers, e.g. `s3:GetObject`), one or more
`Resource`s (which specific resources, identified by ARN, the statement
applies to), and optionally a `Condition` (extra constraints — source IP
range, whether the request was made over TLS, the time of day, tags on
the resource).

```
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:PutObject"],
      "Resource": "arn:aws:s3:::orders-bucket/*",
      "Condition": {
        "Bool": { "aws:SecureTransport": "true" }
      }
    }
  ]
}
```

Policies attach in one of two fundamentally different places, and
conflating them is a common source of confusion:

- **Identity-based policies** attach to a user, group, or role, and
  answer "what can this principal do." This is the familiar case.
- **Resource-based policies** attach directly to a resource — most
  commonly an S3 bucket policy, an SQS queue policy, or a KMS key
  policy — and answer "who can act on this resource," independent of
  what that caller's own identity-based policy says. This is what
  makes cross-account and public access possible without ever touching
  the calling principal's own account: the resource itself carries a
  guest list.

### Policy evaluation: default deny, and an explicit deny always wins

Every request that isn't the account root user starts from an implicit
**default deny** — if no policy statement explicitly allows the action,
it's rejected. On top of that default, AWS evaluates every applicable
policy (identity-based, resource-based, permission boundary, and any
organization-level Service Control Policy) and combines them with one
rule that overrides everything else: **an explicit `Deny` in any
applicable policy wins, full stop**, regardless of how many `Allow`
statements exist elsewhere.

<a id="fig-iam-policy-evaluation-order"></a>
**Figure 6.1.2: IAM's policy evaluation order — explicit deny always wins, and cross-account access needs an allow on both sides**

```mermaid
flowchart TD
    Start["Request: principal calls action on resource"] --> Deny{"Any applicable policy has\nan explicit Deny?"}
    Deny -->|"yes"| Reject["Request denied"]
    Deny -->|"no"| SCP{"Within the org's SCP\nboundary (if any)?"}
    SCP -->|"no"| Reject
    SCP -->|"yes"| Account{"Principal and resource\nin the same account?"}
    Account -->|"yes"| Either{"Identity-based OR\nresource-based policy allows it?"}
    Either -->|"no"| Reject
    Either -->|"yes"| Allow["Request allowed"]
    Account -->|"no"| Identity{"Identity-based policy\nallows it?"}
    Identity -->|"no"| Reject
    Identity -->|"yes"| ResourcePolicy{"Resource-based policy\nalso allows it?"}
    ResourcePolicy -->|"no"| Reject
    ResourcePolicy -->|"yes"| Allow
```

The diagram is a simplification in two ways. Permission boundaries and
session policies can further cap what an identity-based policy grants,
and a few resource types are stricter even within one account: a role's
trust policy must permit the access itself, and access to a KMS key must
come from its key policy (directly, or by letting IAM policies grant it) or
from a KMS grant on the key.

Two consequences fall directly out of this evaluation order, and both
show up repeatedly as interview questions and real production
incidents:

1. Adding an explicit `Deny` statement is the only reliable way to
   guarantee a principal can never perform an action, even if some
   other policy — including one added later by someone unaware of the
   deny — tries to allow it. This is why guardrail policies (for a
   break-glass restriction, a compliance boundary) are written as
   explicit denies rather than by simply omitting an allow.
2. **Cross-account access requires an `Allow` on both sides of the
   boundary**: the calling principal's own identity-based policy must
   allow the action, *and* the target resource's resource-based policy
   (or, for assuming a role in another account, that role's trust
   policy) must independently allow that specific external principal.
   Granting only one side is a frequent debugging trap — the request
   fails with an access-denied error that may not say which side is
   missing the grant (newer messages often name the policy type, but
   not every service does).

### AssumeRole and trust policies: the mechanism behind temporary, cross-account access

A role carries two separate policies that are easy to conflate:

- A **trust policy** (formally, the role's assume-role policy document)
  specifies *who is allowed to assume this role* — which AWS accounts,
  IAM users, roles, or federated identity providers can call
  `sts:AssumeRole` against it.
- A **permission policy** specifies *what the role can do once
  assumed* — the ordinary `Allow`/`Deny` statements described above.

This split is what makes cross-account access safe and explicit: Account
B's role trusts Account A's specific role via its trust policy, Account
A's principal calls `sts:AssumeRole`, and STS — after checking both the
trust policy on B's side and A's own identity-based policy permitting
the assume-role call — issues temporary credentials scoped to exactly
what B's role's permission policy allows. Neither account ever shares
long-lived credentials with the other.

<a id="fig-iam-cross-account-assume-role"></a>
**Figure 6.1.3: cross-account access via AssumeRole — Account A's principal never receives a standing credential from Account B**

```mermaid
sequenceDiagram
    participant P as Principal (Account A)
    participant STS as AWS STS
    participant Role as Role in Account B<br/>(trust policy allows Account A)
    participant Svc as AWS service in Account B

    P->>STS: sts:AssumeRole(RoleArn=B's role)
    STS->>Role: check trust policy: does it trust Account A's principal?
    Role-->>STS: yes
    STS-->>P: temporary credentials (expire in ~1hr)
    P->>Svc: call action using temporary credentials
    Svc->>Svc: evaluate B's role's permission policy
    Svc-->>P: response (allowed only within that policy's scope)
```

This exact pattern — a central account holding a role that other
accounts' pipelines assume — is how most real AWS organizations
implement centralized logging, security tooling, and CI/CD deployment
access across dozens or hundreds of member accounts, without ever
distributing a durable credential that outlives the single deployment it
was assumed for.

<a id="fig-python-sts-assume-role"></a>
**Example 6.1.1: Python — assuming a cross-account role with boto3 and using the resulting temporary credentials**

```python
import boto3

sts = boto3.client("sts")

response = sts.assume_role(
    RoleArn="arn:aws:iam::222222222222:role/deploy-pipeline-role",
    RoleSessionName="ci-deploy-session",
    DurationSeconds=900,  # 15 minutes: only as long as this job needs
)

creds = response["Credentials"]

s3 = boto3.client(
    "s3",
    aws_access_key_id=creds["AccessKeyId"],
    aws_secret_access_key=creds["SecretAccessKey"],
    aws_session_token=creds["SessionToken"],
)

# Scoped to exactly what the assumed role's permission policy allows -
# nothing more, and only until DurationSeconds elapses.
s3.put_object(Bucket="deploy-artifacts", Key="build-42.tar.gz", Body=b"...")
```

### Least privilege, permission boundaries, and Service Control Policies

**Least privilege** — granting a principal exactly the actions and
resources it needs and nothing more — is the organizing principle behind
every mechanism above, and the most commonly violated one in practice.
A policy statement like `"Action": "*", "Resource": "*"` is
syntactically valid and depressingly common in early-stage systems,
because it always works and never produces an access-denied error
during development. The cost shows up later, identically in shape to
section 05 chapter 7's bulkhead pattern: a bulkhead limits how much of a
system's resources one failing dependency can consume, and a
narrowly-scoped IAM policy limits how much of an account one compromised
credential can reach. A wildcard policy is the access-control equivalent
of putting every dependency in one unbounded thread pool — the blast
radius of a single compromise becomes the entire account instead of one
resource.

Two mechanisms exist specifically to enforce least privilege at scale,
above the level of any single hand-written policy:

- A **permission boundary** is a policy attached to a user or role that
  sets the *maximum* permissions that identity's own policies can ever
  grant, regardless of what those policies say — it doesn't grant
  anything by itself, it only caps. This lets a platform team safely
  delegate "create your own IAM roles" to individual product teams:
  every role they create, no matter how broad they write its
  permissions, is capped by the boundary, so a team can't accidentally
  (or deliberately) create a role that escalates past what the platform
  team intended.
- A **Service Control Policy (SCP)**, applied at the AWS Organizations
  level to an entire account or organizational unit, works the same way
  but organization-wide: it never grants permissions, it only restricts
  the maximum permissions available to principals in the member accounts
  underneath it, including each member account's root user. It does
  **not** restrict the organization's management account or
  service-linked roles, which is why workloads should not run in the
  management account. An SCP denying `ec2:RunInstances` outside a
  specific set of approved regions, for example, makes it structurally
  impossible for any IAM policy in any member account under that SCP to
  grant that action back, closing off an entire category of
  misconfiguration at the organizational root rather than relying on
  every individual account to get its own policies right.

### Workload identity: instance profiles and IRSA, or why credentials should never live in code

The last piece is how a running workload — not a human — gets its
temporary credentials without a person ever typing an access key into a
config file or baking one into a container image. On EC2, an **instance
profile** attaches a role to the instance itself; the instance's
metadata service serves temporary, auto-rotating credentials for that
role to anything running on it, with no key ever stored on disk. In
EKS, **IAM Roles for Service Accounts (IRSA)** does the equivalent at
the pod level, using a Kubernetes service account's OIDC token to
assume an IAM role scoped to that specific workload, rather than every
pod on a node sharing the node's own broader instance role. IRSA alone
does not close that path: pods can still reach the node role through the
instance metadata service unless you also restrict their access to it.
Either way,
the goal is the same one motivating the role-over-user default above:
eliminate the class of incident where a credential was checked into a
git repository, embedded in an AMI, or left in a CI log, by ensuring
there was never a durable, copyable credential to leak in the first
place.

## Tradeoffs

| Mechanism | Grants or restricts? | Scope | Primary use |
|---|---|---|---|
| IAM user + access key | Grants | Single account | Legacy/third-party tools that can't assume a role; avoid for workloads |
| IAM role (assumed) | Grants (temporarily) | Single or cross-account | Default for humans (via federation) and all workloads |
| Identity-based policy | Grants | Attached to a user/role/group | "What can this principal do" |
| Resource-based policy | Grants | Attached to a resource | "Who can reach this specific resource," including cross-account/public |
| Permission boundary | Restricts (caps) | One user or role | Safe self-service role creation without privilege escalation |
| Service Control Policy | Restricts (caps) | Account or org unit | Organization-wide guardrails no member account can override |

## When you would NOT hand-write fine-grained policies from scratch

Least privilege is the right target state, but writing a bespoke,
minimal JSON policy for every role from a blank page is expensive
engineering time that isn't always warranted. AWS-managed policies
(broad, AWS-maintained policies like `ReadOnlyAccess` or
service-specific ones like `AmazonS3ReadOnlyAccess`) are a reasonable
starting point for early-stage systems, individual sandbox/development
accounts, or prototyping, where the cost of over-permissioning is low
and bounded (a personal dev account, not shared production
infrastructure) and the engineering time saved is real. The mistake is
treating that starting point as a permanent state in a production
account: the standard trajectory is to start broad to move fast, then
narrow permissions down as a workload's actual access pattern becomes
known — using tools like IAM Access Analyzer, which observes what a
role's credentials are actually used for and proposes a
minimally-scoped policy from real usage, rather than never revisiting
the original broad grant at all.

## Common Interview Questions

- What's the difference between an IAM user and an IAM role, and why do
  temporary credentials matter for blast radius?
- Explain identity-based vs. resource-based policies — why does S3
  cross-account/public access need the latter?
- Walk through IAM's policy evaluation order. What happens when an
  identity-based policy allows an action but a resource-based policy
  doesn't?
- What's the difference between a trust policy and a permission policy
  on an IAM role?
- What's the difference between a permission boundary and a Service
  Control Policy?

## Staff-level Follow-ups

- "A production incident traced back to an IAM policy with
  `Resource: "*"`. How would you redesign the access model for this
  team, and how would you roll out the tightened policy without
  breaking their existing workloads?"
- "Design the IAM structure for an organization with 50 AWS accounts, a
  central security-tooling account, and application teams that need to
  self-serve create IAM roles without being able to escalate their own
  privileges."
- "A cross-account S3 access request is failing with access denied, and
  both engineers insist their own account's policy is correct. Walk
  through how you'd diagnose which side is missing the grant."
- "When would you reach for a Service Control Policy instead of just
  writing tighter IAM policies in each affected account?"

## Common Mistakes

- Using long-lived IAM user access keys for a workload (EC2, Lambda,
  CI) instead of a role, leaving a credential that doesn't expire on
  its own if leaked.
- Writing `"Action": "*", "Resource": "*"` policies during development
  and never narrowing them before production.
- Granting only one side of a cross-account access request (identity
  policy or resource policy, but not both) and being unable to explain
  the resulting access-denied error.
- Confusing a role's trust policy (who can assume it) with its
  permission policy (what it can do once assumed).
- Treating a permission boundary as something that grants access, when
  it only ever restricts the maximum an identity's own policies can
  grant.

## Red Flags

- Cannot explain why an explicit `Deny` overrides every `Allow`,
  anywhere in the evaluated policy set.
- Cannot articulate the difference between identity-based and
  resource-based policies.
- Defaults to IAM users with access keys for workload credentials
  without acknowledging the rotation/leak-exposure cost versus roles.
- Proposes an access-control design with no mention of least privilege
  or blast radius.
- Cannot explain what an SCP restricts versus what it's incapable of
  granting.

## Key Takeaways

- IAM decides, per API call, whether a principal can perform an action
  on a resource; every other AWS service defers to it.
- Roles issue short-lived, auto-expiring credentials via STS; IAM users
  hold long-lived credentials that stay dangerous indefinitely if
  leaked — prefer roles for every workload.
- Identity-based policies say what a principal can do; resource-based
  policies say who can reach a resource; cross-account access requires
  an `Allow` on both sides.
- An explicit `Deny`, anywhere in the applicable policy set, always
  wins over any `Allow` — the only mechanism that reliably guarantees
  an action is blocked.
- Permission boundaries cap what one identity's own policies can grant;
  Service Control Policies cap what every identity in a member account
  or organizational unit can be granted (not the management account or
  service-linked roles) — neither grants access on its own.
- Least privilege bounds blast radius the same way a bulkhead bounds a
  failing dependency's resource consumption (section 05 chapter 7);
  starting broad to move fast is a reasonable early-stage tradeoff only
  if the policy is deliberately narrowed later, not left in place.

# Volumes and Persistent Storage

## Motivation

A container's writable layer is discarded when the container is replaced,
and chapter 1 established that replacement is the normal case. Anything
worth keeping — a database's files, an upload, even a cache that is
expensive to rebuild — has to live outside that layer. The harder part is
that "a disk" means something different on every cloud and every
datacenter, while an application manifest should not have to name a
specific cloud volume ID. Kubernetes solves this by separating the
*request* for storage from the *provision* of it.

## Intuition

The container filesystem is a whiteboard in a meeting room: useful during
the meeting, wiped afterward. A persistent volume is a rented storage
unit. You don't pick the unit yourself; you fill in a form saying "10 cubic
metres, climate controlled" (the claim), the company assigns or builds one
matching it (the volume), and which grade of unit is on offer is set by
their price list (the storage class). Moving offices doesn't empty the
unit.

## Deep explanation

### Volume lifetimes

A **volume** is a directory made available to a Pod's containers. What
differs between types is how long the data lives.

| Type | Lifetime | Typical use |
|---|---|---|
| `emptyDir` | The Pod | Scratch space, sharing files between a sidecar and the app |
| `configMap`, `secret` | Projected from API objects | Configuration and credentials |
| `hostPath` | The node's filesystem | Node agents (chapter 3's DaemonSets) |
| `persistentVolumeClaim` | Independent of any Pod | Durable data |

An `emptyDir` survives a container crash but not Pod deletion or
eviction. `hostPath` ties a Pod's data to one node and exposes the host
filesystem, which is a security risk that admission policy should block
for ordinary workloads.

Mounted ConfigMaps and Secrets are updated eventually after the object
changes, but environment variables and `subPath` mounts are not, and the
application still has to notice the new file. Secrets are base64-encoded,
which is not encryption. Secrets kept in Kubernetes need both encryption at
rest for `etcd` and least-privilege RBAC, because neither does the other's
job. An external secret manager can be the source of truth, but if it syncs
values into Kubernetes Secrets the same protections still apply.

### PersistentVolume, Claim, and StorageClass

Three objects divide the responsibility:

- A **PersistentVolume (PV)** is an actual piece of storage known to the
  cluster.
- A **PersistentVolumeClaim (PVC)** is a namespaced request: size, access
  mode, class.
- A **StorageClass** describes how to create volumes on demand: which
  driver, which disk type, what happens on deletion.

With **dynamic provisioning**, creating a claim causes a **CSI** (Container
Storage Interface) driver to create the backing disk and a matching PV. It
is the reconciliation loop again: the claim declares, the driver makes it
real.

<a id="fig-dynamic-provisioning"></a>
**Figure 7.5.1: dynamic provisioning — a claim plus a StorageClass produces a real disk and a bound PersistentVolume**

```mermaid
sequenceDiagram
    participant U as User
    participant K as API server
    participant D as CSI driver
    participant C as Cloud or storage backend
    U->>K: create PVC (100Gi, class fast-ssd)
    U->>K: create Pod referencing the PVC
    D->>K: sees unbound claim
    D->>C: create volume
    C-->>D: volume ID
    D->>K: create PV and bind to PVC
    D->>C: attach volume to the Pod's node
```

### Access modes

| Mode | Meaning |
|---|---|
| `ReadWriteOnce` | Read-write by a single **node** |
| `ReadOnlyMany` | Read-only by many nodes |
| `ReadWriteMany` | Read-write by many nodes |
| `ReadWriteOncePod` | Read-write by a single **Pod** |

Access modes are mainly used to match claims to volumes and are not write
protection: for data that must not change, mount it `readOnly` and enforce
that in the storage backend too.

Another trap is that `ReadWriteOnce` is per node, so two Pods on the same node
can both mount it. Block storage (EBS, Persistent Disk) is generally
single-node; many writers need a file system service (EFS, Filestore,
CephFS), with different latency and locking behavior. A single-replica
Deployment holding a `ReadWriteOnce` disk can deadlock its own rolling
update: the new Pod lands on another node and cannot attach until the old
one releases, while the old one isn't removed until the new one is Ready.
The `Recreate` strategy avoids it at the price of downtime.

### Zones bind storage to scheduling

A cloud block volume usually exists in one availability zone, and only
nodes in that zone can attach it. If the volume is created the moment the
claim is, it may land in a zone where the Pod can't be scheduled.
`volumeBindingMode: WaitForFirstConsumer` delays creation until a Pod is
scheduled, so the disk follows the Pod. From then on the Pod is pinned to
that zone: a zone outage is not survived by rescheduling, only by
replication across zones at the application level.

<a id="fig-zonal-volume-affinity"></a>
**Figure 7.5.2: a zonal volume pins its Pod to one zone, so surviving zone loss requires application-level replication**

```mermaid
flowchart TD
    subgraph ZA["Zone A"]
        NA["Node A"] --- VA["Volume (zone A)"]
    end
    subgraph ZB["Zone B"]
        NB["Node B"]
    end
    VA -.->|"cannot attach"| NB
```

### Reclaim, resize, and snapshots

A PV's **reclaim policy** decides what happens when its claim is deleted.
`Delete`, the usual default for dynamically provisioned volumes, destroys
the underlying disk. `Retain` keeps it for manual recovery. Use `Retain`
for anything you cannot regenerate. Volumes can be expanded if the class
allows it, but not shrunk. `VolumeSnapshot` objects give point-in-time
copies, but how consistent they are depends on the storage driver and
backend: some give a crash-consistent image, others copy files while they
change. Check the guarantee, quiesce the application if it is needed —
and a snapshot is not a backup until a restore has been tested.

<a id="fig-reclaim-policy"></a>
**Figure 7.5.3: the reclaim policy decides whether deleting a claim destroys the data**

```mermaid
flowchart LR
    Del["PVC deleted"] --> Policy{"PV reclaim policy"}
    Policy -->|"Delete"| Gone["Disk destroyed"]
    Policy -->|"Retain"| Kept["Disk kept,<br/>PV marked Released"]
```

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Network block volume | Survives node loss, reattaches | Network latency; zonal |
| Local NVMe volume | Lowest latency, high IOPS | Data lost with the node; replication required |
| Shared file system | Many writers | Higher latency, weaker fit for databases |
| `Delete` reclaim | No orphaned disks | One mistaken delete loses data |
| `Retain` reclaim | Recoverable | Manual cleanup and ongoing cost |

## When you would NOT reach for persistent volumes

If the data is objects — uploads, media, reports — use object storage
(section 06 chapter 2's S3) and keep the Pods stateless. It is shared,
regional, and needs no attach step. Relational data usually belongs in a
managed database. And for data that is cheap to rebuild, `emptyDir` is
simpler and faster to operate.

## Common Interview Questions

- What is the difference between a PV, a PVC, and a StorageClass?
- What happens to an `emptyDir` when a container crashes? When the Pod is
  deleted?
- Does `ReadWriteOnce` mean only one Pod can use the volume?
- Are Kubernetes Secrets encrypted?

## Staff-level Follow-ups

- "A Pod is stuck Pending after its node's zone failed. Explain why, and
  what design would have avoided the outage."
- "A rolling update of a single-replica service with a disk hangs.
  Diagnose it and give two fixes."
- "Someone deleted a namespace and a production disk vanished with it.
  Which settings and process changes prevent a recurrence?"
- "Compare local NVMe with network block storage for a Cassandra cluster
  (section 03 chapter 10)."

## Common Mistakes

- Leaving the `Delete` reclaim policy on irreplaceable data.
- Assuming persistent means highly available or backed up.
- Reading `ReadWriteOnce` as one-Pod access.
- Treating base64 as protection for secrets.
- Storing user uploads on a volume shared by every replica.

## Red Flags

- Writes important data to the container filesystem.
- Cannot explain why a volume restricts where a Pod can run.
- Believes snapshots alone are a tested recovery plan.

## Key Takeaways

- Claims express what is needed; StorageClasses and CSI drivers decide
  how it is provided.
- `emptyDir` lives with the Pod; a PersistentVolume lives independently.
- Zonal volumes constrain scheduling, so cross-zone durability comes from
  replication.
- Check the reclaim policy before trusting a volume with data.

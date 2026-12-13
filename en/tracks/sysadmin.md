# Linux System Administration — Middle–Senior Level

A file for those who want to administer Linux servers confidently: not just "know the commands", but understand how the system works, quickly diagnose problems under pressure and build reliable, secure and reproducible infrastructure. The basics for developers (permissions, processes, systemd, basic diagnostics) are in [[devops]], networking — in [[networking]], containers and Kubernetes — in [[devops-sre]]. Each term is explained in parentheses at first use.

## The role and expectations

A modern Linux system administrator is more often an **infrastructure engineer**: servers are described as code (Ansible, Terraform), and manual configuration "over SSH" is an exception reserved for diagnostics. But the foundation — understanding the kernel, processes, memory, disks and the network — remains what sets a strong specialist apart: it's exactly what's needed when "everything is down and nobody knows why".

| Area | Middle | Senior |
|---|---|---|
| Diagnostics | finds the cause of typical problems (disk, memory, a service won't start) | systematically investigates complex performance and stability problems using a methodology, uses perf/eBPF |
| Storage | LVM, RAID, file systems, expanding disks | designs storage for load and fault tolerance, understands the whole I/O path |
| Network | configures interfaces, routes, the firewall | kernel tuning, complex topologies, packet analysis |
| Security | hardening by checklist, updates, SSH | an access model for the organization, auditing, compliance with standards, incident response |
| Automation | writes Ansible roles and scripts | builds a managed server fleet: images, configuration, updates, inventory |
| Reliability | backups, monitoring | DR plans with tested recovery, capacity planning |

---

## 1. System boot

```
UEFI/BIOS → bootloader (GRUB) → kernel + initramfs → systemd (PID 1) → targets → services
```

1. **UEFI** (the modern replacement for BIOS) initializes the hardware and launches the bootloader from the EFI partition.
2. **GRUB** — the bootloader: lets you choose the kernel and parameters, loads the kernel and the **initramfs** into memory.
3. **initramfs** — a temporary minimal in-memory file system with the drivers and utilities needed to find and mount the real root partition (which may be on LVM, RAID, an encrypted disk).
4. The **kernel** mounts the root file system and starts **systemd** — the first process (PID 1), the ancestor of all others.
5. systemd starts services according to a **target** (a set of units describing a system state: `multi-user.target` — an ordinary server, `graphical.target`, `rescue.target`).

**Recovering a system that won't boot:**
- In the GRUB menu, edit the kernel line and add `systemd.unit=rescue.target` (single-user mode with basic services) or `systemd.unit=emergency.target` (the bare minimum, root read-only).
- Common causes: an error in `/etc/fstab` (the system waits for a non-existent disk — the `nofail` option for non-critical disks helps), a full root partition, a broken kernel update (choose the previous kernel in GRUB).
- Booting from a live image and `chroot`-ing into the installed system is the universal way to fix the bootloader, initramfs or fstab.

`systemd-analyze blame` and `systemd-analyze critical-chain` show which services slow down the boot.

---

## 2. systemd in more depth

### Unit types

| Type | Purpose |
|---|---|
| `.service` | a service (process) |
| `.socket` | a socket: systemd listens on a port and starts the service on the first connection |
| `.timer` | scheduled execution (a replacement for cron) |
| `.mount` / `.automount` | mount points |
| `.target` | a group of units, a synchronization point |
| `.path` | execution when a file changes |

### A production-ready unit file

```ini
# /etc/systemd/system/orders-api.service
# In unit files, a comment goes only on its own line: systemd will read "Key=value  # text" as part of the value.
[Unit]
Description=Orders API
Wants=network-online.target
# After is only the startup order; Wants/Requires is the dependency itself
After=network-online.target
# no more than 5 restarts within 300 seconds — then stop trying
StartLimitIntervalSec=300
StartLimitBurst=5

[Service]
# the application itself notifies systemd that it's ready (sd_notify)
Type=notify
User=orders
Group=orders
WorkingDirectory=/opt/orders
# environment variables from a file (permissions 600!)
EnvironmentFile=/etc/orders/env
ExecStart=/opt/orders/.venv/bin/gunicorn app.main:app -k uvicorn.workers.UvicornWorker -w 4 -b 127.0.0.1:8000
ExecReload=/bin/kill -HUP $MAINPID
Restart=on-failure
RestartSec=5s
# time for a graceful shutdown, then SIGKILL
TimeoutStopSec=30

# --- resource limits (cgroups v2) ---
# exceeding it — an OOM kill within the service's group
MemoryMax=1G
# no more than 2 cores
CPUQuota=200%
# protection against a fork bomb
TasksMax=512
# the open files limit (instead of ulimit)
LimitNOFILE=65536

# --- isolation (sandboxing) ---
# the process can't gain more privileges (via setuid)
NoNewPrivileges=true
# the whole file system is read-only...
ProtectSystem=strict
# ...except for what's explicitly allowed
ReadWritePaths=/var/lib/orders
ProtectHome=true
# its own isolated /tmp
PrivateTmp=true
PrivateDevices=true
ProtectKernelTunables=true
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
# an empty value — drop all capabilities
CapabilityBoundingSet=

[Install]
WantedBy=multi-user.target
```

- **Dependencies**: `Requires=` — a hard one (if the dependency fails, stop this unit too), `Wants=` — a soft one. `After=`/`Before=` set only the startup **order** and have nothing to do with the dependency — a common mistake: `After=postgresql.service` without `Wants=` won't start PostgreSQL.
- **Type**: `simple`/`exec` — ready right after starting; `notify` — the application explicitly reports readiness; `forking` — for old daemons that go into the background; `oneshot` — a one-off task.
- `systemd-analyze security orders-api` assesses how isolated a service is and suggests which options to add.
- After changing a unit — `systemctl daemon-reload`. Changes on top of packaged units — via `systemctl edit <unit>` (creates an override file in `/etc/systemd/system/<unit>.d/`), not by editing the file in `/usr/lib/systemd/`, which will be overwritten when the package is updated.

### Timers instead of cron

```ini
# /etc/systemd/system/backup.timer
[Timer]
OnCalendar=*-*-* 03:00:00
# a random spread so hundreds of servers don't start the backup in the same second
RandomizedDelaySec=15min
# if the server was off at 03:00 — run it when it's turned on
Persistent=true

[Install]
WantedBy=timers.target
```

Advantages over cron: logs in journald, resource limits and isolation as for a service, dependencies, protection against parallel runs (if the service is already running, a second one won't start). `systemctl list-timers` — all timers and the time of their next run.

### journald

```bash
journalctl -u orders-api -f                         # the service's logs in real time
journalctl -u orders-api --since "1 hour ago" -p err  # only errors over the last hour
journalctl -b -1 -p warning                         # warnings from the PREVIOUS boot (why did the server reboot?)
journalctl -k                                        # kernel messages
journalctl --disk-usage                              # how much space the logs take
```

By default, on some distributions the journal is kept only in memory and disappears on reboot — to persist it, you need `Storage=persistent` in `/etc/systemd/journald.conf` (or an existing `/var/log/journal` directory). Size limits — `SystemMaxUse=`.

---

## 3. Processes

### Process states

| Code | State | Meaning |
|---|---|---|
| R | running / runnable | running or ready to run |
| S | interruptible sleep | waiting for an event (network, timer) — the normal state of most processes |
| D | uninterruptible sleep | waiting for kernel I/O (disk, NFS); **doesn't respond even to SIGKILL** |
| Z | zombie | has exited, but the parent hasn't yet read its exit code |
| T | stopped | stopped (SIGSTOP, a debugger) |

- **Zombies** consume no resources apart from an entry in the process table, and they can't be killed — they're already dead. The parent that doesn't call `wait()` is to blame. Cured by fixing or restarting the parent. Many zombies in a container are a sign that the application runs as PID 1 and doesn't "reap" orphaned processes (the solution — `tini` or `--init` in Docker).
- Processes in the **D** state often point to a storage problem: a hung NFS mount, a dying disk.

### Load average — a common misconception

`uptime` shows three numbers — the average load over 1, 5 and 15 minutes. In Linux, this is the average number of processes in the **R (running or waiting for a CPU) plus D (waiting for disk I/O)** states. Therefore:
- A load average of 16 on a 16-core server isn't necessarily a problem; on a 2-core one it's a serious queue.
- **A high load average with low CPU usage** is almost always processes in the D state: a problem with disks or network storage, not with computation.
- Comparing the three numbers shows the trend: `1.00 5.00 10.00` — the load is decreasing, `10.00 5.00 1.00` — it's growing.

### Signals and priorities

```bash
kill -l                      # the list of signals
kill -HUP <pid>              # SIGHUP: many daemons reread their configuration (nginx, sshd)
kill -USR1 <pid>             # user signals: often — reopen log files after rotation
nice -n 10 ./batch.sh        # run with a lowered CPU priority (from -20 — the highest, to 19 — the lowest)
renice 15 -p <pid>
ionice -c3 -p <pid>          # the idle class for disk I/O: use the disk only when it's idle
```

### /proc — a window into the kernel

```bash
cat /proc/<pid>/status          # the process's memory, threads, state
ls -l /proc/<pid>/fd             # open file descriptors
cat /proc/<pid>/limits           # the process's actual limits (often different from the ulimit in your shell)
cat /proc/<pid>/environ | tr '\0' '\n'   # the process's environment variables
cat /proc/loadavg /proc/meminfo /proc/pressure/cpu
```

**PSI (Pressure Stall Information)** — `/proc/pressure/{cpu,memory,io}`: what share of the time tasks **stalled due to a shortage** of a resource. A more precise "saturation" metric than load average: it shows precisely the waiting, not the utilization.

---

## 4. Memory

### How to read `free`

```
$ free -h
               total        used        free      shared  buff/cache   available
Mem:            31Gi        12Gi       1.2Gi       1.0Gi        18Gi        17Gi
Swap:          2.0Gi          0B       2.0Gi
```

- **free** — completely unused memory. A small value is **normal**: Linux uses free memory for the file system cache.
- **buff/cache** — the **page cache** (the contents of recently read files in memory). It's freed automatically when applications run short of memory.
- **available** — an estimate of how much memory can be allocated to applications without swapping. **This is the one to look at.**

The phrase "Linux ate all the memory" is almost always about the page cache, and that's good: repeated file reads come from memory. There's no need to force-drop the cache (`echo 3 > /proc/sys/vm/drop_caches`) in production — it will only slow the system down.

### A process's memory metrics

- **VSZ / VIRT** — the process's virtual memory: the whole address space, including what's never been used. Almost useless for assessing consumption.
- **RSS (Resident Set Size)** — how much physical memory the process occupies right now. But the RSS of two processes can count the same shared pages (libraries, shared memory) — the sum of the RSS of all processes can exceed the real memory.
- **PSS (Proportional Set Size)** — shared pages are divided proportionally among processes (`smem` shows PSS). More accurate for calculating total consumption.

### Swap, overcommit and the OOM killer

- **Swap** — an area on disk for evicting rarely used memory pages. A little swap is useful (to offload "cold" pages), but active swapping under memory pressure makes the system extremely slow. `vm.swappiness` (0–200) sets the kernel's tendency to swap anonymous memory versus evicting the page cache. It's often lowered for DB servers and latency-sensitive services.
- **Overcommit** — by default Linux allows processes to **allocate** more memory than exists, counting on not all of it being used (most programs request with a reserve). The mode is configured with `vm.overcommit_memory`.
- **The OOM killer** — when memory really runs out, the kernel picks a process and kills it. The choice is based on `oom_score` (mainly the amount of memory consumed), adjusted by `oom_score_adj` (from -1000 — never kill, to +1000 — kill first):

```bash
dmesg -T | grep -i -E "killed process|out of memory"     # whom the OOM killer killed and when
cat /proc/<pid>/oom_score
echo -1000 > /proc/<pid>/oom_score_adj                  # protect a critical process (e.g., sshd)
```

In a systemd unit, the same thing is `OOMScoreAdjust=`. Additionally, `systemd-oomd` can kill groups of processes in advance, based on PSI memory pressure, before the system starts to "freeze".

### Finding a memory leak

A process's RSS grows steadily for weeks → record `smem`/RSS over time, correlate with events (a deployment, traffic growth), and then use language tools (`tracemalloc`, `py-spy` for Python — see [[python]]; a heap snapshot for Node — see [[nodejs]]). A temporary measure is a memory limit in the unit + an automatic restart; the real solution is to find the leak.

---

## 5. CPU

`top`/`mpstat` show the breakdown of CPU time:

| Field | Meaning | What a high value indicates |
|---|---|---|
| `us` (user) | application code | the application computes a lot — profile the application |
| `sy` (system) | kernel code | many system calls, context switches, network packets |
| `wa` (iowait) | the CPU is idle waiting for disk I/O | a problem with disks |
| `st` (steal) | time "stolen" by the hypervisor for other virtual machines | in the cloud: neighbors on the physical server, or exhausted performance credits on "burstable" machines |
| `si`/`hi` | interrupt handling | high network traffic |

- **Steal time** — an important metric for virtual machines in the cloud: a high `st` means your VM isn't getting the promised CPU time, and the problem is outside your system.
- **Context switches** (`vmstat` — the `cs` column) — a very large number of them (hundreds of thousands per second) indicates lock contention or too many threads.
- **perf** — the Linux kernel's profiler: `perf top` (which functions are consuming CPU right now — including inside the kernel), `perf record -g` + a flame graph. For Python code, `py-spy` is more convenient (see [[python]]).

---

## 6. Storage and file systems

### Block devices and partitions

```bash
lsblk -f                # the tree of disks, partitions, LVM, file systems and mount points
blkid                   # file system UUIDs
fdisk -l / parted -l    # partition tables
```

**GPT** — the modern partition table (instead of MBR, which limited disks to 2 TB). In `/etc/fstab`, disks are referenced by **UUID**, not by a name like `/dev/sdb`: device names can change between boots.

```
# /etc/fstab
UUID=3f1c...  /var/lib/postgresql  xfs  defaults,noatime  0 0
UUID=9a7b...  /mnt/archive         ext4 defaults,nofail   0 2
```

`noatime` — don't update the last access time on every file read (saves unnecessary writes). `nofail` — don't stop the boot if the disk is missing. Check fstab without rebooting: `mount -a` (and `findmnt --verify`).

### LVM (Logical Volume Manager)

A layer of abstraction over disks:

```
Physical disks (PV) → volume group (VG) → logical volumes (LV) → file systems
/dev/sdb, /dev/sdc  →   vg_data          →   lv_postgres, lv_logs
```

```bash
pvcreate /dev/sdc                         # prepare a new disk
vgextend vg_data /dev/sdc                 # add it to the volume group
lvextend -r -L +100G /dev/vg_data/lv_postgres   # grow the volume AND the file system (-r) — online, without stopping
```

It gives flexibility: grow a partition without stopping the service, combine several disks, take **snapshots** (point-in-time images of a volume — handy for a consistent backup). Important: an LVM snapshot living on the same disk is **not a backup**; besides, active snapshots slow down writes.

### RAID

| Level | How it works | Capacity | Survives the failure of | Comment |
|---|---|---|---|---|
| RAID 0 | striping | 100% | 0 disks | speed only; the failure of any disk = losing everything |
| RAID 1 | mirroring | 50% | 1 disk of the pair | simple and reliable |
| RAID 5 | striping + parity | N−1 | 1 disk | long rebuilds of large disks, during which a second failure is fatal; slow writes |
| RAID 6 | double parity | N−2 | 2 disks | more reliable than RAID 5 |
| RAID 10 | mirrors combined by striping | 50% | 1 disk in each mirror | the standard for databases: speed + reliability |

Software RAID in Linux — `mdadm` (`cat /proc/mdstat` — the state of the arrays). **RAID is not a backup**: it protects against a disk failure, but not against deleting a file, data corruption by a program, ransomware or a fire.

### File systems

- **ext4** — a proven general-purpose file system.
- **XFS** — works well with large files and parallel I/O; the default in RHEL. Can't be shrunk, only grown.
- **Btrfs / ZFS** — copy-on-write file systems (when data changes, it's written to a new place): built-in snapshots, data checksums (detecting silent data corruption), compression, their own RAID. More complex to operate.

### Classic disk problems

```bash
df -h                   # space
df -i                   # INODES — "No space left on device" while there's free space
du -xsh /var/* | sort -h   # what's taking up space (-x: don't cross into other file systems)
lsof +L1                # deleted but still open files
iostat -xz 1            # load on the disks
iotop -o                # which processes are doing I/O
smartctl -a /dev/sda    # disk health via SMART
```

- **Inode** — the structure describing one file. Their number on a file system is fixed when it's created. Millions of small files (a session cache, a mail queue) exhaust the inodes while there's still free space — and no more files can be created.
- **A deleted but open file**: `df` shows that the disk is full, but `du` can't find what's using it. A process is holding open a log file that was deleted (`rm`) instead of rotated — the space won't be freed until the process closes the file. To find it — `lsof +L1`; to free it — restart the process or truncate the file via its descriptor: `: > /proc/<pid>/fd/<N>`.
- **iostat metrics**: `%util` — the share of time the device was busy (for SSDs and NVMe with parallel queues, 100% doesn't yet mean the limit); `r_await`/`w_await` — the average time of an operation in milliseconds (the main latency metric); `aqu-sz` — the average queue length.

### Network storage

**NFS** with the `hard` option (the default) makes processes accessing the mount wait forever in the **D** state when the server is unavailable — even `ls` in that directory "hangs" and can't be killed. This is a common cause of "hung" servers and a high load average. Understand the trade-offs of the mount options (`hard`/`soft`, `timeo`) and monitor the availability of the NFS server.

---

## 7. Networking at the administrator level

The protocol basics are in [[networking]].

### iproute2 commands

```bash
ip -br a                         # interfaces and addresses, briefly
ip r                             # the routing table
ip r get 10.0.21.15              # which route and interface will be used for this address
ip link set eth1 up
ip -s link show eth0             # statistics: errors and dropped packets on the interface
ss -tlnp                         # listening TCP ports and processes
ss -tan state established '( dport = :5432 )' | wc -l   # how many connections to PostgreSQL
ss -tni                          # TCP details: RTT, retransmissions, window size
```

`ifconfig`, `netstat`, `route` are obsolete utilities (the net-tools package); they may be absent on new systems.

### The firewall: netfilter, iptables, nftables

Packet filtering in the kernel is done by **netfilter**. It's managed with the **iptables** (classic) and **nftables** (the modern replacement) utilities; on top of them sit the convenient front ends `firewalld` (RHEL) and `ufw` (Ubuntu).

A packet passes through chains: `INPUT` (addressed to this machine), `OUTPUT` (originating from it), `FORWARD` (passing through, for example into containers).

```bash
# nftables: a basic "deny all incoming except what's needed" policy
nft add table inet filter
nft add chain inet filter input '{ type filter hook input priority 0; policy drop; }'
nft add rule inet filter input ct state established,related accept   # replies to our own connections
nft add rule inet filter input iif lo accept
nft add rule inet filter input tcp dport 22 ip saddr 10.0.0.0/16 accept   # SSH only from the internal network
nft add rule inet filter input tcp dport { 80, 443 } accept
nft list ruleset
```

Caution: when changing firewall rules remotely, it's easy to cut off your own SSH. The practice is to apply them with an automatic rollback (schedule a reset of the rules in a few minutes and cancel it if access is preserved) or to have console access.

Docker and Kubernetes actively add their own netfilter rules: a port published by Docker (`-p 5432:5432`) **bypasses** `ufw` rules and becomes accessible from the internet — a common cause of database leaks.

### Conntrack

The kernel tracks every connection in the **conntrack** table (connection tracking — needed for "established" rules and NAT). The table has a limit: with a large number of connections, the message `nf_conntrack: table full, dropping packet` appears and new connections are silently lost.

```bash
sysctl net.netfilter.nf_conntrack_count net.netfilter.nf_conntrack_max
conntrack -L | head
```

### Kernel network tuning (sysctl)

```ini
# /etc/sysctl.d/90-network.conf  (comments — only on their own line)
# the maximum queue of connections waiting to be accepted (listen backlog)
net.core.somaxconn = 4096
net.ipv4.tcp_max_syn_backlog = 8192
# more ephemeral ports for outgoing connections
net.ipv4.ip_local_port_range = 10240 65535
# reuse ports from TIME_WAIT for outgoing connections
net.ipv4.tcp_tw_reuse = 1
net.netfilter.nf_conntrack_max = 524288
fs.file-max = 2097152
```

```bash
sysctl --system           # apply
ss -lnt                   # the Recv-Q/Send-Q columns of listening sockets: a full accept queue = backlog overflow
nstat -az | grep -i -E "listenoverflows|listendrops"   # counters of dropped connections
```

Tune **based on measurements**, not by copying "magic" configs from the internet: much old advice is useless or harmful for modern kernels (for example, the long-removed `tcp_tw_recycle` broke connections for clients behind NAT).

### Name resolution on the server

`/etc/nsswitch.conf` defines the order of sources (`files dns` — first `/etc/hosts`, then DNS). `/etc/resolv.conf` — the DNS servers; on systems with **systemd-resolved**, it lists the local address `127.0.0.53`, and the real servers are visible in `resolvectl status`. Check resolution the way the application does it: `getent hosts api.example.com` (takes nsswitch into account, unlike `dig`).

### tcpdump

```bash
tcpdump -i eth0 -nn port 5432 -c 100              # 100 PostgreSQL packets, without name resolution
tcpdump -i any -nn 'tcp[tcpflags] & (tcp-rst) != 0'   # who's resetting connections (RST)
tcpdump -i eth0 -w capture.pcap host 10.0.11.10   # write to a file for analysis in Wireshark
```

---

## 8. Users, access and hardening

### sudo

```bash
visudo -f /etc/sudoers.d/deploy     # ALWAYS via visudo: it checks the syntax (an error in sudoers can cost you root access)
```

```
# allow the deploy user only to restart a specific service, without a password
deploy ALL=(root) NOPASSWD: /usr/bin/systemctl restart orders-api
```

The principle of least privilege (see [[security]]): grant specific commands, not `ALL`. Keep in mind that many programs let you "escape" to a shell (`sudo vim`, `sudo less`, `sudo find -exec`) — permission to run them effectively means full root.

### SSH: hardening

```
# /etc/ssh/sshd_config.d/hardening.conf
PermitRootLogin no
PasswordAuthentication no               # keys only
KbdInteractiveAuthentication no
PubkeyAuthentication yes
AllowGroups ssh-users                    # login only for members of the group
MaxAuthTries 3
LoginGraceTime 20
X11Forwarding no
AllowTcpForwarding no                    # if port forwarding isn't needed
```

```bash
sshd -t                     # check the configuration BEFORE restarting — and don't close the current session until a new login has been verified
```

- **A bastion (jump host)** — the single point of SSH access from outside, through which you connect to the other servers: `ssh -J bastion.example.com app-01.internal` (the `ProxyJump` option).
- **SSH certificates** — instead of distributing public keys to every server, an internal certificate authority signs users' keys for a short period (hours). Revoking access means simply not issuing a new certificate. Used in mature organizations (Vault SSH, Teleport, Smallstep).
- **fail2ban** — blocks IP addresses after many failed login attempts (useful, but key-only login matters more).
- Even better — don't expose SSH to the internet at all: access via a VPN, a bastion or cloud mechanisms (AWS SSM Session Manager).

### Permissions: special bits, ACLs, capabilities

```bash
chmod u+s /usr/bin/prog      # setuid: the program runs with the privileges of the file's OWNER (like passwd)
chmod g+s /srv/shared        # setgid on a directory: new files inherit the directory's group
chmod +t /srv/upload         # sticky bit: only their owner can delete files (like /tmp)
find / -perm -4000 -type f 2>/dev/null   # find all setuid programs — a regular security check

setfacl -m u:backup:rx /var/lib/app      # ACL: permissions for a specific user on top of the standard owner/group/other
getfacl /var/lib/app

setcap cap_net_bind_service=+ep /opt/app/server   # allow listening on ports <1024 without running as root
getcap /opt/app/server
```

**Capabilities** — splitting root's all-powerful privileges into separate ones (`CAP_NET_BIND_SERVICE`, `CAP_SYS_ADMIN`, etc.). They let you give a process exactly what it needs instead of all of root.

**umask** — the permission mask for new files (`022` → files `644`, directories `755`; for sensitive data — `077`).

### SELinux and AppArmor

**Mandatory access control (MAC)**: even a process running as root is restricted by a policy — what it's allowed to read, where to write, which ports to open. If a web server is compromised, the policy won't let it read files it shouldn't have access to.

- **SELinux** (RHEL, Fedora) — labels on files and processes; the modes `enforcing` (denies), `permissive` (only logs), `disabled`.
- **AppArmor** (Ubuntu, Debian) — profiles based on file paths; simpler to configure.

A common mistake is disabling SELinux at the first problem. The right way: look at what exactly is being denied (`ausearch -m avc -ts recent`, `audit2why`), and allow what's needed (set the correct label on the file with `semanage fcontext` + `restorecon`, enable a policy boolean with `setsebool`).

### Updates and auditing

- Regular security updates (`unattended-upgrades` on Debian/Ubuntu, `dnf-automatic` on RHEL) for packages; planned windows for kernel updates with a reboot (livepatch — kernel fixes without a reboot — for critical systems).
- `needrestart` — which services use old versions of updated libraries and need a restart (an updated library isn't applied to an already running process).
- **auditd** — the kernel's security event log: who changed `/etc/passwd`, who ran commands via sudo, access to sensitive files.
- **CIS Benchmarks** — widely accepted checklists for secure OS configuration; automated checking — OpenSCAP, Lynis.

---

## 9. Logs

- **rsyslog** — the classic system log daemon: receives messages, sorts them into files, forwards them to a central server.
- **Centralized collection** — the logs of all servers in one place (Loki, Elasticsearch, see [[devops-sre]]). It's needed not only for convenience: an attacker who gains access to a server cleans up the local logs first.
- **Rotation** — `logrotate`:

```
# /etc/logrotate.d/orders  (comments — only on their own line)
/var/log/orders/*.log {
    daily
    # keep 14 files
    rotate 14
    compress
    # don't compress the most recent archive (the process may still be writing to it)
    delaycompress
    missingok
    notifempty
    create 0640 orders adm
    postrotate
        # ask the application to reopen the log file
        systemctl kill -s USR1 orders-api
    endscript
}
```

Without `postrotate` (or `copytruncate`), the application keeps writing to the renamed file — the very same "deleted but open file" problem.

---

## 10. Backups

### The 3-2-1 rule

At least **3** copies of the data, on **2** different types of media, **1** off-site. A modern extension is **3-2-1-1-0**: one more copy that's **immutable** (S3 object lock, a disconnected medium — protection against ransomware, which first deletes accessible backups) and **0** errors when verifying a restore.

### Tools

```bash
# restic: deduplication, encryption, storage in S3 and other backends
export RESTIC_REPOSITORY=s3:s3.amazonaws.com/company-backups/app-01
export RESTIC_PASSWORD_FILE=/etc/restic/password
restic backup /etc /var/lib/app --exclude-caches
restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 12 --prune   # retention policy
restic check                                    # check the repository's integrity
restic restore latest --target /tmp/restore-test --include /etc/nginx   # a test restore
```

- **rsync** — file synchronization (not a backup by itself: deletions are synchronized too).
- **restic / BorgBackup** — deduplicating (repeated blocks are stored once) encrypted backups with version history.
- **Snapshots** (LVM, file systems, cloud disks) — fast, but usually located next to the source data; good as a first level of protection, they become a backup only after being copied elsewhere.
- Databases are backed up with **their own tools** (see [[dba]]): a copy of a running DB's files without special mechanisms may turn out to be inconsistent.

**A restore that hasn't been tested doesn't exist.** Regular automated test restores + measuring the restore time (that's your real RTO, see [[devops-sre]]).

---

## 11. Configuration management: Ansible

**Ansible** — an agentless configuration management tool: it connects to servers over SSH and brings them to the described state.

```yaml
# inventory/production.ini
[app]
app-01.internal
app-02.internal

[app:vars]
ansible_user=deploy
```

```yaml
# roles/orders_api/tasks/main.yml
- name: Create a system user
  ansible.builtin.user:
    name: orders
    system: true
    shell: /usr/sbin/nologin

- name: Install the unit file
  ansible.builtin.template:
    src: orders-api.service.j2
    dest: /etc/systemd/system/orders-api.service
    mode: "0644"
  notify: restart orders-api          # the handler runs only if the file CHANGED

- name: Environment file with secrets
  ansible.builtin.template:
    src: env.j2
    dest: /etc/orders/env
    owner: orders
    mode: "0600"
  no_log: true                        # don't print secrets to the Ansible log

- name: The service is enabled and started
  ansible.builtin.systemd:
    name: orders-api
    enabled: true
    state: started
    daemon_reload: true

# roles/orders_api/handlers/main.yml
- name: restart orders-api
  ansible.builtin.systemd:
    name: orders-api
    state: restarted
```

```bash
ansible-playbook -i inventory/production.ini site.yml --check --diff   # a "dry run": what will change
ansible-playbook -i inventory/production.ini site.yml --limit app-01.internal   # first on a single server
```

Key principles:
- **Idempotency** — a repeated run doesn't change an already configured system (`changed=0`). Ansible modules are idempotent; `shell`/`command` tasks aren't, so it's worth avoiding them or adding conditions (`creates:`, `changed_when:`).
- **Handlers** — restart a service only on a real configuration change.
- **Secrets** — in Ansible Vault (encrypted files in the repository) or in an external secret store.
- **Roles** — reusable blocks; testing roles — Molecule.
- **Gradual rollout** — `serial: 1` or a percentage, so that a faulty configuration doesn't break all the servers at once.

---

## 12. Performance diagnostics methodology

### The USE method

Brendan Gregg proposed checking three things for each resource (CPU, memory, disks, network, file descriptors, thread pools):
- **U**tilization — how busy the resource is.
- **S**aturation — whether there's a queue, work waiting for the resource.
- **E**rrors.

Systematically going through the resources with USE finds the bottleneck faster than randomly trying hypotheses.

### The 60-second analysis

The sequence of commands (per Brendan Gregg) when logging into a "slow" server:

```bash
uptime                  # load average: growing or falling?
dmesg -T | tail         # OOM kills, disk and network errors, conntrack overflow
vmstat 1                # r — the CPU queue; si/so — swapping; wa — I/O wait; cs — context switches
mpstat -P ALL 1         # load per core: one core at 100% while the rest are free — a single-threaded bottleneck
pidstat 1               # which processes consume CPU
iostat -xz 1            # disks: await, %util, queue
free -m                 # memory (look at available)
sar -n DEV 1            # network traffic per interface: have we hit the bandwidth limit?
sar -n TCP,ETCP 1       # new TCP connections, retransmissions (a sign of network problems)
top                     # the overall picture
```

### Typical scenarios

| Symptom | Where to look |
|---|---|
| "No space left on device", but `df -h` shows free space | `df -i` (inodes) |
| `df` says the disk is full, `du` can't find what's taking up space | `lsof +L1` (deleted open files) |
| High load average, low CPU usage | processes in D: `ps -eo state,pid,cmd \| grep '^D'`, `iostat`, NFS |
| "Too many open files" | `ulimit -n` / `LimitNOFILE` in the unit, `ls /proc/<pid>/fd \| wc -l`, a connection leak in the application |
| A service suddenly restarted | `journalctl -u <svc>`, `dmesg` (OOM), `journalctl -b -1` (did the server reboot?) |
| New connections are randomly lost | `dmesg` (conntrack table full), listen backlog overflow (`nstat`) |
| Slow on a virtual machine for no visible reason | `st` (steal) in `top`/`mpstat` |
| TLS errors, problems with distributed systems, strange logs | clock drift: `timedatectl`, `chronyc tracking` |
| Can't connect via SSH | the cloud console/IPMI, the firewall, `sshd -t`, a full disk, fail2ban has blocked your IP |

**Time synchronization** (NTP via `chrony`) is critical: clock drift breaks TLS (a certificate "not yet valid"), Kerberos, distributed systems (see [[distributed-systems]] on LWW and fencing), and log correlation between servers.

---

## 13. Virtualization

- **A type 1 hypervisor** (bare-metal — runs directly on the hardware): KVM, VMware ESXi, Xen, Hyper-V. The foundation of clouds.
- **A type 2 hypervisor** (runs on top of an OS): VirtualBox, VMware Workstation — for workstations.
- **KVM** — the hypervisor built into the Linux kernel; managed via `libvirt` (`virsh`), often together with Proxmox VE in small self-hosted infrastructures.
- **Containers versus virtual machines**: containers share the host's kernel (weaker isolation, less overhead), virtual machines each have their own kernel (stronger isolation). In detail — in [[devops-sre]].

---

## Interview questions

**Middle:**
1. What happens when Linux boots, from power-on to the login prompt?
2. How does `free` work? Why is there little "free" memory while the server works normally?
3. What does load average mean? Can it be high while the CPU is idle?
4. The disk is full, but `du` doesn't show what's using it. What do you do?
5. How does `Requires=` differ from `After=` in systemd?
6. How would you grow a data partition without stopping the service?
7. How does RAID 10 differ from RAID 5? Why isn't RAID a backup?
8. How do you disable password login and root login over SSH without losing access?
9. What is a zombie process, and how do you get rid of it?
10. How do you find the process listening on port 8080?

**Senior:**
1. A server is "slow" — walk through your diagnostic methodology step by step.
2. Explain how the kernel picks a process when memory runs out and how to control that choice.
3. A server periodically loses new connections at peak load. Hypotheses and checks.
4. How would you organize engineers' access to 500 servers: authentication, authorization, auditing, revoking access?
5. How would you design backups for a mixed infrastructure (VMs, databases, files) that are protected from ransomware?
6. How do you update the kernel on 200 servers with minimal risk and downtime?
7. Explain the difference between the page cache, buffers, RSS and PSS. How do you estimate a service's real memory consumption?
8. SELinux is blocking a new service. What do you do — without disabling SELinux?

## Practical assignments

1. Bring up several VMs (Vagrant/Multipass/cloud): a bastion + 2 application servers + a DB server; access only through the bastion, with keys.
2. Write Ansible roles that configure these servers from scratch: users, SSH hardening, nftables, the application as a sandboxed systemd service, node_exporter for metrics.
3. Set up LVM on the DB server and grow a volume online; build a software RAID 1 and simulate a disk failure.
4. Set up backups with restic to S3-compatible storage with a retention policy and an automated test restore on a timer.
5. Simulate and diagnose problems: exhaust inodes, delete an open log file, trigger OOM, exhaust file descriptors, a hung NFS mount.
6. Run an OpenSCAP/Lynis check and fix what it finds.

## Learning order

1. Linux basics: the file system, permissions, processes, the shell and bash scripts.
2. systemd, logs, packages, the boot process.
3. Memory, CPU, disks — how they work and how to measure them.
4. Networking: iproute2, the firewall, DNS, tcpdump ([[networking]]).
5. Security: SSH, sudo, SELinux/AppArmor, auditing, updates.
6. Backups and recovery.
7. Ansible and infrastructure as code; then containers and Kubernetes ([[devops-sre]]).
8. Performance methodology: USE, perf, eBPF tools (bcc, bpftrace).

Reading: "How Linux Works" (Brian Ward), "UNIX and Linux System Administration Handbook" (Nemeth et al.), "Systems Performance" (Brendan Gregg) — the main book on performance, "BPF Performance Tools" (Gregg). Certifications that confirm practical skills: RHCSA → RHCE, LFCS.

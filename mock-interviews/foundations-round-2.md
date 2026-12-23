# Foundations mock interview · Round 2

A 45-minute round for candidates with 0–2 years of experience. It mixes Kubernetes, Terraform, Azure and Google Cloud, and checks whether the candidate reads evidence before guessing.

[← Mock interviews](README.md) · [Home](../README.md) · [Foundations questions](../questions/01-foundations/README.md)

## Plan

| Time | Question | Style |
| --- | --- | --- |
| 0–10 min | [F-036 · A Pod is in CrashLoopBackOff: find out why](../questions/01-foundations/F-036-kubernetes-crashloopbackoff.md) | Incident |
| 10–21 min | [F-028 · Read a Terraform plan: update in place versus replace](../questions/01-foundations/F-028-read-a-terraform-plan-update-versus-replace.md) | Hands-on |
| 21–31 min | [F-044 · Can't SSH to an Azure VM: reading network security groups](../questions/01-foundations/F-044-azure-cannot-ssh-to-vm-nsg.md) | Incident |
| 31–42 min | [F-049 · Loading files from Cloud Storage into a partitioned BigQuery table](../questions/01-foundations/F-049-google-cloud-gcs-to-bigquery-partitioned-load.md) | Hands-on |
| 42–45 min | Candidate's questions, then the interviewer notes scores | — |

## Follow-ups

**After F-036:** “`kubectl logs` shows nothing at all, and `describe` shows the last state as `Terminated` with exit code 137. What does that tell you, and what do you check next?”

<details>
<summary>Answer</summary>

Exit code 137 means the process was killed from outside (128 + signal 9), not that it exited with an error. Empty logs fit that: the app may have been killed before writing anything.
- **Check the reason field first.** If it says `OOMKilled`, the container used more memory than its limit. Compare the limit with real usage, and raise the limit or fix the memory use.
- **If it isn't OOMKilled,** look at the events for a failing liveness probe: the kubelet kills containers whose liveness probe keeps failing, for example when the app starts more slowly than the probe allows.
- **Then try `kubectl logs --previous`,** in case the current container restarted before you looked.

</details>

**After F-028:** “The plan shows `-/+` on a load balancer with `# forces replacement` next to its name attribute. A teammate says ‘it's only a load balancer, apply it’. What do you say?”

<details>
<summary>Answer</summary>

Replacing it isn't harmless:
- `-/+` means destroy first, then create. Between the two steps there is no load balancer, so traffic fails.
- A new load balancer usually gets a new DNS name or address, so anything pointing at the old one breaks until DNS records and clients are updated.
- **Options:**
  - revert the name change if it wasn't intended;
  - if it was, use `create_before_destroy` (where names allow two to exist at once) and move DNS deliberately;
  - or do it in a maintenance window with a plan for the cut-over.

Either way, save the reviewed plan with `plan -out` and apply exactly that.

</details>

**After F-044:** “IP flow verify says the packet is allowed, but SSH still times out. What now?”

<details>
<summary>Answer</summary>

The network security groups are no longer the suspect, so look at the rest of the path:
- **Source address:** IP flow verify checked the address you typed. Confirm the developer's real public IP, for example from a VPN or proxy.
- **Inside the VM:** is `sshd` running and listening on port 22? Is the operating system firewall blocking it? Use the VM's serial console or Run Command, which don't need network access.
- **Routing:** check effective routes on the NIC. A user-defined route can send return traffic through a firewall appliance that drops it.
- **The address itself:** does the VM actually have the public IP you're connecting to?

Better long-term: use Azure Bastion, so nobody needs port 22 open from the internet.

</details>

**After F-049:** “The daily load succeeded, but queries that filter on yesterday's date return nothing. What's your first guess, and how do you check it?”

<details>
<summary>Answer</summary>

The rows probably landed in a different partition than expected. The usual causes:
- the partitioning column has a different value than the filter assumes, such as a UTC date versus a local date;
- the load used the wrong partition decorator.

**To check:**
- query the table's partitions metadata to see which partitions have rows;
- run a count grouped by the partitioning column for the last few days.

If yesterday's rows sit in today's partition, fix the date logic or the decorator. Then reload that day with `--replace` on the right partition, so the reload doesn't create duplicates.

</details>

## Evaluation criteria

Score each question 1–3 with one sentence of evidence.

| Score | What it looks like |
| --- | --- |
| 3 — Strong | Reads the evidence (events, exit codes, plan symbols, flow verify, partition metadata) before changing anything; explains the meaning in plain words; suggests a narrow fix and how to confirm it worked |
| 2 — Acceptable | Reaches a correct fix but by trying things, or can't explain why the evidence points there |
| 1 — Concern | Restarts or re-applies without reading output, opens a port to the internet, or applies a replacement without noticing the downtime |

Also note:
- **Vocabulary:** does the candidate use exit code, priority, replacement and partition correctly?
- **Safety:** do they prefer narrow, reversible changes?
- **Verification:** do they say how they'd know the fix worked?

A strong Foundations candidate is calm with unfamiliar output, reads it line by line, and asks for the next piece of evidence instead of guessing.

# P-003 · Cross-account S3 read fails with AccessDenied

> “An analytics job in our data account needs to read exports from a bucket in the production account. The bucket policy allows the job's role, yet every `GetObject` returns `AccessDenied`. `ListBucket` works. What's going on?”

**ID:** P-003 · **Band:** Practitioner · **Technology:** AWS · **Style:** Incident · **Roles:** Cloud Platform, DevOps · **Domains:** Security, Analytics · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You know cross-account access needs an **Allow on both sides**: the bucket policy in the resource account *and* an identity policy in the caller's account. You know a deny anywhere wins, including in organisation guardrails.
- You recognise the clue: **ListBucket works but GetObject fails**. That points at object-level differences such as **SSE-KMS encryption**, object ownership or a prefix-scoped statement, not at the bucket policy as a whole.
- You use evidence (CloudTrail, the object's encryption headers, the key policy) to pinpoint the denying layer, and fix it with least privilege.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“For a cross-account request, AWS evaluates both accounts. The bucket policy in production must allow the data account's role, and the role's own IAM policy in the data account must allow the S3 actions too. An explicit deny anywhere, including a service control policy, blocks it.

Since `ListBucket` works, the bucket-level permissions are fine. Something is different about the objects. My top suspect is encryption. If the objects use SSE-KMS with a customer managed key in production, S3 has to decrypt with that key on our behalf. That needs the key policy in production to allow our role `kms:Decrypt`, and our role's IAM policy to allow `kms:Decrypt` on that key ARN. If the objects were encrypted with the AWS managed `aws/s3` key, cross-account access isn't possible at all, and the producer has to switch to a customer managed key.

I'd confirm with `head-object` from a production admin to see the encryption key ID. CloudTrail in production would show whether the denial came from S3 or from a KMS `Decrypt` call. Other things to check are object ownership, if ACLs are still enabled and another account uploaded the files, and whether the bucket policy's object statement covers the right prefix.”

</details>

## How it works and why

**Two-sided evaluation.** AWS's cross-account evaluation logic is precise. The request is evaluated in the *trusted* (caller's) account and in the *trusting* (resource) account, and allowed only if **both** return Allow. A same-account resource policy can grant access alone. Cross-account, it can't. Organisation-level controls (service control policies, resource control policies), permission boundaries and VPC endpoint policies can also deny.

**Bucket-level versus object-level actions.** `s3:ListBucket` targets `arn:aws:s3:::bucket`, and `s3:GetObject` targets `arn:aws:s3:::bucket/key`. A bucket policy can easily allow one and not the other, or allow `GetObject` only on `exports/*` while the job reads `export/*`.

**Encryption is a second resource with its own policy.** With SSE-KMS, reading an object makes S3 call AWS KMS to decrypt the data key. AWS's S3 403 troubleshooting guide says downloads need `kms:Decrypt` on the key. For an **AWS managed key (`aws/s3`)**, the requester must be in the same account that owns the key, which rules out cross-account reads. For a **customer managed key**, the KMS documentation requires permission in the **key policy** *and* an **IAM policy** in the external account. AWS KMS also supports sharing keys through AWS Resource Access Manager (RAM).

**Object ownership.** AWS documents that the default for buckets is *Bucket owner enforced*: ACLs are disabled and the bucket owner owns every object, so policies alone decide access. Older buckets with ACLs enabled may hold objects **owned by the uploading account**, which the bucket policy doesn't fully govern.

**Hypotheses and evidence:**

| Hypothesis | How to confirm | Fix |
| --- | --- | --- |
| Objects encrypted with `aws/s3` | `head-object` shows `aws/s3` key alias or ARN | Producer re-encrypts with a customer managed key |
| Customer managed key lacks cross-account grant | CloudTrail in prod: `Decrypt` event with `errorCode: AccessDenied` for your role | Key policy statement for the role, plus IAM `kms:Decrypt` in the data account |
| Role's IAM policy lacks `s3:GetObject` | IAM policy simulator in the data account | Add `GetObject` on the bucket ARN with `/prefix/*` |
| Bucket policy object statement scoped to the wrong prefix | Read the policy's `Resource` | Correct the prefix |
| Objects owned by a third account (ACLs enabled) | `get-object-acl` shows another owner | Set Object Ownership to *Bucket owner enforced* |
| Organisation guardrail denies | CloudTrail shows the deny; check the SCPs/RCPs | Adjust the guardrail with security approval |

Read the diagram as the path of one `GetObject`. Every amber box must allow the request. The red box is the step that most often fails here: the KMS key policy, a second resource with its own permission.

```mermaid
sequenceDiagram
  box rgb(219,234,254) Data account
  participant J as Analytics job role
  end
  box rgb(254,243,199) Production account
  participant S as S3 bucket (bucket policy)
  participant K as KMS key (key policy)
  end
  J->>J: IAM policy allows s3:GetObject and kms:Decrypt?
  J->>S: GetObject exports/2026-12-21.parquet
  S->>S: Bucket policy allows data-account role on exports/*?
  S->>K: Decrypt data key on behalf of the job role
  rect rgb(254,226,226)
  K-->>S: AccessDenied if key policy or IAM lacks kms:Decrypt
  end
  S-->>J: 403 AccessDenied, or the object when every layer allows
```

## Worked example

**Assumptions:** AWS CLI v2, a read-only admin role in production and the job role in the data account. Account IDs `111111111111` (prod) and `222222222222` (data) are placeholders, and the output is illustrative.

```bash
# In production: how is the object encrypted?
aws s3api head-object --bucket prod-exports-example --key exports/2026-12-21.parquet \
  --query '[ServerSideEncryption,SSEKMSKeyId]'
# ["aws:kms", "arn:aws:kms:eu-west-1:111111111111:key/1234abcd-12ab-34cd-56ef-1234567890ab"]

# In production: did KMS deny our role? (CloudTrail management events, last hour)
aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=Decrypt \
  --start-time "$(date -u -d '1 hour ago' +%FT%TZ)" --max-results 20 \
  --query 'Events[].CloudTrailEvent' --output text | grep -o '"errorCode":"[^"]*"' | sort | uniq -c
#   14 "errorCode":"AccessDenied"
```

**Fix on both sides (least privilege).** Key policy statement added in production:

```json
{
  "Sid": "AllowDataAccountJobDecrypt",
  "Effect": "Allow",
  "Principal": { "AWS": "arn:aws:iam::222222222222:role/analytics-export-reader" },
  "Action": "kms:Decrypt",
  "Resource": "*",
  "Condition": { "StringEquals": { "kms:ViaService": "s3.eu-west-1.amazonaws.com" } }
}
```

In a key policy, `"Resource": "*"` means *this key*. The `kms:ViaService` condition limits use of the permission to requests that come through S3.

IAM policy on the role in the data account:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    { "Effect": "Allow", "Action": "s3:GetObject",
      "Resource": "arn:aws:s3:::prod-exports-example/exports/*" },
    { "Effect": "Allow", "Action": "kms:Decrypt",
      "Resource": "arn:aws:kms:eu-west-1:111111111111:key/1234abcd-12ab-34cd-56ef-1234567890ab" }
  ]
}
```

**Verify:** from the job role, run `aws s3 cp s3://prod-exports-example/exports/2026-12-21.parquet /tmp/` and confirm it succeeds. CloudTrail in production then shows a successful `Decrypt` with the job's role as the user identity. Then confirm the boundary: a read outside `exports/` should still be denied.

**What can go wrong:** granting `kms:*` or using the account root principal in the key policy “to make it work”. That allows any role in the data account with IAM permission to use the key, and administrative actions on it. Grant only `kms:Decrypt` to the specific role.

## What changes if…

**Follow-up:** “Now the data team wants to *write* results back into a production bucket. What else do you need to think about?”

<details>
<summary>Worked answer</summary>

Writes need `s3:PutObject` on the target prefix, and with SSE-KMS also `kms:GenerateDataKey` (plus `kms:Decrypt` for multipart uploads) on the key, again on both sides. Ownership matters: with the bucket's Object Ownership set to *Bucket owner enforced*, production owns everything written and controls access through policies. Consider whether a cross-account writer should write to production at all. A safer pattern is that the data account writes to its own bucket, and a production-owned process pulls and validates the data, keeping production's blast radius small.

**Common mistake:** relying on object ACLs such as `bucket-owner-full-control` on buckets that still have ACLs enabled. Objects written without the ACL end up owned by the writer, and production admins can't read or govern them. Disable ACLs with Bucket owner enforced and manage access with policies.

</details>

## Practice and references

**Exercise:** For each symptom, name the most likely layer. (a) `ListBucket` denied, `GetObject` denied. (b) `ListBucket` allowed, `GetObject` denied, objects SSE-S3. (c) Works from a laptop with an admin role, fails from the job inside a VPC.

<details>
<summary>Answer key</summary>

(a) The bucket policy or the role's IAM policy doesn't allow the data-account role at all, or an organisation guardrail denies it.
(b) Not KMS, because SSE-S3 needs no key permissions. Look at the object `Resource` in the bucket and IAM policies (prefix mismatch) and at object ownership.
(c) The network path differs. Check the VPC endpoint policy on the S3 gateway endpoint, and any bucket policy condition on `aws:SourceVpce` or source IP.

</details>

**References**

- Official: [Cross-account policy evaluation logic (IAM)](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_evaluation-logic-cross-account.html) — Reading goal: confirm that both accounts must allow the request.
- Official: [Allowing users in other accounts to use a KMS key](https://docs.aws.amazon.com/kms/latest/developerguide/key-policy-modifying-external-accounts.html) — Reading goal: see the two required steps, key policy and external IAM policy.
- Official: [Troubleshoot access denied (403) errors in Amazon S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/troubleshoot-403-errors.html) — Reading goal: read the SSE-KMS section, including the `aws/s3` same-account restriction.
- Study: [Controlling ownership of objects and disabling ACLs](https://docs.aws.amazon.com/AmazonS3/latest/userguide/about-object-ownership.html) — Reading goal: understand why Bucket owner enforced simplifies cross-account access.

**Related:** [F-006 instance role instead of access keys](../01-foundations/F-006-instance-role-instead-of-access-keys.md)

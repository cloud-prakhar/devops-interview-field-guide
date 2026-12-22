# F-006 · Replace access keys with an instance role

> “A script on an EC2 instance reads files from one S3 bucket using an access key stored in `~/.aws/credentials`. Security wants the key gone. Show me how you'd change it.”

**ID:** F-006 · **Band:** Foundations · **Technology:** AWS · **Style:** Hands-on · **Roles:** Cloud Platform, DevOps · **Domains:** Security · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You use an **IAM role attached through an instance profile**, so the instance gets **temporary credentials** that rotate automatically. Nobody stores a long-lived secret.
- The permission policy follows **least privilege**: only the actions the script needs, on only that bucket or prefix.
- You know the **credential provider chain**: if the old key file stays on disk, the CLI and SDKs keep using it ahead of the role. You remove it, prove the role is in use, and deactivate the old key.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd create an IAM role whose trust policy lets the EC2 service assume it. I'd give it a permission policy that allows only `s3:GetObject` on the bucket prefix the script reads, plus `s3:ListBucket` on that bucket limited to the same prefix. Then I'd put the role in an instance profile and attach it to the instance. Attaching works on a running instance, so no restart is needed.

On the instance, the SDK fetches temporary credentials from the instance metadata service, and they rotate automatically. I'd also require IMDSv2, the token-based version of the metadata service, because it makes credential theft through request forgery harder.

The step people miss is that environment variables and the credentials file come *before* the instance profile in the lookup order. So I'd remove the old key from `~/.aws/credentials` and any environment variables. I'd run `aws sts get-caller-identity` to see the assumed-role ARN, and run the script once. Then I'd deactivate the old access key, watch for errors for a day, and delete it.”

</details>

## How it works and why

**Three pieces work together:**

1. **Role trust policy.** This says *who* may assume the role: here, the EC2 service principal `ec2.amazonaws.com`.
2. **Role permission policy.** This says *what* the role may do once assumed.
3. **Instance profile.** A container that carries the role onto an instance. The console creates one with the same name automatically. With the CLI you create it and add the role yourself.

**Where the credentials come from.** EC2 exposes temporary credentials for the role through the Instance Metadata Service (IMDS) at a link-local address only reachable from inside the instance. The credentials consist of an access key, a secret key and a **session token**, and they expire. The AWS SDKs and CLI refresh them automatically. IMDSv2 requires a session token obtained with a `PUT` request before any metadata read. AWS describes it as session-oriented, and you can enforce it with `--http-tokens required`.

**The credential provider chain (why the old key wins).** The AWS CLI documentation lists a precedence order. Command-line options and environment variables come first, then the shared credentials and config files, and much later the EC2 instance profile. So a leftover `~/.aws/credentials` file silently keeps the long-lived key in use, and you never notice the role isn't doing anything.

**Least privilege for S3.** `ListBucket` is a *bucket* action (resource `arn:aws:s3:::bucket`). `GetObject` is an *object* action (resource `arn:aws:s3:::bucket/prefix/*`). Mixing them up is the most common reason a new policy returns `AccessDenied`.

Read the sequence top to bottom. The blue group is inside the instance, and the green group is AWS services. Credentials never leave AWS's control. The SDK asks IMDS for them and they expire on their own.

```mermaid
sequenceDiagram
  box rgb(219,234,254) Inside the EC2 instance
  participant S as Script using SDK
  participant M as IMDSv2 169.254.169.254
  end
  box rgb(220,252,231) AWS services
  participant STS as AWS STS
  participant S3 as Amazon S3
  end
  S->>M: PUT /latest/api/token
  M-->>S: Session token
  S->>M: GET role credentials with token
  M-->>S: Temporary key, secret, session token, expiry
  Note over M,STS: EC2 obtains and rotates role credentials from STS for the instance
  S->>S3: GetObject signed with temporary credentials
  S3-->>S: 200 OK, or AccessDenied if policy too narrow
```

## Worked example

**Prerequisites:** AWS CLI v2 with IAM and EC2 permissions in a non-production account, and Bash. Names and IDs are placeholders.

```bash
cat > trust.json <<'EOF'
{ "Version": "2012-10-17",
  "Statement": [{ "Effect": "Allow",
                  "Principal": { "Service": "ec2.amazonaws.com" },
                  "Action": "sts:AssumeRole" }] }
EOF
cat > read-reports.json <<'EOF'
{ "Version": "2012-10-17",
  "Statement": [
    { "Sid": "ListOnlyReportsPrefix", "Effect": "Allow", "Action": "s3:ListBucket",
      "Resource": "arn:aws:s3:::acme-reports-example",
      "Condition": { "StringLike": { "s3:prefix": ["daily/*"] } } },
    { "Sid": "ReadReports", "Effect": "Allow", "Action": "s3:GetObject",
      "Resource": "arn:aws:s3:::acme-reports-example/daily/*" } ] }
EOF
aws iam create-role --role-name reports-reader --assume-role-policy-document file://trust.json
aws iam put-role-policy --role-name reports-reader --policy-name read-reports --policy-document file://read-reports.json
aws iam create-instance-profile --instance-profile-name reports-reader
aws iam add-role-to-instance-profile --instance-profile-name reports-reader --role-name reports-reader
aws ec2 associate-iam-instance-profile --instance-id i-0abc123example --iam-instance-profile Name=reports-reader
aws ec2 modify-instance-metadata-options --instance-id i-0abc123example --http-tokens required --http-endpoint enabled
```

**On the instance (via Session Manager):**

```bash
mv ~/.aws/credentials ~/.aws/credentials.disabled     # keep briefly for rollback, then delete
unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN
aws sts get-caller-identity --query Arn --output text
# arn:aws:sts::123456789012:assumed-role/reports-reader/i-0abc123example   <- role in use (illustrative)
aws s3 ls s3://acme-reports-example/daily/ | head -3    # works
aws s3 ls s3://acme-reports-example/finance/            # AccessDenied: as intended
```

**Retire the old key:** `aws iam update-access-key --user-name report-bot --access-key-id <old-key-id> --status Inactive`. Watch the script and logs for a day, then delete the key and the `.disabled` file. IAM's “last used” information for the key should stop advancing.

**What can go wrong:**
- `AccessDenied` on `ls`: `ListBucket` was granted on `bucket/*` instead of the bucket ARN.
- The role is newly attached but the CLI still shows the old user: a leftover environment variable or credentials file.
- Containers on the instance can't get credentials after you require IMDSv2: the PUT response hop limit may need raising from 1 to 2 for the extra network hop. Weigh that against the reduced isolation.

## What changes if…

**Follow-up:** “The script moves from EC2 to a GitHub Actions job. Do you create an access key for the job instead?”

<details>
<summary>Worked answer</summary>

No. The same principle applies: get temporary credentials from a trust relationship instead of storing a secret. GitHub Actions can request an OpenID Connect (OIDC) token. AWS IAM trusts GitHub's OIDC provider, and the job calls `sts:AssumeRoleWithWebIdentity` to get short-lived credentials. The role's trust policy restricts *which* repository, branch or environment may assume it, using the token's `sub` claim. Without that condition, any repository on GitHub could try to assume your role.

**Common mistake:** a trust policy that checks only the audience (`sts.amazonaws.com`) but not the subject. That lets any GitHub workflow that guesses the role ARN assume it. Always add a `StringEquals` or a narrow `StringLike` condition on `token.actions.githubusercontent.com:sub`.

</details>

## Practice and references

**Exercise:** Write a policy that lets an instance *upload* to `s3://acme-backups-example/<hostname>/` but not read or delete anything. Which actions and resources do you list?

<details>
<summary>Answer key</summary>

Allow `s3:PutObject` on `arn:aws:s3:::acme-backups-example/<hostname>/*`. Nothing else is needed for plain uploads. Don't include `s3:GetObject`, `s3:DeleteObject` or `s3:ListBucket`. If the uploader uses multipart uploads, `PutObject` covers the part uploads. Add `s3:AbortMultipartUpload` only if your tool needs to clean up failed uploads. With bucket versioning, an overwrite can't destroy old data, which makes the backup tamper-resistant.

</details>

**References**

- Official: [IAM roles for Amazon EC2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/iam-roles-for-amazon-ec2.html) — Reading goal: understand instance profiles and how applications retrieve temporary credentials.
- Official: [Configuring settings for the AWS CLI — credentials precedence](https://docs.aws.amazon.com/cli/latest/userguide/cli-chap-configure.html) — Reading goal: find where instance profile credentials sit in the lookup order.
- Official: [Modify instance metadata options](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-IMDS-existing-instances.html) — Reading goal: require IMDSv2 and see when to change the hop limit.
- Study: [IAM security best practices](https://docs.aws.amazon.com/IAM/latest/UserGuide/best-practices.html) — Reading goal: read the guidance on temporary credentials and least privilege, and how to find unused access keys.

**Related:** [F-003 Terraform from clone to proof](F-003-terraform-from-clone-to-proof.md)

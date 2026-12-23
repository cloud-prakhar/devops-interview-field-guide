# F-047 · Google Cloud resource hierarchy and IAM role types

> “Explain how organizations, folders and projects fit together in Google Cloud, and the difference between basic, predefined and custom IAM roles. A new team asks for Editor on their project ‘to get started’. What do you give them?”

**ID:** F-047 · **Band:** Foundations · **Technology:** Google Cloud · **Style:** Concept · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Security, Architecture · **Verified:** 2026-12-23

[← Foundations index](README.md)

## What I’m listening for

- **The hierarchy:** organization at the root, optional folders for grouping (up to 10 levels deep), projects that hold the actual resources. Every resource except the top one has exactly one parent.
- **Inheritance by union:** a resource's effective allow policy is the union of its own policy and every ancestor's. You can't take away, lower down, access granted higher up with an allow policy; that's what deny policies are for.
- **Three role types:** basic (Owner, Editor, Viewer: thousands of permissions; Google says don't grant them in production unless there's no alternative), predefined (granular, managed by Google per service), and custom (your own set of permissions, which you maintain).
- **Grant to groups at the narrowest useful level,** and keep IAM ("who can do what") separate from organization policy ("what configurations are allowed").

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Google Cloud resources sit in a tree. At the top is the organization, tied to the company's domain. Under it you can have folders, typically for departments or environments, nested up to ten levels. Projects sit under folders or the organization, and they contain the actual resources: VMs, buckets, databases. Each resource has exactly one parent.

IAM allow policies can be set at any level, and they inherit downwards. The effective policy on a resource is the union of its own policy and all its ancestors'. So if someone has a role on the 'prod' folder, they have it on every project and resource below. And you can't remove inherited access with an allow policy further down; you'd need a deny policy, or to change the grant higher up.

There are three kinds of role. Basic roles — Owner, Editor and Viewer — are the old, broad ones; they include thousands of permissions across all services, and Google's own guidance is not to grant them in production unless there's no alternative. Predefined roles are managed by Google and scoped to a service, like Storage Object Viewer or Cloud Run Developer. Custom roles are sets of permissions you define when no predefined role fits, but then you own their upkeep.

For the new team, I wouldn't give Editor. In a dev project I'd grant their group the predefined admin or developer roles for the services they'll use. In production, narrower roles, mostly deployed through a pipeline's service account. And I'd grant to a Google group, not to individuals, so joiners and leavers are handled in one place.”

</details>

## How it works and why

**The hierarchy.**
- Organization (root) → folders (optional, for grouping) → projects → service resources.
- All resources except the highest have exactly one parent.
- Folders can be nested up to 10 levels deep, and a folder can contain at most 300 direct child folders.

**Allow policies and inheritance.**
- Allow policies apply to the resource they're set on and everything beneath it.
- The **effective policy** is the union of the resource's own allow policy and the allow policies of all its ancestors.
- Conditional role bindings don't override unconditional ones: if a principal has a role without a condition, adding a conditional binding for the same role doesn't restrict it.
- **Deny policies** let you prevent principals from using certain permissions *regardless* of the roles they're granted. They're the tool for "never, even if someone grants it higher up".

**Role types.**

| Type | Examples | Use |
| --- | --- | --- |
| Basic | `roles/owner`, `roles/editor`, `roles/viewer` | Broad; thousands of permissions. Avoid in production |
| Predefined | `roles/storage.objectViewer`, `roles/run.developer` | Default choice: granular, maintained by Google |
| Custom | `organizations/123456789012/roles/invoiceReader` | When no predefined role fits; you maintain it |

Google cautions that only a few highly trusted principals should be able to edit custom roles, since someone who can edit them can add any permission to any custom role in that project or organization.

**IAM versus organization policy.** IAM focuses on *who* can take action on resources. Organization Policy focuses on *what*: restrictions on how resources can be configured (for example, which regions are allowed).

The diagram shows a hierarchy and where grants are inherited.

```mermaid
flowchart TB
  ORG["Organization<br/>example.com"] --> FP["Folder: prod"]
  ORG --> FD["Folder: dev"]
  FP --> PP["Project: shop-prod"]
  FD --> PD["Project: shop-dev"]
  PP --> B["Bucket:<br/>shop-prod-invoices"]
  G1["security group:<br/>Security Reviewer"] -.->|"granted at org,<br/>inherited everywhere"| ORG
  G2["shop-devs group:<br/>Editor"] -.->|"granted at dev folder"| FD
  G3["finance group:<br/>Storage Object Viewer"] -.->|"granted on one bucket"| B
  classDef node fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef res fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef grant fill:#fef3c7,stroke:#d97706,color:#78350f
  class ORG,FP,FD,PP,PD node
  class B res
  class G1,G2,G3 grant
```

## Worked example

**Seeing inheritance.** This toy Python model (not a Google Cloud API) computes effective policies as the documented union of a resource's bindings and its ancestors'. The hierarchy and grants match the diagram, plus two more grants on `shop-prod`. Real output:

```text
Effective policy on project/shop-dev:
  roles/editor                     group:shop-devs@example.com                                (from folder/dev)
  roles/iam.securityReviewer       group:security@example.com                                 (from org/example.com)
Effective policy on bucket/shop-prod-invoices:
  roles/storage.objectViewer       group:finance@example.com                                  (from bucket/shop-prod-invoices)
  roles/viewer                     group:shop-devs@example.com                                (from project/shop-prod)
  roles/storage.objectCreator      serviceAccount:invoicer@shop-prod.iam.gserviceaccount.com  (from project/shop-prod)
  roles/compute.admin              group:sre@example.com                                      (from folder/prod)
  roles/iam.securityReviewer       group:security@example.com                                 (from org/example.com)
```

What to notice:
- **One grant on the bucket, five in effect.** Four bindings arrive from ancestors. Reviewing access means looking up the tree, not only at the resource.
- **`roles/viewer` reaches the invoices bucket** because it's granted on the project. Whether it actually lets the developers read invoices depends on which permissions the role contains; Google's Policy Troubleshooter answers "can this principal do this action on this resource?" with the real policies.
- **`roles/compute.admin` on the prod folder** also appears on a bucket, where it has no effect. Grants high in the tree spread widely; keep them few and deliberate.

**What I'd give the new team** (illustrative):

| Where | Grant | To |
| --- | --- | --- |
| `shop-dev` project | Predefined roles for their services (for example Cloud Run Admin, Cloud SQL Admin, Storage Admin) | `group:shop-devs@example.com` |
| `shop-prod` project | Viewer-type predefined roles for troubleshooting (for example Logs Viewer, Monitoring Viewer) | `group:shop-devs@example.com` |
| `shop-prod` project | Deploy roles | The CI/CD pipeline's service account only |

## What changes if…

**Follow-up:** “Security wants to guarantee that nobody outside the security team can ever delete audit log buckets, even if someone is granted Owner by mistake. How?”

<details>
<summary>Answer</summary>

- **Allow policies can't do it,** because they only add access, and effective policy is a union.
- **Use a deny policy** at the organization (or the folder containing the logging projects) that denies the bucket-delete permission to all principals except the security team's group. Deny rules apply regardless of the roles granted.
- **Add configuration guardrails too:** retention policies on the log buckets, and organization policies for what's allowed, because "who" and "what" are different controls.
- **Monitor:** alert on changes to deny policies and on attempts to delete, using audit logs.

**Common mistake:** trying to "remove" an inherited role by setting a narrower allow policy on the project. The inherited grant still applies; nothing is taken away.

</details>

## Practice and references

**Exercise:** A contractor needs to read objects in one bucket in `shop-prod` for two weeks. Today they've been added to a group that has Editor on the prod folder. List what's wrong and the grant you'd make instead.

<details>
<summary>Answer key</summary>

- **What's wrong:** Editor is a basic role with thousands of permissions; on the prod folder it applies to every prod project and resource; it's open-ended.
- **Instead:** remove them from that group. Grant `roles/storage.objectViewer` on **that bucket only**, to the contractor (or a contractor group), with an IAM condition that expires the binding after two weeks.
- **Check:** use Policy Troubleshooter to confirm they can read that bucket's objects and can't do anything else in prod.

</details>

**References**

- Official: [Resource hierarchy](https://cloud.google.com/resource-manager/docs/cloud-platform-resource-hierarchy) — Reading goal: learn the organization, folder and project structure and inheritance.
- Official: [Roles overview](https://cloud.google.com/iam/docs/roles-overview) — Reading goal: compare basic, predefined and custom roles and the guidance on basic roles.
- Official: [Allow policies](https://cloud.google.com/iam/docs/allow-policies) — Reading goal: understand effective policy as a union, and conditional bindings.
- Official: [Deny policies](https://cloud.google.com/iam/docs/deny-overview) — Reading goal: learn how deny rules override granted roles.
- Official: [Creating and managing folders](https://cloud.google.com/resource-manager/docs/creating-managing-folders) — Reading goal: learn the folder nesting limits.
- Study: [Introduction to the Organization Policy Service](https://cloud.google.com/resource-manager/docs/organization-policy/overview) — Reading goal: see how organization policy differs from IAM.

**Related:** [F-043 Azure management groups, subscriptions and resource groups](F-043-azure-management-groups-subscriptions-resource-groups.md) · [F-006 Instance role instead of access keys](F-006-instance-role-instead-of-access-keys.md)

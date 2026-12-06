# Artifact Registry retention controls

Terraform manages lifecycle policy separately in each environment's existing
`tradvisor` repository. Repository management defaults off and requires the
environment's `manage_artifact_registry_repository` input to be enabled after
the existing repository's Terraform ownership is confirmed.

Before any future plan or apply, confirm the repository is already tracked in
the matching environment state. This control must not create, replace, or
reconfigure the repository. Preserve its existing format, immutability,
encryption, scanning, labels, and other settings.

Development cleanup is limited to untagged image versions older than 30 days.
Tagged commit releases are kept, and the latest three versions of each package
are kept. Artifact Registry keep policies take precedence over matching delete
policies. Production has no delete policy, so all image versions remain
available.

Terraform forces `cleanup_policy_dry_run = true`. This change provides no
activation input. Review dry-run candidates separately for each environment,
observe at least two daily policy-evaluation cycles, confirm promotion,
deployment, and rollback references, and obtain the required environment-
specific approval before changing the dry-run setting in a later reviewed
change. Do not apply lifecycle configuration until the existing repository is
confirmed in that environment's Terraform state.

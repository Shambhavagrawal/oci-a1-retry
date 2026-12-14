# oci-a1-retry

Asks Oracle Cloud every minute or so for one Always Free `VM.Standard.A1.Flex` machine
(2 OCPU, 12 GB, 200 GB boot volume, Ubuntu 24.04) until a host is free, then opens an issue and
disables itself. Hyderabad usually answers "Out of host capacity", so this can take hours or days.

- `retry.py` - one run lasts ~4.5 minutes. Every ~30 s it asks Oracle's capacity report about the next
  fault domain (1 -> 2 -> 3) and launches there at once if a host is free; it also launches blind every
  90-120 s (Oracle allows about one launch per 120 s per tenancy). 429s back off 60 -> 600 s, reset after
  two calm replies. A "capacity" message on any status is retried; `LimitExceeded` first checks whether
  the machine was created anyway.
- `test_retry.py` - offline checks of those decisions; the workflow runs them first.
- `.github/workflows/retry-a1.yml` - each run starts the next one (GitHub's cron never fired on this
  repo); the 5-minute cron stays as a backup.

All account details live in repository secrets: `OCI_USER`, `OCI_TENANCY`, `OCI_FINGERPRINT`,
`OCI_KEY`, `OCI_REGION`, `OCI_AD`, `OCI_SUBNET`, `OCI_IMAGE`, `SSH_PUBLIC_KEY`.
Logs never print IPs or OCIDs, because this repo is public.

To stop it: Actions -> retry-a1 -> Disable workflow. To revoke access: delete the API key in the
Oracle console (My profile -> Tokens and keys -> API keys).

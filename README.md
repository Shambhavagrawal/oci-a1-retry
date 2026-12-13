# oci-a1-retry

Asks Oracle Cloud every minute or so for one Always Free `VM.Standard.A1.Flex` machine
(2 OCPU, 12 GB, 200 GB boot volume, Ubuntu 24.04) until a host is free, then opens an issue and
disables itself. Hyderabad usually answers "Out of host capacity", so this can take hours or days.

- `retry.py` - one run: tries for ~4.5 minutes, 60 s apart (180 s after a 429), then exits.
- `.github/workflows/retry-a1.yml` - runs it every 5 minutes.

All account details live in repository secrets: `OCI_USER`, `OCI_TENANCY`, `OCI_FINGERPRINT`,
`OCI_KEY`, `OCI_REGION`, `OCI_AD`, `OCI_SUBNET`, `OCI_IMAGE`, `SSH_PUBLIC_KEY`.
Logs never print IPs or OCIDs, because this repo is public.

To stop it: Actions -> retry-a1 -> Disable workflow. To revoke access: delete the API key in the
Oracle console (My profile -> Tokens and keys -> API keys).

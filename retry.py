"""Keep asking Oracle for the Always Free A1 machine until a host is free.

Runs inside one GitHub Actions job: tries every ~60 s for RUN_SECONDS, then exits so
the next scheduled run carries on. Logs are public, so they never print IPs or OCIDs.
"""
import os
import sys
import time

import oci

NAME = os.environ.get("INSTANCE_NAME", "bb-workstation")
RUN_SECONDS = int(os.environ.get("RUN_SECONDS", "270"))  # under the 5-minute schedule
WAIT_FULL, WAIT_THROTTLED = 60, 180

CFG = {
    "user": os.environ["OCI_USER"],
    "tenancy": os.environ["OCI_TENANCY"],
    "fingerprint": os.environ["OCI_FINGERPRINT"],
    "key_content": os.environ["OCI_KEY"],
    "region": os.environ["OCI_REGION"],
}


def output(key, value):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a") as f:
            f.write(f"{key}={value}\n")


def existing(compute):
    found = oci.pagination.list_call_get_all_results(
        compute.list_instances, CFG["tenancy"], display_name=NAME).data
    return next((i for i in found if i.lifecycle_state not in ("TERMINATED", "TERMINATING")), None)


def launch(compute):
    m = oci.core.models
    return compute.launch_instance(m.LaunchInstanceDetails(
        availability_domain=os.environ["OCI_AD"],
        compartment_id=CFG["tenancy"],
        display_name=NAME,
        shape="VM.Standard.A1.Flex",
        shape_config=m.LaunchInstanceShapeConfigDetails(ocpus=2, memory_in_gbs=12),  # Always Free max since Aug 2026
        source_details=m.InstanceSourceViaImageDetails(
            image_id=os.environ["OCI_IMAGE"],
            boot_volume_size_in_gbs=200,  # the whole Always Free block-storage allowance
            boot_volume_vpus_per_gb=10),  # Balanced; higher VPUs are billed
        create_vnic_details=m.CreateVnicDetails(subnet_id=os.environ["OCI_SUBNET"], assign_public_ip=True),
        metadata={"ssh_authorized_keys": os.environ["SSH_PUBLIC_KEY"]},
    )).data


def retryable(e):
    # 429 = throttled, 5xx = "Out of host capacity" or a passing fault; any other 4xx is a real problem.
    return e.status == 429 or e.status >= 500


def main():
    oci.config.validate_config(CFG)
    compute = oci.core.ComputeClient(CFG)

    if existing(compute):
        print(f"'{NAME}' already exists - nothing to do.")
        output("done", "true")
        return 0

    deadline = time.time() + RUN_SECONDS
    attempt = 0
    while True:
        attempt += 1
        try:
            launch(compute)
            print(f"attempt {attempt}: launched '{NAME}'.")
            output("done", "true")
            return 0
        except oci.exceptions.ServiceError as e:
            if not retryable(e):
                print(f"attempt {attempt}: stopping, Oracle said {e.status} {e.code}: {e.message}")
                return 1
            wait = WAIT_THROTTLED if e.status == 429 else WAIT_FULL
            print(f"attempt {attempt}: {e.status} {e.code} ({e.message}) - retry in {wait}s")
        except (oci.exceptions.RequestException, ConnectionError) as e:
            wait = WAIT_FULL
            print(f"attempt {attempt}: network error {type(e).__name__} - retry in {wait}s")
        if time.time() + wait > deadline:
            print("time is up for this run; the next scheduled run continues.")
            return 0
        time.sleep(wait)


if __name__ == "__main__":
    sys.exit(main())

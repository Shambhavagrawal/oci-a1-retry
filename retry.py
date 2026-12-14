"""Keep asking Oracle for the Always Free A1 machine until a host is free.

One GitHub Actions run lasts ~RUN_SECONDS. Each ~30 s it asks the (cheap) capacity report
about the next fault domain and launches there at once if a host is free; it also launches
blind every 90-120 s, Oracle's measured LaunchInstance pace (~1 per 120 s per tenancy).
Logs are public, so they never print IPs or OCIDs.
"""
import itertools
import os
import random
import sys
import time

import oci

NAME = os.environ.get("INSTANCE_NAME", "bb-workstation")
RUN_SECONDS = int(os.environ.get("RUN_SECONDS", "270"))  # under the 5-minute schedule
PROBE_GAP = (25, 35)            # seconds between capacity checks
LAUNCH_GAP = (90, 120)          # seconds between blind launches (Rafboul1/Oracle_Grabber calibration)
BACKOFF_START, BACKOFF_MAX = 60, 600
CALM_TO_RESET = 2               # non-429 replies in a row before the backoff resets
FAULT_DOMAINS = ["FAULT-DOMAIN-1", "FAULT-DOMAIN-2", "FAULT-DOMAIN-3"]
SHAPE, OCPUS, MEMORY_GB = "VM.Standard.A1.Flex", 2, 12  # Always Free max since Aug 2026

CFG = {
    "user": os.environ["OCI_USER"],
    "tenancy": os.environ["OCI_TENANCY"],
    "fingerprint": os.environ["OCI_FINGERPRINT"],
    "key_content": os.environ["OCI_KEY"],
    "region": os.environ["OCI_REGION"],
}
AD = os.environ["OCI_AD"]
m = oci.core.models


def output(key, value):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a") as f:
            f.write(f"{key}={value}\n")


def existing(compute):
    found = oci.pagination.list_call_get_all_results(
        compute.list_instances, CFG["tenancy"], display_name=NAME).data
    return next((i for i in found if i.lifecycle_state not in ("TERMINATED", "TERMINATING")), None)


def capacity(compute, fd):
    """AVAILABLE / OUT_OF_HOST_CAPACITY / ..., from the capacity report for one fault domain."""
    report = compute.create_compute_capacity_report(m.CreateComputeCapacityReportDetails(
        compartment_id=CFG["tenancy"], availability_domain=AD,
        shape_availabilities=[m.CreateCapacityReportShapeAvailabilityDetails(
            instance_shape=SHAPE, fault_domain=fd,
            instance_shape_config=m.CapacityReportInstanceShapeConfig(ocpus=OCPUS, memory_in_gbs=MEMORY_GB))],
    )).data
    return report.shape_availabilities[0].availability_status


def launch(compute, fd):
    return compute.launch_instance(m.LaunchInstanceDetails(
        availability_domain=AD,
        fault_domain=fd,
        compartment_id=CFG["tenancy"],
        display_name=NAME,
        shape=SHAPE,
        shape_config=m.LaunchInstanceShapeConfigDetails(ocpus=OCPUS, memory_in_gbs=MEMORY_GB),
        source_details=m.InstanceSourceViaImageDetails(
            image_id=os.environ["OCI_IMAGE"],
            boot_volume_size_in_gbs=200,  # the whole Always Free block-storage allowance
            boot_volume_vpus_per_gb=10),  # Balanced; higher VPUs are billed
        create_vnic_details=m.CreateVnicDetails(subnet_id=os.environ["OCI_SUBNET"], assign_public_ip=True),
        metadata={"ssh_authorized_keys": os.environ["SSH_PUBLIC_KEY"]},
    )).data


def classify(e):
    """'capacity', 'throttled', 'transient', 'limit' or 'fatal'."""
    if "capacity" in (e.message or "").lower():
        return "capacity"  # OCI has also sent this as 400 InvalidParameter, not only 500
    if e.status == 429:
        return "throttled"
    if e.status >= 500:
        return "transient"
    if e.code == "LimitExceeded":
        return "limit"     # can arrive even though the instance was created
    return "fatal"


class Backoff:
    def __init__(self):
        self.wait, self.calm = BACKOFF_START, 0

    def hit(self):
        w = self.wait
        self.wait, self.calm = min(self.wait * 2, BACKOFF_MAX), 0
        return w

    def ok(self):
        self.calm += 1
        if self.calm >= CALM_TO_RESET:
            self.wait = BACKOFF_START


def main():
    oci.config.validate_config(CFG)
    compute = oci.core.ComputeClient(CFG)

    if existing(compute):
        print(f"'{NAME}' already exists - nothing to do.")
        output("done", "true")
        return 0

    deadline = time.time() + RUN_SECONDS
    start = random.randrange(len(FAULT_DOMAINS))  # runs restart often; don't always favour FD-1
    fds = itertools.cycle(FAULT_DOMAINS[start:] + FAULT_DOMAINS[:start])
    backoff = Backoff()
    # The previous run launched about a minute ago, so the first blind launch waits a full gap;
    # a capacity report saying AVAILABLE still launches at once.
    next_blind = time.time() + random.uniform(*LAUNCH_GAP)
    probes = launches = 0
    while time.time() < deadline:
        fd = next(fds)
        wait = random.uniform(*PROBE_GAP)
        try:
            status = capacity(compute, fd)
            probes += 1
            backoff.ok()
            if status != "AVAILABLE" and time.time() < next_blind:
                time.sleep(min(wait, max(0, deadline - time.time())))
                continue
            launches += 1
            why = "capacity report says AVAILABLE" if status == "AVAILABLE" else f"blind try ({status})"
            next_blind = time.time() + random.uniform(*LAUNCH_GAP)
            launch(compute, fd)
            print(f"launch {launches} in {fd} ({why}): launched '{NAME}'.")
            output("done", "true")
            return 0
        except oci.exceptions.ServiceError as e:
            kind = classify(e)
            if kind == "limit":
                if existing(compute):
                    print(f"{e.code} but '{NAME}' exists - done.")
                    output("done", "true")
                    return 0
                print(f"stopping: {e.status} {e.code}: {e.message}")
                return 1
            if kind == "fatal":
                print(f"stopping: {e.status} {e.code}: {e.message}")
                return 1
            if kind == "throttled":
                wait = backoff.hit()
            else:
                backoff.ok()
            print(f"{fd} (launches so far {launches}): {e.status} {e.code} ({e.message}) - next in {int(wait)}s")
        except (oci.exceptions.RequestException, ConnectionError) as e:
            print(f"network error {type(e).__name__} - next in {int(wait)}s")
        time.sleep(min(wait, max(0, deadline - time.time())))
    print(f"time is up for this run ({probes} capacity checks, {launches} launches); the next run continues.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

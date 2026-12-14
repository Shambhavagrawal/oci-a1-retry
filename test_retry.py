"""Offline checks for the retry decisions: python -m pytest -q (or python test_retry.py)."""
import os

for k in ("OCI_USER", "OCI_TENANCY", "OCI_FINGERPRINT", "OCI_KEY", "OCI_REGION", "OCI_AD"):
    os.environ.setdefault(k, "x")

from oci.exceptions import ServiceError  # noqa: E402

import retry  # noqa: E402


def err(status, code, message):
    return ServiceError(status, code, {}, message)


def test_classify():
    assert retry.classify(err(500, "InternalError", "Out of host capacity.")) == "capacity"
    assert retry.classify(err(400, "InvalidParameter", "Out of capacity for shape VM.Standard.A1.Flex")) == "capacity"
    assert retry.classify(err(429, "TooManyRequests", "Too many requests for the tenant")) == "throttled"
    assert retry.classify(err(503, "ServiceUnavailable", "try later")) == "transient"
    assert retry.classify(err(400, "LimitExceeded", "standard-a1-core-count")) == "limit"
    assert retry.classify(err(401, "NotAuthenticated", "bad key")) == "fatal"
    assert retry.classify(err(400, "QuotaExceeded", "bootVolumeQuota Service limit reached.")) == "fatal"


def test_backoff_grows_and_resets_after_two_calm_replies():
    b = retry.Backoff()
    assert [b.hit() for _ in range(5)] == [60, 120, 240, 480, 600]
    b.ok()
    assert b.hit() == 600          # one calm reply is not enough
    b.ok(); b.ok()
    assert b.hit() == 60


if __name__ == "__main__":
    test_classify()
    test_backoff_grows_and_resets_after_two_calm_replies()
    print("ok")

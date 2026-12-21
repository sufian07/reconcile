"""Sends a server the uploads that need the most memory, and checks that it stays up.

python script/worst_case.py http://localhost:8000 [MEGABYTES] [AT_ONCE]
"""

import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import Future, ThreadPoolExecutor

BOUNDARY = "worst-case"


def main(base: str, megabytes: float, at_once: int) -> int:
    body = upload(int(megabytes * 1_000_000 / 2) - 1000)
    print(f"{len(body) / 1e6:.2f} MB in each upload, {at_once} at once")
    slowest = 0.0
    with ThreadPoolExecutor(at_once) as pool:
        running = [pool.submit(send, base, body) for _ in range(at_once)]
        while not all(map(Future.done, running)):
            start = time.monotonic()
            with urllib.request.urlopen(f"{base}/healthz", timeout=30) as response:
                assert response.status == 200
            slowest = max(slowest, time.monotonic() - start)
            time.sleep(0.2)
    results = [future.result() for future in running]
    for status, seconds in results:
        print(f"answered {status} after {seconds:.1f} s")
    print(f"slowest health check: {slowest:.2f} s")
    statuses = {status for status, _ in results}
    # Render restarts a service whose health check takes over 5 seconds.
    return 0 if 200 in statuses and statuses <= {200, 503} and slowest < 5 else 1


def send(base: str, body: bytes) -> tuple[int, float]:
    start = time.monotonic()
    request = urllib.request.Request(
        f"{base}/api/report", body, {"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            findings = json.load(response)["findings"]
            assert len(findings) > 10_000
            return response.status, time.monotonic() - start
    except urllib.error.HTTPError as error:
        return error.code, time.monotonic() - start


def upload(half: int) -> bytes:
    """As many rows as fit, none with a key, so that every one of them ends up in the report."""
    parts = []
    for name in ("ours", "theirs"):
        rows = "id,amount,currency,at\n" + "".join(f"{n},{n % 9},USD,2026-01-01\n" for n in range(half // 20))
        rows = rows[: rows.rindex("\n", 0, half) + 1]
        header = f'Content-Disposition: form-data; name="{name}"; filename="{name}.csv"'
        parts.append(f"--{BOUNDARY}\r\n{header}\r\n\r\n{rows}\r\n")
    return ("".join(parts) + f"--{BOUNDARY}--\r\n").encode()


if __name__ == "__main__":
    base, *rest = sys.argv[1:]
    megabytes = float(rest[0]) if rest else 5.0
    at_once = int(rest[1]) if len(rest) > 1 else 1
    sys.exit(main(base.rstrip("/"), megabytes, at_once))

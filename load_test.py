import json
import time
import sys
import urllib.request
import urllib.error

from concurrent.futures import ThreadPoolExecutor

URL = "http://127.0.0.1:8000/generate/stream"
TTFT_TARGET = 2.0


def send_request():
    payload = {
        "prompt": "Explain Kubernetes in one sentence."
    }

    request = urllib.request.Request(
        URL,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}
    )

    start = time.perf_counter()
    ttft = None
    completed = False
    status = 0

    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            status = response.status

            for line in response:
                chunk = json.loads(line)

                if chunk.get("response") and ttft is None:
                    ttft = time.perf_counter() - start

                if chunk.get("done"):
                    completed = True
                    break

    except urllib.error.HTTPError as error:
        status = error.code

    except (OSError, ValueError):
        pass

    good = (
        status == 200
        and completed
        and ttft is not None
        and ttft <= TTFT_TARGET
    )

    return {
        "status": status,
        "ttft": ttft,
        "good": good
    }


concurrency = int(sys.argv[1]) if len(sys.argv) > 1 else 1

start = time.perf_counter()

with ThreadPoolExecutor(max_workers=concurrency) as executor:
    results = list(executor.map(
        lambda _: send_request(),
        range(concurrency)
    ))

elapsed = time.perf_counter() - start

good_requests = sum(r["good"] for r in results)

for result in results:
    print(result)

print("\n--- SLO Results ---")
print(f"Total requests: {len(results)}")
print(f"Good requests: {good_requests}")
print(f"Good rate: {good_requests / len(results) * 100:.2f}%")
print(f"Goodput: {good_requests / elapsed:.2f} requests/s")
print(f"Elapsed time: {elapsed:.2f}s")
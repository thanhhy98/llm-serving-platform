import json
import time
import urllib.request
import sys
url = "http://127.0.0.1:11434/api/generate"

repeat = int(sys.argv[1]) if len(sys.argv) > 1 else 1

prompt = (
    "Kubernetes manages containerized applications. " * repeat
    + "\nSummarize the information in three sentences."
)

payload = {
    "model": "qwen2.5:1.5b",
    "prompt": prompt,
    "stream": True,
    "keep_alive": "5m",
    "options": {
        "num_ctx": 2048,
        "num_predict": 64,
        "temperature": 0,
    },
}

request = urllib.request.Request(
    url,
    data=json.dumps(payload).encode(),
    headers={"Content-Type": "application/json"},
)

start = time.perf_counter()
first_token = None
last_token = None

with urllib.request.urlopen(request, timeout=180) as response:
    for line in response:
        chunk = json.loads(line)

        if chunk.get("response"):
            now = time.perf_counter()

            if first_token is None:
                first_token = now

            last_token = now

            print(chunk["response"], end="", flush=True)

        if chunk.get("done"):
            stats = chunk
            break

end = time.perf_counter()

tokens = stats["eval_count"]

print("\n\n--- Benchmark results ---")
print(f"Output tokens: {tokens}")
print(f"Total latency: {(end - start) * 1000:.2f} ms")

if first_token is not None:
    print(f"TTFT: {(first_token - start) * 1000:.2f} ms")

if tokens > 1 and first_token is not None:
    tpot = (last_token - first_token) / (tokens - 1)
    print(f"TPOT: {tpot * 1000:.2f} ms")

throughput = tokens / (stats["eval_duration"] / 1e9)
print(f"Throughput: {throughput:.2f} tokens/s")

print(f"Load time: {stats['load_duration'] / 1e6:.2f} ms")
print(f"Prefill time: {stats['prompt_eval_duration'] / 1e6:.2f} ms")
print(f"Decode time: {stats['eval_duration'] / 1e6:.2f} ms")
print(f"Cached tokens: {stats.get('prompt_eval_cached_count', 0)}")
print(f"Input tokens: {stats['prompt_eval_count']}")
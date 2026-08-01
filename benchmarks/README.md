# Load test and benchmark

A concurrency ladder against the deployed inference endpoints, measuring latency
percentiles and throughput to find where a single GPU node saturates.

## What was measured

| | |
|---|---|
| Hardware | one `g5.2xlarge` — 1× NVIDIA A10G, 24 GB |
| Server | vLLM, `--max-model-len 8192`, `--gpu-memory-utilization 0.90` |
| Models | `google/gemma-4-E4B-it` (`base_vllm_direct`) and a custom fine-tune of it (`custom_vllm_direct`) |
| Request shape | single-turn chat completion, `max_tokens=256`, `temperature=0.7` |
| Prompts | 20 questions across four difficulty tiers |
| Concurrency | 1, 2, 4, 8, 16, 32, 64 |
| Requests | 280 total, **0 errors** |

The LiteLLM gateway path was defined but not exercised in this run; both series
hit vLLM directly, so the numbers are server latency without gateway overhead.

## Results

Throughput and latency per concurrency level, from `results/results.xlsx`
(sheet: *Throughput Saturation*):

| Concurrency | custom — req/s | custom — p50 | custom — p99 | base — req/s | base — p50 | base — p99 |
|---:|---:|---:|---:|---:|---:|---:|
| 1  | 0.16 | 6,159 ms | 6,501 ms | 0.16 | 6,215 ms | 6,468 ms |
| 2  | 0.32 | 6,155 ms | 6,555 ms | 0.31 | 6,377 ms | 6,802 ms |
| 4  | 0.63 | 6,217 ms | 6,671 ms | 0.61 | 6,524 ms | 6,912 ms |
| 8  | 1.04 | 6,337 ms | 6,770 ms | 1.01 | 6,494 ms | 6,909 ms |
| 16 | 1.52 | 6,954 ms | 6,991 ms | 1.48 | 7,082 ms | 7,105 ms |
| 32 | **2.71** | 7,347 ms | 7,384 ms | **2.66** | 7,473 ms | 7,525 ms |
| 64 | 2.70 | 7,399 ms | 7,410 ms | 2.66 | 7,503 ms | 7,505 ms |

![Latency and throughput](results/latency.png)

## Reading the numbers

**Saturation is at concurrency 32.** Throughput climbs steadily to ~2.7 req/s
and then stops: going from 32 to 64 concurrent requests buys nothing
(2.707 → 2.697 req/s) while p50 latency keeps rising. One A10G serving a 4B
model at these settings tops out just under 3 requests per second. That is the
number to scale against — add nodes past 32 concurrent, not more concurrency.

**Latency barely varies with question difficulty.** The heatmaps look flat
across the basic/medium/intermediate/advanced tiers because `max_tokens` is
capped at 256 and nearly every response ran to the cap. Decode time dominates,
and decode time is a function of tokens generated, not of how hard the question
is. Prompt complexity would only show up in the prefill phase, which is a small
share of a 6-second response. **This is a property of the test, not a finding
about the model** — vary `MAX_TOKENS` if you want difficulty to differentiate.

**p99 sits very close to p50 at high concurrency** (7,384 vs 7,347 ms at 32).
vLLM's continuous batching is doing its job: requests are served in lockstep
batches rather than queuing behind one another, so the tail stays tight even as
the median degrades.

**Zero errors across all 280 requests**, including at 64-way concurrency with a
180-second timeout.

## Reproducing

The notebook needs a deployed stack — it drives real endpoints and has no
recorded fixtures.

1. Deploy per [`docs/deployment.md`](../docs/deployment.md).
2. Open `load_test_benchmark.ipynb` and set `ALB_HOST` to your ALB DNS name
   (`pulumi stack output public_alb_dns_name`). Set `API_KEY` to your LiteLLM
   master key if you enable the `litellm_gateway` endpoint.
3. Adjust `MODEL_MAP` to the model names your deployment serves.
4. Run all cells. Outputs are written to `benchmark_results.xlsx` and
   `benchmark_latency.png` in the working directory.

Dependencies beyond the stack itself: `aiohttp`, `nest_asyncio`, `numpy`,
`pandas`, `matplotlib`, `seaborn`, `openpyxl`, `tqdm`.

## Notes on the committed artifacts

- Notebook outputs are stripped on commit by a `nbstripout` pre-commit hook, so
  the `.ipynb` in git holds code only. The results below are the committed
  artifacts from the original run.
- `results/latency.png` is the chart from that run with its title band cropped;
  the original title carried a project name specific to the deployment it was
  produced from.
- The question bank in the notebook is finance-domain, inherited from the
  fine-tune this stack was originally built for. Nothing in the benchmark
  depends on the domain — replace `QUESTIONS` with prompts representative of
  your own workload, keeping the difficulty tiers if you want the heatmaps to
  stay meaningful.

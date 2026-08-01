# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] — 2026-08-01

Initial public release.

### Added

- **Inference layer** — vLLM on GPU EC2 (`g5.2xlarge` by default) in an ECS
  cluster behind an internal ALB. Two services: one serving an upstream
  HuggingFace model, one serving custom weights unpacked from S3. Both share an
  EFS model cache so weights are downloaded once and reused across task
  restarts and instances.
- **Gateway layer** — LiteLLM on Fargate as a single OpenAI-compatible endpoint
  in front of every model, backed by RDS Postgres.
- **Observability layer** — self-hosted Langfuse (web, worker, ClickHouse,
  ElastiCache, two S3 buckets) for tracing, plus CloudWatch dashboards and
  alarms on an SNS topic.
- **Platform layer** — VPC across two availability zones with public, private
  and isolated subnets; Secrets Manager for all credentials; ECR; an SSM-only
  bastion with no SSH key and no open port 22.
- Optional GPU spot capacity with a termination handler that drains the
  instance on the two-minute warning, and `onDemandBaseCapacity` to hold a
  floor of guaranteed capacity.
- `Pulumi.example.yaml` documenting every configuration key.
- Operational scripts for resumable multipart upload of large model archives to
  S3, Pulumi state-bucket bootstrapping, and an optional SageMaker deployment
  path.
- Load-test notebook and published benchmark results — saturation at
  concurrency 32, roughly 2.7 req/s on a single A10G, 0 errors across 280
  requests.
- Offline verification suite: a static resource-inventory characterization
  harness, call-site signature checks, import purity checks, and a secret scan.
  The full gate runs in CI without AWS credentials.

### Security

- All secrets are stored in AWS Secrets Manager and injected as ECS task
  secrets, never as plaintext environment variables.
- `Pulumi.<stack>.yaml` is gitignored, since it carries an `encryptionsalt`
  alongside secret ciphertext.
- `gitleaks` and an account-identifier denylist run on every push and pull
  request.
- See [SECURITY.md](SECURITY.md) for what the defaults do and do not protect.
  Notably: both public ALBs are HTTP-only, and RDS ships with deletion
  protection disabled and no final snapshot.

### Known limitations

- The stack has not been deployed end to end since the restructuring that
  produced this release. Correctness is established statically — the declared
  resource graph, every call site, and every export name are pinned by tests —
  but not by a live deployment. A verification deployment is tracked as
  follow-up work.

[Unreleased]: https://github.com/kartikmanimuthu/llm-powerhouse/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/kartikmanimuthu/llm-powerhouse/releases/tag/v0.1.0

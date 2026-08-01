from dataclasses import dataclass, field

import pulumi


@dataclass
class InfraConfig:
    model: str
    instance_type: str
    ami_id: str
    gpu_count: int
    min_capacity: int
    max_capacity: int
    desired_capacity: int
    max_model_len: int
    gpu_memory_utilization: float
    root_volume_size_gb: int
    efs_performance_mode: str
    efs_throughput_mode: str
    region: str
    custom_model_s3_key: str
    litellm_task_cpu: str
    litellm_task_memory: str
    db_instance_class: str
    environment: str
    team: str
    cost_center: str
    use_spot: bool = False
    on_demand_base_capacity: int = 0
    langfuse_web_cpu: str = "2048"
    langfuse_web_memory: str = "4096"
    langfuse_worker_cpu: str = "2048"
    langfuse_worker_memory: str = "4096"
    clickhouse_cpu: str = "1024"
    clickhouse_memory: str = "8192"
    elasticache_node_type: str = "cache.t3.small"
    # Where the custom-weights service unpacks its archive, and the model name
    # it advertises on the OpenAI-compatible API.
    served_model_name: str = "custom-model"
    model_dir: str = "/models/custom-model"
    # Read via Config.get_secret, so this is an Output at runtime, not a plain
    # str. Annotating it as str made every downstream call site a type error.
    hf_token: pulumi.Output | str = field(default="", repr=False)
    aws_profile: str = ""


def load_config() -> InfraConfig:
    cfg = pulumi.Config("llm-powerhouse")
    aws_cfg = pulumi.Config("aws")
    return InfraConfig(
        model=cfg.get("model") or "google/gemma-4-E4B-it",
        instance_type=cfg.get("instanceType") or "g5.2xlarge",
        ami_id=cfg.get("amiId") or "",
        gpu_count=int(cfg.get("gpuCount") or "1"),
        min_capacity=int(cfg.get("minCapacity") or "0"),
        max_capacity=int(cfg.get("maxCapacity") or "3"),
        desired_capacity=int(cfg.get("desiredCapacity") or "1"),
        max_model_len=int(cfg.get("maxModelLen") or "8192"),
        gpu_memory_utilization=float(cfg.get("gpuMemoryUtilization") or "0.90"),
        root_volume_size_gb=int(cfg.get("rootVolumeSizeGb") or "100"),
        efs_performance_mode=cfg.get("efsPerformanceMode") or "generalPurpose",
        efs_throughput_mode=cfg.get("efsThroughputMode") or "elastic",
        # Required, with no default. A region default that disagrees with where
        # the stack is actually deployed is worse than an explicit error.
        region=aws_cfg.require("region"),
        custom_model_s3_key=cfg.get("customModelS3Key") or "models/custom-model.tar.gz",
        served_model_name=cfg.get("servedModelName") or "custom-model",
        model_dir=cfg.get("modelDir") or "/models/custom-model",
        litellm_task_cpu=cfg.get("litellmTaskCpu") or "1024",
        litellm_task_memory=cfg.get("litellmTaskMemory") or "2048",
        db_instance_class=cfg.get("dbInstanceClass") or "db.t3.medium",
        environment=cfg.get("environment") or "non-prod",
        team=cfg.get("team") or "ml-ops",
        cost_center=cfg.get("costCenter") or "platform-ai",
        use_spot=bool(cfg.get_bool("useSpot")),
        on_demand_base_capacity=int(cfg.get("onDemandBaseCapacity") or "0"),
        langfuse_web_cpu=cfg.get("langfuseWebCpu") or "2048",
        langfuse_web_memory=cfg.get("langfuseWebMemory") or "4096",
        langfuse_worker_cpu=cfg.get("langfuseWorkerCpu") or "2048",
        langfuse_worker_memory=cfg.get("langfuseWorkerMemory") or "4096",
        clickhouse_cpu=cfg.get("clickhouseCpu") or "1024",
        clickhouse_memory=cfg.get("clickhouseMemory") or "8192",
        elasticache_node_type=cfg.get("elasticacheNodeType") or "cache.t3.small",
        hf_token=cfg.get_secret("hfToken") or "",
        aws_profile=aws_cfg.get("profile") or "",
    )

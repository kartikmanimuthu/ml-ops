from dataclasses import dataclass


@dataclass
class TagConfig:
    environment: str
    team: str
    cost_center: str


def make_tags(cfg: TagConfig, name: str) -> dict:
    return {
        "Project": "llm-powerhouse",
        "ManagedBy": "pulumi",
        "Environment": cfg.environment,
        "Team": cfg.team,
        "CostCenter": cfg.cost_center,
        "Name": name,
    }

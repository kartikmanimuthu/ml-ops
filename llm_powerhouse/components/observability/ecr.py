from dataclasses import dataclass

import pulumi
import pulumi_aws as aws
import pulumi_command as command

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class LangfuseEcrOutputs:
    langfuse_web_repo: aws.ecr.Repository
    langfuse_web_url: pulumi.Output
    langfuse_worker_repo: aws.ecr.Repository
    langfuse_worker_url: pulumi.Output
    clickhouse_repo: aws.ecr.Repository
    clickhouse_url: pulumi.Output


def create_langfuse_ecr(
    region: str,
    tag_cfg: TagConfig,
    aws_profile: str = "",
) -> LangfuseEcrOutputs:

    def _repo(resource_name: str, repo_name: str, tag_name: str) -> aws.ecr.Repository:
        repo = aws.ecr.Repository(
            resource_name,
            name=repo_name,
            image_tag_mutability="MUTABLE",
            image_scanning_configuration=aws.ecr.RepositoryImageScanningConfigurationArgs(
                scan_on_push=True,
            ),
            tags=make_tags(tag_cfg, tag_name),
        )
        aws.ecr.LifecyclePolicy(
            f"{resource_name}-lifecycle",
            repository=repo.name,
            policy="""{
                "rules": [
                    {
                        "rulePriority": 1,
                        "description": "Remove untagged images older than 7 days",
                        "selection": {
                            "tagStatus": "untagged",
                            "countType": "sinceImagePushed",
                            "countUnit": "days",
                            "countNumber": 7
                        },
                        "action": {"type": "expire"}
                    },
                    {
                        "rulePriority": 2,
                        "description": "Keep last 3 images",
                        "selection": {
                            "tagStatus": "any",
                            "countType": "imageCountMoreThan",
                            "countNumber": 3
                        },
                        "action": {"type": "expire"}
                    }
                ]
            }""",
        )
        return repo

    web_repo = _repo(
        "langfuse-web-repo",
        "llm-powerhouse/langfuse-web",
        "llm-powerhouse-ecr-langfuse-web",
    )
    worker_repo = _repo(
        "langfuse-worker-repo",
        "llm-powerhouse/langfuse-worker",
        "llm-powerhouse-ecr-langfuse-worker",
    )
    clickhouse_repo = _repo(
        "langfuse-clickhouse-repo",
        "llm-powerhouse/langfuse-clickhouse",
        "llm-powerhouse-ecr-langfuse-clickhouse",
    )

    def _mirror(resource_name: str, source_image: str, repo_url: pulumi.Output) -> None:
        command.local.Command(
            resource_name,
            create=pulumi.Output.all(repo_url).apply(
                lambda args: (
                    f"docker pull {source_image} && "
                    f"docker tag {source_image} {args[0]}:latest && "
                    f"aws ecr get-login-password --region {region}"
                    + (f" --profile {aws_profile}" if aws_profile else "")
                    + f" | docker login --username AWS --password-stdin {args[0].split('/')[0]} && "
                    f"docker push {args[0]}:latest"
                )
            ),
            opts=pulumi.ResourceOptions(depends_on=[web_repo, worker_repo, clickhouse_repo]),
        )

    _mirror("mirror-langfuse-web", "langfuse/langfuse:3", web_repo.repository_url)
    _mirror("mirror-langfuse-worker", "langfuse/langfuse-worker:3", worker_repo.repository_url)
    _mirror(
        "mirror-clickhouse",
        "clickhouse/clickhouse-server:24.12.3.47",
        clickhouse_repo.repository_url,
    )

    return LangfuseEcrOutputs(
        langfuse_web_repo=web_repo,
        langfuse_web_url=web_repo.repository_url,
        langfuse_worker_repo=worker_repo,
        langfuse_worker_url=worker_repo.repository_url,
        clickhouse_repo=clickhouse_repo,
        clickhouse_url=clickhouse_repo.repository_url,
    )

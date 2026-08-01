from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class EcrOutputs:
    gemma_4_it_repo: aws.ecr.Repository
    gemma_4_it_url: pulumi.Output
    custom_gemma_4_repo: aws.ecr.Repository
    custom_gemma_4_url: pulumi.Output
    litellm_repo: aws.ecr.Repository
    litellm_url: pulumi.Output


def create_ecr(tag_cfg: TagConfig) -> EcrOutputs:
    def _repo(resource_name: str, repo_name: str, tag_name: str) -> aws.ecr.Repository:
        return aws.ecr.Repository(
            resource_name,
            name=repo_name,
            image_tag_mutability="MUTABLE",
            image_scanning_configuration=aws.ecr.RepositoryImageScanningConfigurationArgs(
                scan_on_push=True,
            ),
            tags=make_tags(tag_cfg, tag_name),
        )

    gemma_4_it_repo = _repo(
        "gemma-4-it-repo",
        "llm-powerhouse/gemma-4-it",
        "llm-powerhouse-ecr-gemma-4-it",
    )
    custom_gemma_4_repo = _repo(
        "custom-gemma-4-repo",
        "llm-powerhouse/custom-gemma-4",
        "llm-powerhouse-ecr-custom-gemma-4",
    )
    litellm_repo = _repo(
        "litellm-proxy-repo",
        "llm-powerhouse/litellm-proxy",
        "llm-powerhouse-ecr-litellm-proxy",
    )

    return EcrOutputs(
        gemma_4_it_repo=gemma_4_it_repo,
        gemma_4_it_url=gemma_4_it_repo.repository_url,
        custom_gemma_4_repo=custom_gemma_4_repo,
        custom_gemma_4_url=custom_gemma_4_repo.repository_url,
        litellm_repo=litellm_repo,
        litellm_url=litellm_repo.repository_url,
    )

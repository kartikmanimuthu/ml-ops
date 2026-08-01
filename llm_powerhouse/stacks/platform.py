"""Shared foundation: network, security groups, secrets, storage, registry, database, IAM, bastion.

Everything here is consumed by at least two of the three layers above it, which
is what makes it a layer rather than a component.

Three placements are worth explaining, because none is obvious from the module
name alone:

- The **model bucket** and the **ECR registry** live here rather than under
  ``inference`` because IAM grants against both, and the registry holds the
  gateway's image alongside the two inference images.
- **RDS** lives here rather than under ``gateway`` because the same Postgres
  instance backs both LiteLLM and Langfuse. It is shared data infrastructure,
  not a gateway component.

Putting any of the three one layer up would make ``platform`` depend on a layer
above it, which is the cycle this layering exists to avoid.
"""

from __future__ import annotations

from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.components.platform.bastion import BastionOutputs, create_bastion
from llm_powerhouse.components.platform.ecr import EcrOutputs, create_ecr
from llm_powerhouse.components.platform.iam import IamOutputs, create_iam_roles
from llm_powerhouse.components.platform.rds import RdsOutputs, create_rds
from llm_powerhouse.components.platform.s3 import S3Outputs, create_model_bucket
from llm_powerhouse.components.platform.secrets import (
    SecretsOutputs,
    create_db_url_secret,
    create_secrets,
)
from llm_powerhouse.components.platform.security_groups import (
    SecurityGroupOutputs,
    create_security_groups,
)
from llm_powerhouse.components.platform.vpc import VpcOutputs, create_vpc
from llm_powerhouse.config import InfraConfig
from llm_powerhouse.tags import TagConfig


@dataclass(frozen=True)
class PlatformOutputs:
    """Foundation handles consumed by the layers above.

    The component output dataclasses are held whole rather than flattened into
    two dozen fields. Re-listing every attribute would add a transcription step
    with no reader benefit, and the composed form reads closer to the call sites
    it feeds (``platform.vpc.private_subnet_ids``).
    """

    account_id: str
    vpc: VpcOutputs
    security_groups: SecurityGroupOutputs
    secrets: SecretsOutputs
    model_bucket: S3Outputs
    ecr: EcrOutputs
    rds: RdsOutputs
    litellm_db_secret_arn: pulumi.Output
    iam: IamOutputs
    bastion: BastionOutputs


def build(cfg: InfraConfig, tag_cfg: TagConfig) -> PlatformOutputs:
    vpc = create_vpc(cfg.region)
    security_groups = create_security_groups(vpc.vpc_id, tag_cfg)
    secrets = create_secrets(cfg.hf_token, tag_cfg)

    account_id = aws.get_caller_identity().account_id
    model_bucket = create_model_bucket(account_id, tag_cfg)
    ecr = create_ecr(tag_cfg)

    rds = create_rds(
        vpc_id=vpc.vpc_id,
        db_subnet_ids=vpc.db_subnet_ids,
        litellm_sg_id=security_groups.litellm_sg.id,
        db_password=secrets.litellm_db_password,
        db_instance_class=cfg.db_instance_class,
        tag_cfg=tag_cfg,
    )

    litellm_db_secret_arn = create_db_url_secret(
        db_endpoint=rds.endpoint,
        db_password=secrets.litellm_db_password,
        tag_cfg=tag_cfg,
    )

    # IAM is late in this layer: it grants against the secrets, the model
    # bucket, the database DSN and all three ECR repositories, so every one of
    # them must exist before the policies can reference them.
    iam = create_iam_roles(
        hf_secret_arn=secrets.hf_secret_arn,
        model_bucket_arn=model_bucket.bucket.arn,
        litellm_master_key_arn=secrets.litellm_master_key_arn,
        litellm_salt_key_arn=secrets.litellm_salt_key_arn,
        litellm_db_secret_arn=litellm_db_secret_arn,
        ecr_repo_arns=[
            ecr.gemma_4_it_repo.arn,
            ecr.custom_gemma_4_repo.arn,
            ecr.litellm_repo.arn,
        ],
        tag_cfg=tag_cfg,
    )

    bastion = create_bastion(
        public_subnet_ids=vpc.public_subnet_ids,
        bastion_sg_id=security_groups.bastion_sg.id,
        bastion_instance_profile_name=iam.bastion_instance_profile.name,
        tag_cfg=tag_cfg,
    )

    return PlatformOutputs(
        account_id=account_id,
        vpc=vpc,
        security_groups=security_groups,
        secrets=secrets,
        model_bucket=model_bucket,
        ecr=ecr,
        rds=rds,
        litellm_db_secret_arn=litellm_db_secret_arn,
        iam=iam,
        bastion=bastion,
    )

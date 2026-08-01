from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class SecretsOutputs:
    hf_secret_arn: pulumi.Output
    litellm_master_key_arn: pulumi.Output
    litellm_salt_key_arn: pulumi.Output
    litellm_db_password: pulumi.Output


def create_secrets(hf_token: pulumi.Input, tag_cfg: TagConfig) -> SecretsOutputs:
    hf_secret = aws.secretsmanager.Secret(
        "hf-token-secret",
        name="llm-powerhouse/hf-token",
        description="HuggingFace API token for model downloads",
        recovery_window_in_days=0,
        tags=make_tags(tag_cfg, "llm-powerhouse-hf-token"),
    )
    aws.secretsmanager.SecretVersion(
        "hf-token-secret-version",
        secret_id=hf_secret.id,
        secret_string=hf_token,
    )

    master_key_secret = aws.secretsmanager.Secret(
        "litellm-master-key-secret",
        name="llm-powerhouse/litellm-master-key",
        description="LiteLLM master API key",
        recovery_window_in_days=0,
        tags=make_tags(tag_cfg, "llm-powerhouse-litellm-master-key"),
    )
    aws.secretsmanager.SecretVersion(
        "litellm-master-key-version",
        secret_id=master_key_secret.id,
        secret_string="sk-litellm-placeholder-replace-me",
    )

    salt_key_secret = aws.secretsmanager.Secret(
        "litellm-salt-key-secret",
        name="llm-powerhouse/litellm-salt-key",
        description="LiteLLM salt key",
        recovery_window_in_days=0,
        tags=make_tags(tag_cfg, "llm-powerhouse-litellm-salt-key"),
    )
    aws.secretsmanager.SecretVersion(
        "litellm-salt-key-version",
        secret_id=salt_key_secret.id,
        secret_string="sk-salt-placeholder-replace-me",
    )

    db_password = pulumi.Output.secret("litellm-db-password-placeholder")

    return SecretsOutputs(
        hf_secret_arn=hf_secret.arn,
        litellm_master_key_arn=master_key_secret.arn,
        litellm_salt_key_arn=salt_key_secret.arn,
        litellm_db_password=db_password,
    )


def create_db_url_secret(
    db_endpoint: pulumi.Output,
    db_password: pulumi.Output,
    tag_cfg: TagConfig,
) -> pulumi.Output:
    db_secret = aws.secretsmanager.Secret(
        "litellm-db-secret",
        name="llm-powerhouse/litellm-db-url",
        description="LiteLLM PostgreSQL DSN",
        recovery_window_in_days=0,
        tags=make_tags(tag_cfg, "llm-powerhouse-litellm-db-url"),
    )
    aws.secretsmanager.SecretVersion(
        "litellm-db-secret-version",
        secret_id=db_secret.id,
        secret_string=pulumi.Output.all(db_endpoint, db_password).apply(
            lambda args: f"postgresql://litellm:{args[1]}@{args[0]}/litellm"
        ),
    )
    return db_secret.arn

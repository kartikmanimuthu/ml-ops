from dataclasses import dataclass

import pulumi
import pulumi_aws as aws
import pulumi_random as random

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class LangfuseSecretsOutputs:
    nextauth_secret_arn: pulumi.Output
    salt_secret_arn: pulumi.Output
    encryption_key_secret_arn: pulumi.Output
    clickhouse_password_secret_arn: pulumi.Output
    clickhouse_password: pulumi.Output


def create_langfuse_secrets(tag_cfg: TagConfig) -> LangfuseSecretsOutputs:
    nextauth_rand = random.RandomPassword(
        "langfuse-nextauth-rand",
        length=32,
        special=False,
    )
    nextauth_secret = aws.secretsmanager.Secret(
        "langfuse-nextauth-secret",
        name="llm-powerhouse/langfuse-nextauth-secret",
        description="Langfuse NextAuth session signing secret",
        recovery_window_in_days=0,
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-nextauth-secret"),
    )
    aws.secretsmanager.SecretVersion(
        "langfuse-nextauth-secret-version",
        secret_id=nextauth_secret.id,
        secret_string=nextauth_rand.result,
    )

    salt_rand = random.RandomPassword(
        "langfuse-salt-rand",
        length=32,
        special=False,
    )
    salt_secret = aws.secretsmanager.Secret(
        "langfuse-salt-secret",
        name="llm-powerhouse/langfuse-salt",
        description="Langfuse hashing salt",
        recovery_window_in_days=0,
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-salt"),
    )
    aws.secretsmanager.SecretVersion(
        "langfuse-salt-secret-version",
        secret_id=salt_secret.id,
        secret_string=salt_rand.result,
    )

    encryption_rand = random.RandomPassword(
        "langfuse-encryption-rand",
        length=64,
        special=False,
        lower=True,
        upper=False,
        numeric=True,
        override_special="abcdef",
    )
    encryption_secret = aws.secretsmanager.Secret(
        "langfuse-encryption-key-secret",
        name="llm-powerhouse/langfuse-encryption-key",
        description="Langfuse encryption key",
        recovery_window_in_days=0,
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-encryption-key"),
    )
    aws.secretsmanager.SecretVersion(
        "langfuse-encryption-key-version",
        secret_id=encryption_secret.id,
        secret_string=encryption_rand.result,
    )

    ch_rand = random.RandomPassword(
        "langfuse-clickhouse-password-rand",
        length=16,
        special=False,
    )
    ch_secret = aws.secretsmanager.Secret(
        "langfuse-clickhouse-password-secret",
        name="llm-powerhouse/langfuse-clickhouse-password",
        description="Langfuse ClickHouse password",
        recovery_window_in_days=0,
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-clickhouse-password"),
    )
    aws.secretsmanager.SecretVersion(
        "langfuse-clickhouse-password-version",
        secret_id=ch_secret.id,
        secret_string=ch_rand.result,
    )

    return LangfuseSecretsOutputs(
        nextauth_secret_arn=nextauth_secret.arn,
        salt_secret_arn=salt_secret.arn,
        encryption_key_secret_arn=encryption_secret.arn,
        clickhouse_password_secret_arn=ch_secret.arn,
        clickhouse_password=ch_rand.result,
    )


def create_langfuse_db_url_secret(
    db_endpoint: pulumi.Output,
    db_password: pulumi.Output,
    tag_cfg: TagConfig,
) -> pulumi.Output:
    db_secret = aws.secretsmanager.Secret(
        "langfuse-db-url-secret",
        name="llm-powerhouse/langfuse-db-url",
        description="Langfuse PostgreSQL DSN",
        recovery_window_in_days=0,
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-db-url"),
    )
    aws.secretsmanager.SecretVersion(
        "langfuse-db-url-secret-version",
        secret_id=db_secret.id,
        secret_string=pulumi.Output.all(db_endpoint, db_password).apply(
            lambda args: f"postgresql://litellm:{args[1]}@{args[0]}/langfuse"
        ),
    )
    return db_secret.arn

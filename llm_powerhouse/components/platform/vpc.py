from dataclasses import dataclass

import pulumi
import pulumi_awsx as awsx


@dataclass
class VpcOutputs:
    vpc: awsx.ec2.Vpc
    vpc_id: pulumi.Output
    public_subnet_ids: pulumi.Output
    private_subnet_ids: pulumi.Output
    db_subnet_ids: pulumi.Output


def create_vpc(region: str) -> VpcOutputs:
    vpc = awsx.ec2.Vpc(
        "llm-powerhouse-vpc",
        awsx.ec2.VpcArgs(
            cidr_block="10.0.0.0/16",
            number_of_availability_zones=2,
            subnet_specs=[
                awsx.ec2.SubnetSpecArgs(
                    type=awsx.ec2.SubnetType.PUBLIC,
                    cidr_mask=24,
                    name="public",
                ),
                awsx.ec2.SubnetSpecArgs(
                    type=awsx.ec2.SubnetType.PRIVATE,
                    cidr_mask=24,
                    name="private",
                ),
                awsx.ec2.SubnetSpecArgs(
                    type=awsx.ec2.SubnetType.ISOLATED,
                    cidr_mask=24,
                    name="db",
                ),
            ],
            subnet_strategy=awsx.ec2.SubnetAllocationStrategy.AUTO,
            nat_gateways=awsx.ec2.NatGatewayConfigurationArgs(
                strategy=awsx.ec2.NatGatewayStrategy.SINGLE,
            ),
            enable_dns_hostnames=True,
            enable_dns_support=True,
            tags={"Name": "llm-powerhouse-vpc", "Project": "llm-powerhouse"},
        ),
    )

    return VpcOutputs(
        vpc=vpc,
        vpc_id=vpc.vpc_id,
        public_subnet_ids=vpc.public_subnet_ids,
        private_subnet_ids=vpc.private_subnet_ids,
        db_subnet_ids=vpc.isolated_subnet_ids,
    )

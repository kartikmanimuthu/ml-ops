from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class MonitoringOutputs:
    sns_topic: aws.sns.Topic
    dashboard: aws.cloudwatch.Dashboard


def create_monitoring(
    cluster_name: pulumi.Output,
    alb_arn_suffix: pulumi.Output,
    target_group_arn_suffix: pulumi.Output,
    region: str,
    tag_cfg: TagConfig,
) -> MonitoringOutputs:

    sns_topic = aws.sns.Topic(
        "llm-powerhouse-alarms-topic",
        name="llm-powerhouse-alarms",
        tags=make_tags(tag_cfg, "llm-powerhouse-alarms"),
    )

    # Unhealthy host count alarm
    aws.cloudwatch.MetricAlarm(
        "unhealthy-hosts-alarm",
        name="llm-powerhouse-unhealthy-hosts",
        alarm_description="One or more ECS tasks are unhealthy",
        namespace="AWS/ApplicationELB",
        metric_name="UnHealthyHostCount",
        dimensions={
            "LoadBalancer": alb_arn_suffix,
            "TargetGroup": target_group_arn_suffix,
        },
        statistic="Maximum",
        period=60,
        evaluation_periods=3,
        threshold=0,
        comparison_operator="GreaterThanThreshold",
        treat_missing_data="notBreaching",
        alarm_actions=[sns_topic.arn],
        ok_actions=[sns_topic.arn],
        tags=make_tags(tag_cfg, "llm-powerhouse-unhealthy-hosts-alarm"),
    )

    # 5xx error rate alarm
    aws.cloudwatch.MetricAlarm(
        "5xx-errors-alarm",
        name="llm-powerhouse-5xx-errors",
        alarm_description="High 5xx error rate on ALB",
        namespace="AWS/ApplicationELB",
        metric_name="HTTPCode_Target_5XX_Count",
        dimensions={"LoadBalancer": alb_arn_suffix},
        statistic="Sum",
        period=300,
        evaluation_periods=2,
        threshold=10,
        comparison_operator="GreaterThanThreshold",
        treat_missing_data="notBreaching",
        alarm_actions=[sns_topic.arn],
        tags=make_tags(tag_cfg, "llm-powerhouse-5xx-errors-alarm"),
    )

    # High response time alarm (p99 > 30s)
    aws.cloudwatch.MetricAlarm(
        "high-latency-alarm",
        name="llm-powerhouse-high-latency",
        alarm_description="p99 response time exceeds 30 seconds",
        namespace="AWS/ApplicationELB",
        metric_name="TargetResponseTime",
        dimensions={"LoadBalancer": alb_arn_suffix},
        extended_statistic="p99",
        period=300,
        evaluation_periods=2,
        threshold=30,
        comparison_operator="GreaterThanThreshold",
        treat_missing_data="notBreaching",
        alarm_actions=[sns_topic.arn],
        tags=make_tags(tag_cfg, "llm-powerhouse-high-latency-alarm"),
    )

    # ECS service CPU alarm
    aws.cloudwatch.MetricAlarm(
        "high-cpu-alarm",
        name="llm-powerhouse-high-cpu",
        alarm_description="ECS service CPU utilization above 80%",
        namespace="AWS/ECS",
        metric_name="CPUUtilization",
        dimensions={"ClusterName": cluster_name, "ServiceName": "llm-powerhouse-vllm"},
        statistic="Average",
        period=300,
        evaluation_periods=2,
        threshold=80,
        comparison_operator="GreaterThanThreshold",
        treat_missing_data="notBreaching",
        alarm_actions=[sns_topic.arn],
        tags=make_tags(tag_cfg, "llm-powerhouse-high-cpu-alarm"),
    )

    # CloudWatch Dashboard
    dashboard_body = pulumi.Output.all(
        cluster_name, alb_arn_suffix, target_group_arn_suffix, region
    ).apply(
        lambda args: (
            f"""{{
  "widgets": [
    {{
      "type": "metric",
      "properties": {{
        "title": "ALB Request Count",
        "metrics": [["AWS/ApplicationELB", "RequestCount", "LoadBalancer", "{args[1]}"]],
        "period": 60,
        "stat": "Sum",
        "region": "{args[3]}"
      }}
    }},
    {{
      "type": "metric",
      "properties": {{
        "title": "Target Response Time (p50/p99)",
        "metrics": [
          ["AWS/ApplicationELB", "TargetResponseTime", "LoadBalancer", "{args[1]}", {{"stat": "p50"}}],
          ["AWS/ApplicationELB", "TargetResponseTime", "LoadBalancer", "{args[1]}", {{"stat": "p99"}}]
        ],
        "period": 60,
        "region": "{args[3]}"
      }}
    }},
    {{
      "type": "metric",
      "properties": {{
        "title": "Healthy / Unhealthy Hosts",
        "metrics": [
          ["AWS/ApplicationELB", "HealthyHostCount", "LoadBalancer", "{args[1]}", "TargetGroup", "{args[2]}"],
          ["AWS/ApplicationELB", "UnHealthyHostCount", "LoadBalancer", "{args[1]}", "TargetGroup", "{args[2]}"]
        ],
        "period": 60,
        "stat": "Average",
        "region": "{args[3]}"
      }}
    }},
    {{
      "type": "metric",
      "properties": {{
        "title": "ECS CPU & Memory",
        "metrics": [
          ["AWS/ECS", "CPUUtilization", "ClusterName", "{args[0]}", "ServiceName", "llm-powerhouse-vllm"],
          ["AWS/ECS", "MemoryUtilization", "ClusterName", "{args[0]}", "ServiceName", "llm-powerhouse-vllm"]
        ],
        "period": 60,
        "stat": "Average",
        "region": "{args[3]}"
      }}
    }},
    {{
      "type": "metric",
      "properties": {{
        "title": "HTTP 5xx Errors",
        "metrics": [["AWS/ApplicationELB", "HTTPCode_Target_5XX_Count", "LoadBalancer", "{args[1]}"]],
        "period": 60,
        "stat": "Sum",
        "region": "{args[3]}"
      }}
    }}
  ]
}}"""
        )
    )

    dashboard = aws.cloudwatch.Dashboard(
        "llm-powerhouse-dashboard",
        dashboard_name="llm-powerhouse",
        dashboard_body=dashboard_body,
    )

    return MonitoringOutputs(sns_topic=sns_topic, dashboard=dashboard)

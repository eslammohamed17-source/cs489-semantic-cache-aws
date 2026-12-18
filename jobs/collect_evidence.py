#!/usr/bin/env python3
"""Job - record what is actually deployed (read-only AWS API calls with the worker's IAM role).

The report tables (EC2 instance / AMI / key pair / EBS, VPC and subnets, security groups, S3
settings, IAM policies, Auto Scaling, CloudWatch, Lambda, ECS) and the architecture diagram are
generated from this file, so they always match the running stack.
Output: results/<RUN_ID>/aws_evidence.json
"""
import datetime
import json
import os
import sys
import traceback
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from semcache import config, datasets, envinfo  # noqa: E402

R = config.AWS_REGION
PROJECT = os.environ.get("PROJECT", "semcache")
STACK = os.environ.get("STACK_NAME", PROJECT)


def c(name):
    return boto3.client(name, region_name=R)


def tagname(tags):
    return next((t["Value"] for t in tags or [] if t["Key"] == "Name"), None)


def section(fn):
    try:
        return fn()
    except Exception as e:
        traceback.print_exc()
        return {"error": f"{type(e).__name__}: {e}"}


def stack():
    cf = c("cloudformation")
    s = cf.describe_stacks(StackName=STACK)["Stacks"][0]
    res = []
    for page in cf.get_paginator("list_stack_resources").paginate(StackName=STACK):
        res += [{"logical": r["LogicalResourceId"], "type": r["ResourceType"],
                 "physical": r.get("PhysicalResourceId"), "status": r["ResourceStatus"]}
                for r in page["StackResourceSummaries"]]
    return {"name": s["StackName"], "status": s["StackStatus"],
            "created": s["CreationTime"].isoformat(timespec="seconds"),
            "parameters": {p["ParameterKey"]: p.get("ParameterValue") for p in s.get("Parameters", [])},
            "outputs": {o["OutputKey"]: o["OutputValue"] for o in s.get("Outputs", [])
                        if o["OutputKey"] not in ("ApiKeySecretArn",)},
            "resource_count": len(res), "resource_types": sorted({r["type"] for r in res}),
            "resources": res}


def instances():
    ec2 = c("ec2")
    out = []
    pages = ec2.get_paginator("describe_instances").paginate(
        Filters=[{"Name": "tag:Project", "Values": [PROJECT]},
                 {"Name": "instance-state-name", "Values": ["pending", "running", "stopping", "stopped"]}])
    vols, amis = {}, {}
    for page in pages:
        for r in page["Reservations"]:
            for i in r["Instances"]:
                tags = {t["Key"]: t["Value"] for t in i.get("Tags", [])}
                vids = [b["Ebs"]["VolumeId"] for b in i.get("BlockDeviceMappings", []) if "Ebs" in b]
                if vids:
                    for v in ec2.describe_volumes(VolumeIds=vids)["Volumes"]:
                        vols[v["VolumeId"]] = {"size_gb": v["Size"], "type": v["VolumeType"],
                                               "encrypted": v["Encrypted"], "iops": v.get("Iops"),
                                               "throughput": v.get("Throughput")}
                if i["ImageId"] not in amis:
                    im = ec2.describe_images(ImageIds=[i["ImageId"]])["Images"]
                    amis[i["ImageId"]] = {"name": im[0]["Name"], "owner": im[0]["OwnerId"],
                                          "description": im[0].get("Description")} if im else {}
                out.append({
                    "instance_id": i["InstanceId"], "name": tags.get("Name"), "role": tags.get("Role"),
                    "asg": tags.get("aws:autoscaling:groupName"), "type": i["InstanceType"],
                    "state": i["State"]["Name"], "az": i["Placement"]["AvailabilityZone"],
                    "subnet": i.get("SubnetId"), "private_ip": i.get("PrivateIpAddress"),
                    "public_ip": i.get("PublicIpAddress"), "ami": i["ImageId"], "ami_info": amis[i["ImageId"]],
                    "key_pair": i.get("KeyName"), "iam_profile": (i.get("IamInstanceProfile") or {}).get("Arn", "").split("/")[-1],
                    "security_groups": [g["GroupName"] for g in i.get("SecurityGroups", [])],
                    "imdsv2": i.get("MetadataOptions", {}).get("HttpTokens"),
                    "monitoring": i.get("Monitoring", {}).get("State"),
                    "launch_time": i["LaunchTime"].isoformat(timespec="seconds"),
                    "volumes": [dict(volume_id=v, **vols[v]) for v in vids if v in vols]})
    return out


def network():
    ec2 = c("ec2")
    f = [{"Name": "tag:Project", "Values": [PROJECT]}]
    vpcs = ec2.describe_vpcs(Filters=f)["Vpcs"]
    vpc = vpcs[0]["VpcId"]
    vf = [{"Name": "vpc-id", "Values": [vpc]}]
    rts = ec2.describe_route_tables(Filters=vf)["RouteTables"]
    rt_of = {}
    for rt in rts:
        routes = [{"dest": r.get("DestinationCidrBlock") or r.get("DestinationPrefixListId"),
                   "target": r.get("GatewayId") or r.get("NatGatewayId") or r.get("VpcEndpointId") or "local"}
                  for r in rt["Routes"]]
        for a in rt.get("Associations", []):
            if a.get("SubnetId"):
                rt_of[a["SubnetId"]] = {"route_table": tagname(rt.get("Tags")), "routes": routes}
    subnets = [{"id": s["SubnetId"], "name": tagname(s.get("Tags")), "cidr": s["CidrBlock"],
                "az": s["AvailabilityZone"], "public_ip_on_launch": s["MapPublicIpOnLaunch"],
                **rt_of.get(s["SubnetId"], {})}
               for s in ec2.describe_subnets(Filters=vf)["Subnets"]]
    nats = [{"id": n["NatGatewayId"], "subnet": n["SubnetId"], "state": n["State"],
             "public_ip": n["NatGatewayAddresses"][0].get("PublicIp") if n.get("NatGatewayAddresses") else None}
            for n in ec2.describe_nat_gateways(Filters=vf)["NatGateways"] if n["State"] != "deleted"]
    igws = [g["InternetGatewayId"] for g in ec2.describe_internet_gateways(
        Filters=[{"Name": "attachment.vpc-id", "Values": [vpc]}])["InternetGateways"]]
    eps = [{"service": e["ServiceName"], "type": e["VpcEndpointType"]}
           for e in ec2.describe_vpc_endpoints(Filters=vf)["VpcEndpoints"]]
    sgs = []
    for g in ec2.describe_security_groups(Filters=vf)["SecurityGroups"]:
        if g["GroupName"] == "default":
            continue

        def rules(perms):
            rr = []
            for p in perms:
                port = "all" if p.get("IpProtocol") == "-1" else f"{p.get('FromPort')}" + (
                    f"-{p.get('ToPort')}" if p.get("ToPort") != p.get("FromPort") else "")
                srcs = [x["CidrIp"] for x in p.get("IpRanges", [])] + \
                       [x["GroupId"] for x in p.get("UserIdGroupPairs", [])]
                rr += [{"proto": p.get("IpProtocol"), "port": port, "peer": s} for s in srcs]
            return rr
        sgs.append({"id": g["GroupId"], "name": g["GroupName"], "description": g["Description"],
                    "inbound": rules(g["IpPermissions"]), "outbound": rules(g["IpPermissionsEgress"])})
    names = {g["id"]: g["name"] for g in sgs}
    for g in sgs:
        for r in g["inbound"] + g["outbound"]:
            r["peer"] = names.get(r["peer"], r["peer"])
    return {"vpc_id": vpc, "vpc_cidr": vpcs[0]["CidrBlock"], "subnets": sorted(subnets, key=lambda s: s["cidr"]),
            "nat_gateways": nats, "internet_gateways": igws, "endpoints": eps, "security_groups": sgs}


def s3():
    s = c("s3")
    b = config.S3_BUCKET
    d = {"bucket": b}
    d["versioning"] = s.get_bucket_versioning(Bucket=b).get("Status")
    d["public_access_block"] = s.get_public_access_block(Bucket=b)["PublicAccessBlockConfiguration"]
    d["encryption"] = s.get_bucket_encryption(Bucket=b)["ServerSideEncryptionConfiguration"]["Rules"][0][
        "ApplyServerSideEncryptionByDefault"]["SSEAlgorithm"]
    d["lifecycle"] = [r["ID"] for r in s.get_bucket_lifecycle_configuration(Bucket=b)["Rules"]]
    d["policy_statements"] = [st.get("Sid") for st in json.loads(s.get_bucket_policy(Bucket=b)["Policy"])["Statement"]]
    layout = {}
    for page in s.get_paginator("list_objects_v2").paginate(Bucket=b):
        for o in page.get("Contents", []):
            top = o["Key"].split("/")[0]
            if top == "results" and o["Key"].count("/") >= 2:
                top = "results/" + o["Key"].split("/")[1]
            L = layout.setdefault(top, {"objects": 0, "mb": 0.0})
            L["objects"] += 1
            L["mb"] += o["Size"] / 1e6
    d["layout"] = {k: {"objects": v["objects"], "mb": round(v["mb"], 1)} for k, v in sorted(layout.items())}
    return d


def iam():
    i = c("iam")
    out = {}
    for role in ["worker-role", "web-role", "task-role", "task-execution-role", "idle-stopper-role",
                 "eks-cluster-role", "eks-node-role", "eks-pod-role"]:
        name = f"{PROJECT}-{role}"
        try:
            att = i.list_attached_role_policies(RoleName=name)["AttachedPolicies"]
            pols = []
            for a in att:
                if a["PolicyArn"].startswith("arn:aws:iam::aws:"):
                    pols.append({"name": a["PolicyName"], "aws_managed": True})
                    continue
                p = i.get_policy(PolicyArn=a["PolicyArn"])["Policy"]
                doc = i.get_policy_version(PolicyArn=a["PolicyArn"], VersionId=p["DefaultVersionId"])["PolicyVersion"]["Document"]
                pols.append({"name": a["PolicyName"], "aws_managed": False, "statements": [
                    {"sid": st.get("Sid"), "actions": st["Action"] if isinstance(st["Action"], list) else [st["Action"]],
                     "resources": st["Resource"] if isinstance(st["Resource"], list) else [st["Resource"]],
                     "condition": st.get("Condition")} for st in doc["Statement"]]})
            out[name] = pols
        except Exception as e:
            out[name] = {"error": str(e)}
    try:
        g = i.get_group(GroupName=f"{PROJECT}-team")
        out["team_group"] = {"name": g["Group"]["GroupName"], "users": [u["UserName"] for u in g["Users"]]}
    except Exception as e:
        out["team_group"] = {"error": str(e)}
    return out


def scaling():
    a = c("autoscaling")
    g = a.describe_auto_scaling_groups(AutoScalingGroupNames=[config.ASG_NAME])["AutoScalingGroups"][0]
    pol = a.describe_policies(AutoScalingGroupName=config.ASG_NAME)["ScalingPolicies"]
    lt = g.get("LaunchTemplate") or {}
    ltd = c("ec2").describe_launch_template_versions(LaunchTemplateId=lt["LaunchTemplateId"],
                                                       Versions=[lt.get("Version", "$Latest")])["LaunchTemplateVersions"][0]
    data = ltd["LaunchTemplateData"]
    elb = c("elbv2")
    lb = elb.describe_load_balancers(Names=[f"{PROJECT}-alb"])["LoadBalancers"][0]
    tgs = elb.describe_target_groups(LoadBalancerArn=lb["LoadBalancerArn"])["TargetGroups"]
    listeners = elb.describe_listeners(LoadBalancerArn=lb["LoadBalancerArn"])["Listeners"]
    health = {}
    for t in tgs:
        health[t["TargetGroupName"]] = [{"target": h["Target"]["Id"], "az": h["Target"].get("AvailabilityZone"),
                                         "state": h["TargetHealth"]["State"]}
                                        for h in elb.describe_target_health(TargetGroupArn=t["TargetGroupArn"])["TargetHealthDescriptions"]]
    return {
        "asg": {"name": g["AutoScalingGroupName"], "min": g["MinSize"], "max": g["MaxSize"],
                "desired": g["DesiredCapacity"], "azs": g["AvailabilityZones"],
                "health_check": g["HealthCheckType"], "grace_s": g["HealthCheckGracePeriod"],
                "instances": [{"id": i["InstanceId"], "az": i["AvailabilityZone"], "state": i["LifecycleState"]}
                              for i in g["Instances"]]},
        "launch_template": {"id": lt.get("LaunchTemplateId"), "name": ltd.get("LaunchTemplateName"),
                            "version": ltd.get("VersionNumber"), "instance_type": data.get("InstanceType"),
                            "ami": data.get("ImageId"), "key_pair": data.get("KeyName"),
                            "imdsv2": data.get("MetadataOptions", {}).get("HttpTokens"),
                            "detailed_monitoring": data.get("Monitoring", {}).get("Enabled")},
        "policies": [{"name": p["PolicyName"], "type": p["PolicyType"],
                      "metric": p.get("TargetTrackingConfiguration", {}).get("PredefinedMetricSpecification", {}).get("PredefinedMetricType"),
                      "target": p.get("TargetTrackingConfiguration", {}).get("TargetValue")} for p in pol],
        "alb": {"name": lb["LoadBalancerName"], "dns": lb["DNSName"], "scheme": lb["Scheme"],
                "azs": [z["ZoneName"] for z in lb["AvailabilityZones"]],
                "listeners": [{"port": l["Port"], "protocol": l["Protocol"]} for l in listeners]},
        "target_groups": [{"name": t["TargetGroupName"], "port": t["Port"], "type": t["TargetType"],
                           "health_check": t.get("HealthCheckPath")} for t in tgs],
        "target_health": health}


def monitoring():
    cw = c("cloudwatch")
    alarms = [{"name": a["AlarmName"], "state": a["StateValue"], "metric": a.get("MetricName"),
               "threshold": a.get("Threshold"), "comparison": a.get("ComparisonOperator"),
               "description": a.get("AlarmDescription")}
              for a in cw.describe_alarms(AlarmNamePrefix=PROJECT)["MetricAlarms"]]
    scaling_alarms = [a["AlarmName"] for a in cw.describe_alarms(AlarmNamePrefix="TargetTracking-")["MetricAlarms"]
                      if config.ASG_NAME in a["AlarmName"]]
    dashboards = [d["DashboardName"] for d in cw.list_dashboards(DashboardNamePrefix=PROJECT)["DashboardEntries"]]
    groups = [{"name": g["logGroupName"], "retention_days": g.get("retentionInDays"), "stored_mb": round(g.get("storedBytes", 0) / 1e6, 2)}
              for g in c("logs").describe_log_groups(logGroupNamePrefix=f"/{PROJECT}/")["logGroups"]]
    return {"alarms": alarms, "target_tracking_alarms": scaling_alarms, "dashboards": dashboards, "log_groups": groups}


def lambda_fn():
    fn = f"{PROJECT}-idle-stopper"
    cfg = c("lambda").get_function_configuration(FunctionName=fn)
    since = int((datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=24)).timestamp() * 1000)
    ev = c("logs").filter_log_events(logGroupName=f"/aws/lambda/{fn}", startTime=since, filterPattern='"action"')
    decisions = []
    for e in ev.get("events", [])[-12:]:
        try:
            d = json.loads(e["message"])
            d["utc"] = datetime.datetime.fromtimestamp(e["timestamp"] / 1000, datetime.timezone.utc).isoformat(timespec="seconds")
            decisions.append(d)
        except Exception:
            pass
    return {"name": cfg["FunctionName"], "runtime": cfg["Runtime"], "role": cfg["Role"].split("/")[-1],
            "timeout_s": cfg["Timeout"], "memory_mb": cfg["MemorySize"],
            "env": {k: v for k, v in cfg.get("Environment", {}).get("Variables", {}).items()},
            "recent_decisions": decisions}


def containers():
    ecs = c("ecs")
    svc = ecs.describe_services(cluster=os.environ.get("ECS_CLUSTER", f"{PROJECT}-cluster"),
                                services=[os.environ.get("ECS_SERVICE", f"{PROJECT}-gateway")])["services"][0]
    tasks = ecs.list_tasks(cluster=svc["clusterArn"], serviceName=svc["serviceName"])["taskArns"]
    td = []
    if tasks:
        td = [{"task": t["taskArn"].split("/")[-1], "az": t.get("availabilityZone"), "status": t["lastStatus"],
               "cpu": t.get("cpu"), "memory": t.get("memory"), "launch_type": t.get("launchType")}
              for t in ecs.describe_tasks(cluster=svc["clusterArn"], tasks=tasks)["tasks"]]
    imgs = c("ecr").describe_images(repositoryName=f"{PROJECT}-gateway")["imageDetails"]
    imgs = sorted(imgs, key=lambda i: i["imagePushedAt"], reverse=True)[:3]
    return {"service": svc["serviceName"], "status": svc["status"], "desired": svc["desiredCount"],
            "running": svc["runningCount"], "launch_type": svc.get("launchType"),
            "task_definition": svc["taskDefinition"].split("/")[-1], "tasks": td,
            "images": [{"tags": i.get("imageTags"), "size_mb": round(i["imageSizeInBytes"] / 1e6),
                        "pushed": i["imagePushedAt"].isoformat(timespec="seconds"),
                        "scan": (i.get("imageScanStatus") or {}).get("status")} for i in imgs]}


def kubernetes():
    """Amazon EKS layer (stack semcache-eks): cluster, managed node group, add-ons, Pod Identity, plus what
    jobs/deploy_eks.sh and jobs/eks_hpa_test.py recorded with kubectl."""
    eks = c("eks")
    name = f"{PROJECT}-eks"
    cl = eks.describe_cluster(name=name)["cluster"]
    ngs = []
    for ng in eks.list_nodegroups(clusterName=name)["nodegroups"]:
        g = eks.describe_nodegroup(clusterName=name, nodegroupName=ng)["nodegroup"]
        ngs.append({"name": ng, "status": g["status"], "instance_types": g.get("instanceTypes"),
                    "ami_type": g.get("amiType"), "capacity_type": g.get("capacityType"),
                    "scaling": g.get("scalingConfig"), "subnets": g.get("subnets"),
                    "asg": [a["name"] for a in g.get("resources", {}).get("autoScalingGroups", [])]})
    run = config.run_results_dir()
    hpa = json.loads((run / "eks_hpa_summary.json").read_text()) if (run / "eks_hpa_summary.json").exists() else {}
    stack_res = []
    try:
        cf = c("cloudformation")
        for page in cf.get_paginator("list_stack_resources").paginate(StackName=f"{PROJECT}-eks"):
            stack_res += [r["ResourceType"] for r in page["StackResourceSummaries"]]
    except Exception as e:  # the worker may not be allowed to read the second stack
        stack_res = [f"unavailable: {type(e).__name__}"]
    return {"cluster": name, "version": cl["version"], "status": cl["status"],
            "platform_version": cl.get("platformVersion"),
            "endpoint_public": cl["resourcesVpcConfig"].get("endpointPublicAccess"),
            "endpoint_private": cl["resourcesVpcConfig"].get("endpointPrivateAccess"),
            "subnets": cl["resourcesVpcConfig"].get("subnetIds"),
            "cluster_security_group": cl["resourcesVpcConfig"].get("clusterSecurityGroupId"),
            "auth_mode": (cl.get("accessConfig") or {}).get("authenticationMode"),
            "logging": [t for L in cl.get("logging", {}).get("clusterLogging", []) if L.get("enabled") for t in L["types"]],
            "nodegroups": ngs, "addons": eks.list_addons(clusterName=name)["addons"],
            "pod_identity": [{"namespace": a["namespace"], "service_account": a["serviceAccount"]}
                             for a in eks.list_pod_identity_associations(clusterName=name)["associations"]],
            "stack_resource_count": len(stack_res), "stack_resource_types": sorted(set(stack_res)),
            "hpa_test": hpa}


def main():
    envinfo.write_run_info("collect_evidence")
    ev = {"region": R, "collected_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
          "stack": section(stack), "instances": section(instances), "network": section(network),
          "s3": section(s3), "iam": section(iam), "scaling": section(scaling),
          "monitoring": section(monitoring), "lambda": section(lambda_fn), "containers": section(containers),
          "kubernetes": section(kubernetes)}
    out = config.run_results_dir() / "aws_evidence.json"
    out.write_text(json.dumps(ev, indent=2, default=str))
    bad = [k for k, v in ev.items() if isinstance(v, dict) and "error" in v]
    print(f"[evidence] wrote {out.name}; sections with errors: {bad or 'none'}")
    datasets.publish(out, config.run_results_dir() / "env_collect_evidence.json")


if __name__ == "__main__":
    main()

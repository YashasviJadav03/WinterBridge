"""Reset the demo workspace table (developer credentials only, never run during judging)."""

from __future__ import annotations

import argparse
import sys

import boto3


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset WinterBridge DynamoDB table.")
    parser.add_argument("--stack", required=True, help="CloudFormation stack name")
    parser.add_argument("--region", default="ap-south-1", help="AWS region")
    parser.add_argument("--confirm", action="store_true", help="Required safety flag")
    args = parser.parse_args()

    if not args.confirm:
        print("Refusing to reset without --confirm.", file=sys.stderr)
        return 1

    cfn = boto3.client("cloudformation", region_name=args.region)
    stacks = cfn.describe_stacks(StackName=args.stack)["Stacks"]
    outputs = {o["OutputKey"]: o["OutputValue"] for o in stacks[0].get("Outputs", [])}
    table_name = outputs["TableName"]

    ddb = boto3.client("dynamodb", region_name=args.region)
    deleted = 0
    kwargs = {
        "TableName": table_name,
        "ProjectionExpression": "#pk, #sk",
        "ExpressionAttributeNames": {"#pk": "PK", "#sk": "SK"},
    }
    while True:
        resp = ddb.scan(**kwargs)
        items = resp.get("Items", [])
        for i in range(0, len(items), 25):
            batch = items[i : i + 25]
            ddb.batch_write_item(
                RequestItems={
                    table_name: [{"DeleteRequest": {"Key": item}} for item in batch]
                }
            )
            deleted += len(batch)
        lek = resp.get("LastEvaluatedKey")
        if not lek:
            break
        kwargs["ExclusiveStartKey"] = lek

    print(f"Deleted {deleted} items from {table_name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

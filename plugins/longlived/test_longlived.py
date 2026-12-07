import argparse
import asyncio
import json
import os
from quantnet_mq.rpcclient import RPCClient
from quantnet_mq.schema.models import Schema


async def main():
    parser = argparse.ArgumentParser(description="Submit or manage a long-lived experiment via longlived plugin")
    parser.add_argument(
        "--exp-type",
        default="entanglement",
        choices=["entanglement", "spg", "shared_monitor", "shared_resident", "bsm"],
    )
    parser.add_argument("--nodes", default="LBNL-Q,UCB-Q", help="Comma-separated node IDs")
    parser.add_argument("--duration", type=float, default=60.0, help="Total duration in seconds")
    parser.add_argument("--interval", type=float, default=2.0, help="Wakeup interval in seconds")
    parser.add_argument("--mode", default=None, choices=["periodic_burst", "continuous_resident"])
    parser.add_argument("--on-oos", default="pause", choices=["pause", "continue", "fail"])
    parser.add_argument("--ttl", type=int, default=86400, help="Raw tick retention TTL in seconds")
    parser.add_argument("--rid", default=None, help="Existing request ID to query/control instead of submitting")
    parser.add_argument("--action", default="status", choices=["status", "ticks", "pause", "resume", "cancel"])
    args = parser.parse_args()

    schema_path = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "schema", "longlived.yaml"))
    Schema.load_schema(schema_path, ns="longlived")

    client = RPCClient(f"longlived-cli-{os.getpid()}", host=os.getenv("HOST", "localhost"))
    client.set_handler("longlivedRequest", None, "quantnet_mq.schema.models.longlived.longlivedRequest")
    client.set_handler("longlivedQuery", None, "quantnet_mq.schema.models.longlived.longlivedQuery")
    await client.start()

    try:
        if args.rid:
            payload = {"rid": args.rid, "action": args.action}
            res = json.loads(await client.call("longlivedQuery", payload, timeout=20.0))
            print(json.dumps(res, indent=2))
            return

        nodes = [n.strip() for n in args.nodes.split(",") if n.strip()]
        schedule = {
            "duration_sec": args.duration,
            "interval_sec": args.interval,
            "on_out_of_spec": args.on_oos,
            "tick_ttl_sec": args.ttl,
        }
        if args.mode:
            schedule["execution_mode"] = args.mode

        req_msg = {"nodes": nodes, "expType": args.exp_type, "schedule": schedule}
        resp = json.loads(await client.call("longlivedRequest", req_msg, timeout=20.0))
        print("Submitted:", json.dumps(resp, indent=2))

        rid = resp.get("rid")
        if rid and resp.get("status", {}).get("code") == 8:
            await asyncio.sleep(min(args.interval * 2 + 2.0, args.duration))
            ticks_res = json.loads(await client.call("longlivedQuery", {"rid": rid, "action": "ticks"}, timeout=20.0))
            print("Ticks:", json.dumps(ticks_res, indent=2))
            cancel_res = json.loads(await client.call("longlivedQuery", {"rid": rid, "action": "cancel"}, timeout=20.0))
            print("Cancelled:", json.dumps(cancel_res, indent=2))
    finally:
        await client.stop()


if __name__ == "__main__":
    asyncio.run(main())

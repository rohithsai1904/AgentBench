import argparse,sys

from .viewer import print_trace
from .render_runs import format_run, format_runs
from .client import AgentBench, AgentBenchError

def main(argv=None):
    p = argparse.ArgumentParser(prog="agentbench")
    p.add_argument("--base-url", default="http://localhost:8000")
    p.add_argument("--api-key")

    sub = p.add_subparsers(dest="cmd", required=True)
    show = sub.add_parser("show",help="print one trace as a tree")
    show.add_argument("trace_id")

    runs = sub.add_parser("runs", help="list evaluation runs")
    runs.add_argument("--project-id")
    runs.add_argument("--experiment-id")
    runs.add_argument("--dataset")
    runs.add_argument("--status")
    runs.add_argument("--limit", type=int)
    runs.add_argument("--offset", type=int)

    run = sub.add_parser("run", help="print one evaluation run")
    run.add_argument("run_id")

    args = p.parse_args(argv)
    client = AgentBench(args.base_url, args.api_key)

    try:
        if args.cmd == "show":
            print_trace(client.get_trace(args.trace_id))
        elif args.cmd == "runs":
            filters = {}
            if args.project_id is not None:
                filters["project_id"] = args.project_id
            if args.experiment_id is not None:
                filters["experiment_id"] = args.experiment_id
            if args.dataset is not None:
                filters["dataset"] = args.dataset
            if args.status is not None:
                filters["status"] = args.status
            if args.limit is not None:
                filters["limit"] = args.limit
            if args.offset is not None:
                filters["offset"] = args.offset
            print(format_runs(client.list_runs(**filters)))
        elif args.cmd == "run":
            print(format_run(client.get_run(args.run_id)))
    except AgentBenchError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0

if __name__=='__main__':
    raise SystemExit(main(sys.argv[1:]))

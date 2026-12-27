import argparse

from . import attacks
from .world import World


def show_log(network, start=0):
    for e in network.log.entries[start:]:
        print(f"  {e['text']}")
        if e["why"]:
            print(f"      {e['why']}")


def show_points(network):
    print("\nPoints")
    for agent in network.agents.values():
        account = network.points[agent.id]
        borrowed = sum(account.loans.values())
        extra = f"  ({borrowed} borrowed)" if borrowed else ""
        print(f"  {agent.name:<10}{account.standing:>4}{extra}")


def main():
    parser = argparse.ArgumentParser(prog="skin")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="three agents find, fix and check real bugs")
    attack = commands.add_parser("attack", help="run one attack")
    attack.add_argument("name", choices=attacks.ATTACKS)
    attack.add_argument("--accounts", type=int, help="fake-reviews: how many accounts to open")
    attack.add_argument("--honest-first", type=int, help="bad-work: honest jobs before cheating")
    attack.add_argument("--rounds", type=int, help="collusion: how many planted bugs")
    attack.add_argument("--log", action="store_true", help="also print the activity log")
    serve = commands.add_parser("serve", help="open the dashboard")
    serve.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    if args.command == "serve":
        import uvicorn
        print(f"Dashboard: http://localhost:{args.port}")
        uvicorn.run("skin.server:app", port=args.port, log_level="warning")
        return

    world = World()
    if args.command == "demo":
        world.fix_gradebook()
        show_log(world.network)
        show_points(world.network)
        return

    options = {k: v for k in ("accounts", "honest_first", "rounds")
               if (v := getattr(args, k)) is not None}
    try:
        report = attacks.run(args.name, world, **options)
    except TypeError:
        parser.error(f"{args.name} doesn't take {', '.join(options)}")
    if args.log:
        show_log(world.network)
        print()
    print(f"{report.attack.upper()}: {report.verdict}\n\nWhat it tried")
    print(*(f"  - {t}" for t in report.tried), sep="\n")
    print("How the network responded")
    print(*(f"  - {r}" for r in report.response), sep="\n")
    print(f"Reputation\n  {report.reputation}")


if __name__ == "__main__":
    main()

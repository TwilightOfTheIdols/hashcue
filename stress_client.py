"""Call the read-only memory MCP stress server from a shell."""

import argparse
import asyncio
from contextlib import asynccontextmanager
import json

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from memory_chat import memory_call


STRESS_URL = "http://127.0.0.1:8769/mcp"


@asynccontextmanager
async def stress_session(url=STRESS_URL):
    async with streamable_http_client(url) as (reader, writer, _), ClientSession(reader, writer) as session:
        await session.initialize()
        yield session


async def main(args):
    async with stress_session(args.url) as session:
        if args.tool == "tools":
            listing = await session.list_tools()
            result = [tool.model_dump(include={"name", "description", "inputSchema"}) for tool in listing.tools]
        elif args.tool == "read":
            result = await memory_call(session, "read_memory", {"memory_id": args.id})
        else:
            result = await memory_call(session, "recall", {
                "query": args.query, "limit": args.limit, "facets": args.facet, "strategy": args.strategy,
                "adaptive": args.adaptive, "search_backend": args.backend, "candidate_limit": args.candidates,
            })
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=STRESS_URL)
    commands = parser.add_subparsers(dest="tool", required=True)
    commands.add_parser("tools")
    read = commands.add_parser("read")
    read.add_argument("id", type=int)
    recall = commands.add_parser("recall")
    recall.add_argument("query")
    recall.add_argument("--limit", default=5, type=int)
    recall.add_argument("--facet", action="append")
    recall.add_argument("--strategy", default="best", choices=["best", "overall", "combined", "fusion", "shortlist"])
    recall.add_argument("--adaptive", action="store_true")
    recall.add_argument("--backend", default="exact", choices=["exact", "hnsw", "lsh"])
    recall.add_argument("--candidates", default=64, type=int)
    asyncio.run(main(parser.parse_args()))

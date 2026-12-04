import asyncio

from mcp.server.mcpserver import MCPServer

from aiida_qe_mcp import mcp as qe_mcp


def test_is_available():
    assert qe_mcp.is_available()


def test_register_adds_tools():
    server = MCPServer("test")
    qe_mcp.register(server)
    names = {tool.name for tool in asyncio.run(server.list_tools())}
    assert {"describe_pw_calcjob", "get_pw_results"} <= names

"""Quantum ESPRESSO tools for aiida-mcp, registered via the aiida_mcp.plugins entry point."""

from typing import Any

from aiida import orm
from aiida.common.exceptions import NotExistent
from aiida_mcp import connection
from aiida_mcp.plugins.calcjob import calcjob_available, describe_calcjob
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

PW_ENTRY_POINT = "quantumespresso.pw"
PW_PROCESS_TYPE = f"aiida.calculations:{PW_ENTRY_POINT}"

# Keys of the PwCalculation ``output_parameters`` returned by `get_pw_results`
PW_SUMMARY_KEYS = (
    "energy",
    "energy_units",
    "fermi_energy",
    "fermi_energy_units",
    "total_magnetization",
    "number_of_atoms",
    "number_of_species",
    "number_of_k_points",
    "number_of_electrons",
    "wall_time_seconds",
    "convergence_info",
)


def is_available() -> bool:
    """Return whether the Quantum ESPRESSO pw.x calcjob plugin is installed.

    Returns
    -------
    bool
        True if the ``quantumespresso.pw`` entry point is installed.
    """
    return calcjob_available(PW_ENTRY_POINT)


def get_pw_results(pk: int) -> dict[str, Any]:
    """Summarise the parsed outputs of a PwCalculation.

    Parameters
    ----------
    pk : int
        PK of a ``quantumespresso.pw`` calculation node.

    Returns
    -------
    dict[str, Any]
        Process state, exit status and message, the selected ``output_parameters``
        values, and the names of all output links.

    Raises
    ------
    ToolError
        If no node has this PK or the node is not a PwCalculation.
    """
    connection.ensure_profile()
    try:
        node = orm.load_node(pk)
    except NotExistent as exc:
        raise ToolError(f"No node with PK {pk}") from exc
    if node.process_type != PW_PROCESS_TYPE:
        raise ToolError(f"Node {pk} is not a PwCalculation (process_type: {node.process_type})")

    outputs = list(node.outputs)
    parameters = node.outputs.output_parameters.get_dict() if "output_parameters" in outputs else {}
    return {
        "pk": node.pk,
        "label": node.label,
        "process_state": node.process_state.value if node.process_state else None,
        "exit_status": node.exit_status,
        "exit_message": node.exit_message,
        "results": {key: parameters[key] for key in PW_SUMMARY_KEYS if key in parameters},
        "outputs": sorted(outputs),
    }


def register(mcp: MCPServer) -> None:
    """Register the Quantum ESPRESSO tools on the given MCP server.

    Parameters
    ----------
    mcp : MCPServer
        The server to register the tools on.
    """

    @mcp.tool()
    def describe_pw_calcjob() -> dict[str, Any]:
        """Describe the pw.x calcjob: inputs, outputs, exit codes and defaults.

        Returns
        -------
        dict[str, Any]
            The calcjob inputs, outputs, exit codes and changed metadata option defaults.
        """
        return describe_calcjob(PW_ENTRY_POINT)

    mcp.tool(name="get_pw_results")(get_pw_results)

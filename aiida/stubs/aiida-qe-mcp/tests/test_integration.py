import shutil
import time

import pytest
from aiida import orm
from aiida.common.exceptions import NotExistent
from aiida.engine.daemon.client import get_daemon_client
from aiida.manage.configuration import get_profile
from aiida_mcp import connection
from aiida_pseudo.groups.family import PseudoPotentialFamily
from ase.build import bulk

from aiida_qe_mcp import workflows as qe_workflows


def _wait_for_finish(pk: int, timeout: float = 120.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        res = qe_workflows.get_qe_workflow_results(pk)
        if res["process_state"] in ("finished", "excepted", "killed"):
            return res
        time.sleep(1.0)
    raise TimeoutError(f"Workflow {pk} did not finish within {timeout}s")


@pytest.mark.integration
def test_integration_silicon_singlepoint_and_bands():
    if shutil.which("pw.x") is None:
        pytest.skip("pw.x executable not on PATH")

    try:
        connection.ensure_profile()
    except Exception as exc:
        pytest.skip(f"No default AiiDA profile configured: {exc}")

    profile = get_profile()
    if profile is None or profile.is_test_profile:
        pytest.skip("Integration test requires a non-test workbench profile")

    if not get_daemon_client(profile.name).is_daemon_running:
        pytest.skip("AiiDA daemon is not running")

    try:
        orm.load_code("pw@localhost")
    except NotExistent:
        pytest.skip("pw@localhost code is not registered")

    families = (
        orm.QueryBuilder()
        .append(PseudoPotentialFamily, filters={"label": "SSSP/1.3/PBEsol/efficiency"})
        .all(flat=True)
    )
    if not families:
        pytest.skip("SSSP/1.3/PBEsol/efficiency pseudopotential family is not installed")

    atoms = bulk("Si", "diamond", a=5.43)
    inline = {
        "cell": atoms.cell.tolist(),
        "symbols": atoms.get_chemical_symbols(),
        "positions": atoms.get_positions().tolist(),
        "pbc": [True, True, True],
    }

    sp = qe_workflows.submit_pw_singlepoint(structure_inline=inline, protocol="fast")
    bands = qe_workflows.submit_pw_bands(structure_pk=sp["structure_pk"], protocol="fast")

    sp_res = _wait_for_finish(sp["pk"])
    assert sp_res["process_state"] == "finished"
    assert sp_res["exit_status"] == 0
    assert "energy" in sp_res["summary"]

    bands_res = _wait_for_finish(bands["pk"])
    assert bands_res["process_state"] == "finished"
    assert bands_res["exit_status"] == 0
    assert bands_res["summary"]["num_bands"] > 0
    assert bands_res["summary"]["num_kpoints"] > 0

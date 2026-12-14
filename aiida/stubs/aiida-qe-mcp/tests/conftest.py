"""Shared pytest configuration and offline QE fixtures for aiida-qe-mcp tests."""

import io
import sys

import pytest
from aiida import orm
from aiida_pseudo.data.pseudo import UpfData
from aiida_pseudo.groups.family import SsspFamily

if "integration" not in " ".join(sys.argv):
    pytest_plugins = ["aiida.tools.pytest_fixtures"]

SSSP_DEFAULT_LABEL = "SSSP/1.3/PBEsol/efficiency"


@pytest.fixture
def qe_profile(aiida_profile):
    """Return a temporary profile with a pw code and an offline SSSP pseudo family."""
    aiida_profile.reset_storage()

    computer = orm.Computer(
        label="localhost",
        hostname="localhost",
        transport_type="core.local",
        scheduler_type="core.direct",
    ).store()
    computer.configure()

    code = orm.InstalledCode(
        computer=computer,
        filepath_executable="/bin/true",
        default_calc_job_plugin="quantumespresso.pw",
    )
    code.label = "pw"
    code.store()

    pseudos = []
    for element, z_val in (("Si", "4.0"), ("Fe", "16.0")):
        upf_bytes = (
            f'<UPF version="2.0.1"><PP_HEADER element="{element}" z_valence="{z_val}" /></UPF>'
        ).encode()
        upf = UpfData(io.BytesIO(upf_bytes), filename=f"{element}.upf").store()
        pseudos.append(upf)

    family = SsspFamily(label=SSSP_DEFAULT_LABEL).store()
    family.add_nodes(pseudos)
    family.set_cutoffs(
        {
            "Si": {"cutoff_wfc": 30.0, "cutoff_rho": 240.0},
            "Fe": {"cutoff_wfc": 90.0, "cutoff_rho": 1080.0},
        },
        "normal",
        unit="Ry",
    )

    return {"profile": aiida_profile, "computer": computer, "code": code, "family": family}

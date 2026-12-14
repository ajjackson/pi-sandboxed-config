import asyncio
import io
from unittest import mock

import ase.io
import numpy as np
import pytest
from aiida import orm
from aiida.common.links import LinkType
from aiida.engine import ProcessState
from aiida_mcp.plugins import register_all
from aiida_quantumespresso.workflows.pw.base import PwBaseWorkChain
from ase.build import bulk
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from aiida_qe_mcp import workflows as qe_workflows


def _node_count() -> int:
    return orm.QueryBuilder().append(orm.Node).count()


def _fake_submit(builder):
    """Stub for aiida.engine.submit that stores a WorkChainNode without queueing."""
    process_cls = builder.process_class
    if process_cls is PwBaseWorkChain:
        node = orm.WorkChainNode(process_type=qe_workflows.PW_BASE_PROCESS_TYPE)
        struct = builder.pw.structure
    else:
        node = orm.WorkChainNode(process_type=qe_workflows.PW_BANDS_PROCESS_TYPE)
        struct = builder.structure
    if struct is not None and not struct.is_stored:
        struct.store()
    node.set_process_state(ProcessState.WAITING)
    node.store()
    return node


def test_workflows_is_available():
    assert qe_workflows.is_available() is True


def test_register_all_includes_workflow_tools():
    server = MCPServer("test")
    registered = register_all(server)
    assert "aiida_qe_mcp_workflows" in registered
    names = {tool.name for tool in asyncio.run(server.list_tools())}
    assert {
        "submit_pw_singlepoint",
        "submit_pw_bands",
        "describe_qe_workflows",
        "get_qe_workflow_results",
    } <= names


def test_offline_fixture_builds_fast_singlepoint_builder(qe_profile):
    structure = orm.StructureData(ase=bulk("Si", "diamond", a=5.43)).store()
    builder = PwBaseWorkChain.get_builder_from_protocol(
        code=qe_profile["code"],
        structure=structure,
        protocol="fast",
    )
    assert builder.pw.parameters.get_dict()["SYSTEM"]["ecutwfc"] == 30.0


# --- 2.1 Structure input ---


def test_structure_by_pk_creates_no_new_structure(qe_profile):
    structure = orm.StructureData(ase=bulk("Si", "diamond", a=5.43)).store()
    before_structures = orm.QueryBuilder().append(orm.StructureData).count()

    with mock.patch.object(qe_workflows, "submit", side_effect=_fake_submit):
        res = qe_workflows.submit_pw_singlepoint(structure_pk=structure.pk, protocol="fast")

    assert res["structure_pk"] == structure.pk
    assert orm.QueryBuilder().append(orm.StructureData).count() == before_structures


def test_structure_inline_diamond_silicon(qe_profile):
    atoms = bulk("Si", "diamond", a=5.43)
    inline = {
        "cell": atoms.cell.tolist(),
        "symbols": atoms.get_chemical_symbols(),
        "positions": atoms.get_positions().tolist(),
        "pbc": [True, True, True],
    }
    with mock.patch.object(qe_workflows, "submit", side_effect=_fake_submit):
        res = qe_workflows.submit_pw_singlepoint(structure_inline=inline, protocol="fast")

    stored = orm.load_node(res["structure_pk"])
    assert isinstance(stored, orm.StructureData)
    assert stored.get_formula() == "Si2"


@pytest.mark.parametrize("fmt", ["cif", "xyz", "extxyz", "vasp"])
def test_structure_text_formats(qe_profile, fmt):
    atoms = bulk("Si", "diamond", a=5.43)
    if fmt == "cif":
        buf = io.BytesIO()
        ase.io.write(buf, atoms, format=fmt)
        text = buf.getvalue().decode()
    else:
        buf = io.StringIO()
        ase.io.write(buf, atoms, format=fmt)
        text = buf.getvalue()

    with mock.patch.object(qe_workflows, "submit", side_effect=_fake_submit):
        res = qe_workflows.submit_pw_singlepoint(
            structure_text=text, structure_format=fmt, protocol="fast"
        )
    stored = orm.load_node(res["structure_pk"])
    assert isinstance(stored, orm.StructureData)


def test_structure_several_or_none_rejected(qe_profile):
    structure = orm.StructureData(ase=bulk("Si", "diamond", a=5.43)).store()
    before = _node_count()

    with pytest.raises(ToolError) as exc1:
        qe_workflows.submit_pw_singlepoint(
            structure_pk=structure.pk,
            structure_inline={
                "cell": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                "symbols": ["Si"],
                "positions": [[0, 0, 0]],
            },
        )
    assert "exactly one" in str(exc1.value)

    with pytest.raises(ToolError) as exc2:
        qe_workflows.submit_pw_singlepoint()
    assert "exactly one" in str(exc2.value)
    assert _node_count() == before


def test_structure_wrong_node_type_rejected(qe_profile):
    non_struct = orm.Dict(dict={"a": 1}).store()
    with pytest.raises(ToolError) as exc_info:
        qe_workflows.submit_pw_singlepoint(structure_pk=non_struct.pk)
    assert "Dict" in str(exc_info.value)


# --- 2.2 Code selection & resources ---


def test_code_single_multiple_and_none(qe_profile):
    structure = orm.StructureData(ase=bulk("Si", "diamond", a=5.43)).store()

    # Single code works automatically
    with mock.patch.object(qe_workflows, "submit", side_effect=_fake_submit):
        res = qe_workflows.submit_pw_singlepoint(structure_pk=structure.pk, protocol="fast")
    assert res["code"] == "pw@localhost"

    # Two codes -> error listing both
    code2 = orm.InstalledCode(
        computer=qe_profile["computer"],
        filepath_executable="/bin/true",
        default_calc_job_plugin="quantumespresso.pw",
    )
    code2.label = "pw2"
    code2.store()

    with pytest.raises(ToolError) as exc_multi:
        qe_workflows.submit_pw_singlepoint(structure_pk=structure.pk, protocol="fast")
    assert "pw@localhost" in str(exc_multi.value)
    assert "pw2@localhost" in str(exc_multi.value)

    # Zero codes -> error
    orm.Node.collection.delete(qe_profile["code"].pk)
    orm.Node.collection.delete(code2.pk)
    with pytest.raises(ToolError) as exc_none:
        qe_workflows.submit_pw_singlepoint(structure_pk=structure.pk, protocol="fast")
    assert "quantumespresso.pw" in str(exc_none.value)


def test_resources_two_mpiprocs_and_invalid_rejected(qe_profile):
    structure = orm.StructureData(ase=bulk("Si", "diamond", a=5.43)).store()
    captured = {}

    def _capture_submit(builder):
        captured["options"] = builder.pw.metadata.options
        return _fake_submit(builder)

    with mock.patch.object(qe_workflows, "submit", side_effect=_capture_submit):
        res = qe_workflows.submit_pw_singlepoint(
            structure_pk=structure.pk,
            protocol="fast",
            num_mpiprocs_per_machine=2,
            max_wallclock_seconds=600,
        )
    assert res["resources"]["resources"]["num_mpiprocs_per_machine"] == 2
    assert captured["options"]["resources"]["num_mpiprocs_per_machine"] == 2
    assert captured["options"]["max_wallclock_seconds"] == 600

    before = _node_count()
    with pytest.raises(ToolError):
        qe_workflows.submit_pw_singlepoint(
            structure_pk=structure.pk, protocol="fast", num_mpiprocs_per_machine=0
        )
    assert _node_count() == before


# --- 3.1 Protocol selection ---


def test_protocol_default_and_unknown(qe_profile):
    structure = orm.StructureData(ase=bulk("Si", "diamond", a=5.43)).store()
    with mock.patch.object(qe_workflows, "submit", side_effect=_fake_submit):
        res = qe_workflows.submit_pw_singlepoint(structure_pk=structure.pk)
    assert res["protocol"] == "balanced"

    before = _node_count()
    with pytest.raises(ToolError) as exc_info:
        qe_workflows.submit_pw_singlepoint(structure_pk=structure.pk, protocol="quick")
    msg = str(exc_info.value)
    for proto in ("fast", "balanced", "stringent"):
        assert proto in msg
    assert _node_count() == before


# --- 3.2 Overrides ---


def test_override_cutoff_and_kpoints_singlepoint(qe_profile):
    structure = orm.StructureData(ase=bulk("Si", "diamond", a=5.43)).store()
    captured = {}

    def _capture(builder):
        captured["ecutwfc"] = builder.pw.parameters.get_dict()["SYSTEM"]["ecutwfc"]
        captured["kdist"] = builder.kpoints_distance.value
        return _fake_submit(builder)

    with mock.patch.object(qe_workflows, "submit", side_effect=_capture):
        res = qe_workflows.submit_pw_singlepoint(
            structure_pk=structure.pk,
            protocol="fast",
            overrides={"kpoints_distance": 0.5, "pw": {"parameters": {"SYSTEM": {"ecutwfc": 30}}}},
        )
    assert captured["ecutwfc"] == 30
    assert captured["kdist"] == 0.5
    assert res["effective_parameters"]["ecutwfc"] == 30
    assert res["effective_parameters"]["kpoints_distance"] == 0.5


def test_override_bands_substep(qe_profile):
    structure = orm.StructureData(ase=bulk("Si", "diamond", a=5.43)).store()
    captured = {}

    def _capture(builder):
        captured["scf_kdist"] = builder.scf.kpoints_distance.value
        captured["bands_kdist"] = builder.bands_kpoints_distance.value
        return _fake_submit(builder)

    with mock.patch.object(qe_workflows, "submit", side_effect=_capture):
        res = qe_workflows.submit_pw_bands(
            structure_pk=structure.pk,
            protocol="fast",
            overrides={"scf": {"kpoints_distance": 0.3}, "bands_kpoints_distance": 0.05},
        )
    assert captured["scf_kdist"] == 0.3
    assert captured["bands_kdist"] == 0.05
    assert res["effective_parameters"]["kpoints_distance"] == 0.3
    assert res["effective_parameters"]["bands_kpoints_distance"] == 0.05


def test_override_unrecognised_key_and_invalid_value_store_nothing(qe_profile):
    structure = orm.StructureData(ase=bulk("Si", "diamond", a=5.43)).store()
    before = _node_count()

    with pytest.raises(ToolError) as exc_key:
        qe_workflows.submit_pw_singlepoint(
            structure_pk=structure.pk,
            protocol="fast",
            overrides={"pw": {"nonsense": 1}},
        )
    assert "pw.nonsense" in str(exc_key.value)
    assert _node_count() == before

    with pytest.raises(ToolError) as exc_val:
        qe_workflows.submit_pw_singlepoint(
            structure_pk=structure.pk,
            protocol="fast",
            overrides={"kpoints_distance": "abc"},
        )
    assert "kpoints_distance" in str(exc_val.value)
    assert _node_count() == before


# --- 3.3 Electronic & spin settings ---


@pytest.mark.parametrize(
    "submit_fn", [qe_workflows.submit_pw_singlepoint, qe_workflows.submit_pw_bands]
)
def test_electronic_and_spin_settings(qe_profile, submit_fn):
    si = orm.StructureData(ase=bulk("Si", "diamond", a=5.43)).store()
    fe = orm.StructureData(ase=bulk("Fe", "bcc", a=2.87)).store()

    res_ins = submit_fn(
        structure_pk=si.pk, protocol="fast", electronic_type="insulator", dry_run=True
    )
    assert res_ins["effective_parameters"]["occupations"] == "fixed"

    res_spin = submit_fn(
        structure_pk=fe.pk,
        protocol="fast",
        spin_type="collinear",
        initial_magnetic_moments={"Fe": 3.0},
        dry_run=True,
    )
    assert res_spin["effective_parameters"]["nspin"] == 2

    with pytest.raises(ToolError) as exc_info:
        submit_fn(
            structure_pk=fe.pk,
            protocol="fast",
            spin_type="none",
            initial_magnetic_moments={"Fe": 3.0},
            dry_run=True,
        )
    assert "collinear" in str(exc_info.value)


# --- 3.4 Validation before storage ---


def test_missing_pseudo_family_and_inline_failure_store_nothing(qe_profile):
    structure = orm.StructureData(ase=bulk("Si", "diamond", a=5.43)).store()
    before = _node_count()

    with pytest.raises(ToolError) as exc_fam:
        qe_workflows.submit_pw_singlepoint(
            structure_pk=structure.pk,
            protocol="fast",
            overrides={"pseudo_family": "SSSP/missing/family"},
        )
    assert "SSSP/missing/family" in str(exc_fam.value)
    assert _node_count() == before

    with pytest.raises(ToolError):
        qe_workflows.submit_pw_singlepoint(
            structure_inline={
                "cell": [[5, 0, 0], [0, 5, 0], [0, 0, 5]],
                "symbols": ["Si"],
                "positions": [[0, 0, 0], [1, 1, 1]],
            },
            protocol="fast",
        )
    assert _node_count() == before


# --- 4.1 Submission & dry run ---


def test_submission_dry_run_and_stopped_daemon(qe_profile):
    structure = orm.StructureData(ase=bulk("Si", "diamond", a=5.43)).store()
    before = _node_count()

    dry = qe_workflows.submit_pw_singlepoint(
        structure_pk=structure.pk,
        protocol="fast",
        overrides={"pw": {"parameters": {"SYSTEM": {"ecutwfc": 30}}}},
        dry_run=True,
    )
    assert dry["dry_run"] is True
    assert dry["effective_parameters"]["ecutwfc"] == 30
    assert _node_count() == before

    with mock.patch.object(qe_workflows, "submit", side_effect=_fake_submit):
        res_sp = qe_workflows.submit_pw_singlepoint(structure_pk=structure.pk, protocol="fast")
        res_b = qe_workflows.submit_pw_bands(structure_pk=structure.pk, protocol="fast")

    assert res_sp["pk"] > 0
    assert res_sp["daemon_running"] is False
    assert "not running" in res_sp["daemon_note"]
    assert res_b["pk"] > 0


# --- 5.1 Discovery ---


def test_describe_qe_workflows_and_examples_validate(qe_profile):
    structure = orm.StructureData(ase=bulk("Si", "diamond", a=5.43)).store()
    info = qe_workflows.describe_qe_workflows()

    assert set(info["workflows"]) == {"singlepoint", "bands"}
    for wf_key, submit_fn in (
        ("singlepoint", qe_workflows.submit_pw_singlepoint),
        ("bands", qe_workflows.submit_pw_bands),
    ):
        wf = info["workflows"][wf_key]
        assert set(wf["protocols"]) == {"fast", "balanced", "stringent"}
        res = submit_fn(
            structure_pk=structure.pk,
            protocol="fast",
            overrides=wf["override_example"],
            dry_run=True,
        )
        assert res["dry_run"] is True

    assert any(c["label"] == "pw@localhost" for c in info["codes"])
    assert any(f["label"] == "SSSP/1.3/PBEsol/efficiency" for f in info["pseudo_families"])


# --- 6.1 Results ---


def test_get_qe_workflow_results_all_states(qe_profile):
    # Finished single point
    sp = orm.WorkChainNode(process_type=qe_workflows.PW_BASE_PROCESS_TYPE)
    sp.set_process_state(ProcessState.FINISHED)
    sp.set_exit_status(0)
    sp.store()
    out_params = orm.Dict(
        dict={
            "energy": -308.5,
            "energy_units": "eV",
            "fermi_energy": 6.2,
            "fermi_energy_units": "eV",
            "convergence_info": {"scf_converged": True},
        }
    ).store()
    out_params.base.links.add_incoming(
        sp, link_type=LinkType.RETURN, link_label="output_parameters"
    )

    sp_res = qe_workflows.get_qe_workflow_results(sp.pk)
    assert sp_res["process_state"] == "finished"
    assert sp_res["summary"]["energy"] == -308.5
    assert sp_res["summary"]["fermi_energy"] == 6.2
    assert sp_res["summary"]["convergence_info"]["scf_converged"] is True

    # Finished bands
    bands_wc = orm.WorkChainNode(process_type=qe_workflows.PW_BANDS_PROCESS_TYPE)
    bands_wc.set_process_state(ProcessState.FINISHED)
    bands_wc.set_exit_status(0)
    bands_wc.store()

    scf_params = orm.Dict(
        dict={"energy": -308.5, "energy_units": "eV", "fermi_energy": 6.2}
    ).store()
    scf_params.base.links.add_incoming(
        bands_wc, link_type=LinkType.RETURN, link_label="scf_parameters"
    )

    prim = orm.StructureData(ase=bulk("Si", "diamond", a=5.43)).store()
    prim.base.links.add_incoming(
        bands_wc, link_type=LinkType.RETURN, link_label="primitive_structure"
    )

    bands_data = orm.BandsData()
    bands_data.set_kpoints([[0.0, 0.0, 0.0], [0.5, 0.5, 0.5]])
    bands_data.set_bands(np.array([[-5.0, 2.0, 8.0], [-4.5, 2.5, 9.0]]))
    bands_data.labels = [(0, "G"), (1, "L")]
    bands_data.store()
    bands_data.base.links.add_incoming(
        bands_wc, link_type=LinkType.RETURN, link_label="band_structure"
    )

    b_res = qe_workflows.get_qe_workflow_results(bands_wc.pk)
    assert b_res["summary"]["num_kpoints"] == 2
    assert b_res["summary"]["num_bands"] == 3
    assert b_res["summary"]["energy_range"] == [-5.0, 9.0]
    assert b_res["summary"]["band_structure_pk"] == bands_data.pk
    assert b_res["summary"]["primitive_structure_pk"] == prim.pk

    # Running workflow
    running = orm.WorkChainNode(process_type=qe_workflows.PW_BASE_PROCESS_TYPE)
    running.set_process_state(ProcessState.RUNNING)
    running.store()
    r_res = qe_workflows.get_qe_workflow_results(running.pk)
    assert r_res["process_state"] == "running"
    assert "summary" not in r_res

    # Failed workflow
    failed = orm.WorkChainNode(process_type=qe_workflows.PW_BASE_PROCESS_TYPE)
    failed.set_process_state(ProcessState.FINISHED)
    failed.set_exit_status(400)
    failed.set_exit_message("SCF did not converge")
    failed.store()
    f_res = qe_workflows.get_qe_workflow_results(failed.pk)
    assert f_res["exit_status"] == 400
    assert "get_process_report" in f_res["hint"]

    # Wrong node type
    other = orm.Dict(dict={"x": 1}).store()
    with pytest.raises(ToolError) as exc_other:
        qe_workflows.get_qe_workflow_results(other.pk)
    assert str(other.pk) in str(exc_other.value)

"""Quantum ESPRESSO workflow submission, discovery and result tools for aiida-mcp."""

from __future__ import annotations

import io
import warnings
from typing import Any

import ase
import ase.io
from aiida import orm
from aiida.common.exceptions import MultipleObjectsError, NotExistent
from aiida.engine import ProcessState, submit
from aiida.engine.daemon.client import get_daemon_client
from aiida.manage.configuration import get_profile
from aiida.plugins import WorkflowFactory
from aiida_mcp import connection
from aiida_mcp.plugins.workflow import workflow_available
from aiida_pseudo.groups.family import PseudoPotentialFamily
from aiida_quantumespresso.common.types import ElectronicType, SpinType
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from aiida_qe_mcp._summary import summarise_pw_parameters

PW_ENTRY_POINT = "quantumespresso.pw"
PW_BASE_ENTRY_POINT = "quantumespresso.pw.base"
PW_BANDS_ENTRY_POINT = "quantumespresso.pw.bands"
PW_BASE_PROCESS_TYPE = f"aiida.workflows:{PW_BASE_ENTRY_POINT}"
PW_BANDS_PROCESS_TYPE = f"aiida.workflows:{PW_BANDS_ENTRY_POINT}"

DEFAULT_PROTOCOL = "balanced"
ALLOWED_STRUCTURE_FORMATS: frozenset[str] = frozenset({"cif", "xyz", "extxyz", "vasp"})
ALLOWED_ELECTRONIC_TYPES: frozenset[str] = frozenset({"metal", "insulator"})
ALLOWED_SPIN_TYPES: frozenset[str] = frozenset({"none", "collinear"})
UNRECOGNISED_OVERRIDE_PREFIX = "Found unrecognised key in overrides:"


def is_available() -> bool:
    """Return whether both PwBaseWorkChain and PwBandsWorkChain entry points are installed.

    Returns
    -------
    bool
        True when ``quantumespresso.pw.base`` and ``quantumespresso.pw.bands`` are available.
    """
    return workflow_available(PW_BASE_ENTRY_POINT) and workflow_available(PW_BANDS_ENTRY_POINT)


def _resolve_structure(
    structure_pk: int | None,
    structure_inline: dict[str, Any] | None,
    structure_text: str | None,
    structure_format: str | None,
) -> orm.StructureData:
    """Resolve a StructureData from exactly one of PK, inline dict, or formatted text."""
    forms_provided = sum(x is not None for x in (structure_pk, structure_inline, structure_text))
    if forms_provided != 1:
        raise ToolError(
            "Provide the structure in exactly one form: "
            "'structure_pk', 'structure_inline', or 'structure_text' (with 'structure_format')."
        )

    if structure_format is not None and structure_text is None:
        raise ToolError("'structure_format' requires 'structure_text'.")

    if structure_pk is not None:
        if isinstance(structure_pk, bool) or not isinstance(structure_pk, int):
            raise ToolError(f"'structure_pk' must be an integer PK, got {structure_pk!r}.")
        try:
            node = orm.load_node(structure_pk)
        except NotExistent as exc:
            raise ToolError(f"No node with PK {structure_pk}.") from exc
        if not isinstance(node, orm.StructureData):
            raise ToolError(
                f"Node {structure_pk} is not a StructureData "
                f"(found {type(node).__name__}, node_type {node.node_type!r})."
            )
        return node

    if structure_inline is not None:
        if not isinstance(structure_inline, dict):
            raise ToolError("'structure_inline' must be an object with cell, symbols, positions.")
        for required_key in ("cell", "symbols", "positions"):
            if required_key not in structure_inline:
                raise ToolError(f"'structure_inline' is missing required key {required_key!r}.")
        symbols = structure_inline["symbols"]
        positions = structure_inline["positions"]
        cell = structure_inline["cell"]
        pbc = structure_inline.get("pbc", [True, True, True])
        if not isinstance(symbols, (list, tuple)) or not symbols:
            raise ToolError("'structure_inline.symbols' must be a non-empty list of elements.")
        if not isinstance(positions, (list, tuple)) or len(positions) != len(symbols):
            raise ToolError("'structure_inline.positions' must have the same length as 'symbols'.")
        try:
            atoms = ase.Atoms(symbols=symbols, positions=positions, cell=cell, pbc=pbc)
            return orm.StructureData(ase=atoms)
        except Exception as exc:
            raise ToolError(f"Invalid inline structure: {exc}") from exc

    # structure_text is not None
    if not structure_format or not isinstance(structure_format, str):
        raise ToolError(
            "'structure_text' requires 'structure_format' "
            f"({', '.join(sorted(ALLOWED_STRUCTURE_FORMATS))})."
        )
    fmt = structure_format.lower()
    if fmt not in ALLOWED_STRUCTURE_FORMATS:
        raise ToolError(
            f"Unsupported structure format {structure_format!r}. "
            f"Supported formats: {', '.join(sorted(ALLOWED_STRUCTURE_FORMATS))}."
        )
    try:
        stream: io.BytesIO | io.StringIO = (
            io.BytesIO(structure_text.encode()) if fmt == "cif" else io.StringIO(structure_text)
        )
        atoms = ase.io.read(stream, format=fmt)
        if isinstance(atoms, list):
            if not atoms:
                raise ValueError("no structures found in text")
            atoms = atoms[0]
        return orm.StructureData(ase=atoms)
    except Exception as exc:
        raise ToolError(f"Failed to parse {fmt} structure text: {exc}") from exc


def _resolve_pw_code(code: str | int | None) -> orm.AbstractCode:
    """Resolve a pw.x code by label/PK, or select the unique pw code in the profile."""
    if code is not None:
        if isinstance(code, bool):
            raise ToolError(f"Invalid code {code!r}.")
        if isinstance(code, int):
            try:
                node = orm.load_node(code)
            except NotExistent as exc:
                raise ToolError(f"No code with PK {code}.") from exc
            if not isinstance(node, orm.AbstractCode):
                raise ToolError(f"Node {code} is not a Code (found {type(node).__name__}).")
            return node
        try:
            return orm.load_code(code)
        except (NotExistent, MultipleObjectsError) as exc:
            raise ToolError(f"Could not resolve code {code!r}: {exc}") from exc

    candidates = (
        orm.QueryBuilder()
        .append(orm.AbstractCode, filters={"attributes.input_plugin": PW_ENTRY_POINT})
        .all(flat=True)
    )
    if not candidates:
        raise ToolError(f"No code with default plugin {PW_ENTRY_POINT!r} found in the profile.")
    if len(candidates) > 1:
        labels = ", ".join(sorted(f"{c.full_label} (PK {c.pk})" for c in candidates))
        raise ToolError(f"Multiple pw codes found ({labels}); specify 'code' by label or PK.")
    return candidates[0]


def _build_options(
    num_machines: int,
    num_mpiprocs_per_machine: int,
    max_wallclock_seconds: int | None,
) -> dict[str, Any]:
    """Validate resource counts and return AiiDA metadata options."""
    if isinstance(num_machines, bool) or not isinstance(num_machines, int) or num_machines < 1:
        raise ToolError(f"'num_machines' must be at least 1, got {num_machines!r}.")
    if (
        isinstance(num_mpiprocs_per_machine, bool)
        or not isinstance(num_mpiprocs_per_machine, int)
        or num_mpiprocs_per_machine < 1
    ):
        raise ToolError(
            f"'num_mpiprocs_per_machine' must be at least 1, got {num_mpiprocs_per_machine!r}."
        )
    options: dict[str, Any] = {
        "resources": {
            "num_machines": num_machines,
            "num_mpiprocs_per_machine": num_mpiprocs_per_machine,
        }
    }
    if max_wallclock_seconds is not None:
        if (
            isinstance(max_wallclock_seconds, bool)
            or not isinstance(max_wallclock_seconds, int)
            or max_wallclock_seconds < 1
        ):
            raise ToolError(
                f"'max_wallclock_seconds' must be at least 1, got {max_wallclock_seconds!r}."
            )
        options["max_wallclock_seconds"] = max_wallclock_seconds
    return options


def _validate_electronic_and_spin(
    electronic_type: str,
    spin_type: str,
    initial_magnetic_moments: dict[str, float] | None,
) -> tuple[ElectronicType, SpinType]:
    """Validate electronic_type, spin_type, and initial_magnetic_moments."""
    if electronic_type not in ALLOWED_ELECTRONIC_TYPES:
        raise ToolError(
            f"Invalid electronic_type {electronic_type!r}. "
            f"Accepted values: {', '.join(sorted(ALLOWED_ELECTRONIC_TYPES))}."
        )
    if spin_type not in ALLOWED_SPIN_TYPES:
        raise ToolError(
            f"Invalid spin_type {spin_type!r}. "
            f"Accepted values: {', '.join(sorted(ALLOWED_SPIN_TYPES))}."
        )
    if initial_magnetic_moments is not None and spin_type != "collinear":
        raise ToolError("initial_magnetic_moments requires spin_type='collinear'.")
    return ElectronicType(electronic_type), SpinType(spin_type)


def _find_matching_override_paths(
    overrides: dict[str, Any] | None,
    error_message: str,
    prefix: str = "",
) -> list[str]:
    """Find override key paths whose leaf value appears in error_message."""
    if not isinstance(overrides, dict):
        return []
    matches: list[str] = []
    for key, val in overrides.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(val, dict):
            matches.extend(_find_matching_override_paths(val, error_message, path))
        elif repr(val) in error_message or str(val) in error_message:
            matches.append(path)
    return matches


def _translate_build_error(
    exc: Exception,
    default_family: str | None,
    overrides: dict[str, Any] | None = None,
) -> ToolError:
    """Turn plugin ValueError/TypeError into a short actionable ToolError."""
    message = str(exc)
    if "pseudopotential" in message.lower() or "family" in message.lower():
        hint = (
            " Install it with `aiida-pseudo install sssp` (or `pixi run setup`)."
            if default_family
            else ""
        )
        return ToolError(f"Missing pseudopotential family: {message}.{hint}")
    matching_keys = _find_matching_override_paths(overrides, message)
    if matching_keys:
        return ToolError(f"Invalid value for {', '.join(matching_keys)}: {message}")
    return ToolError(f"Invalid workflow inputs: {message}")


def _extract_effective_parameters(
    builder: Any,
    workflow_kind: str,
    pseudo_family: str,
) -> dict[str, Any]:
    """Read back the effective parameters resolved on the builder."""
    if workflow_kind == "singlepoint":
        scf_ns = builder
        system = builder.pw.parameters.get_dict().get("SYSTEM", {})
    else:
        scf_ns = builder.scf
        system = builder.scf.pw.parameters.get_dict().get("SYSTEM", {})

    effective: dict[str, Any] = {
        "pseudo_family": pseudo_family,
        "ecutwfc": system.get("ecutwfc"),
        "ecutrho": system.get("ecutrho"),
        "kpoints_distance": (
            float(scf_ns.kpoints_distance.value)
            if "kpoints_distance" in scf_ns and scf_ns.kpoints_distance is not None
            else None
        ),
        "occupations": system.get("occupations"),
        "smearing": system.get("smearing"),
        "degauss": system.get("degauss"),
        "nspin": system.get("nspin", 1),
    }
    if workflow_kind == "bands":
        effective["bands_kpoints_distance"] = (
            float(builder.bands_kpoints_distance.value)
            if "bands_kpoints_distance" in builder and builder.bands_kpoints_distance is not None
            else None
        )
        effective["nbands_factor"] = (
            float(builder.nbands_factor.value)
            if "nbands_factor" in builder and builder.nbands_factor is not None
            else None
        )
    return effective


def _build_and_validate_workflow(
    *,
    entry_point: str,
    workflow_kind: str,
    structure_pk: int | None,
    structure_inline: dict[str, Any] | None,
    structure_text: str | None,
    structure_format: str | None,
    code: str | int | None,
    protocol: str | None,
    overrides: dict[str, Any] | None,
    electronic_type: str,
    spin_type: str,
    initial_magnetic_moments: dict[str, float] | None,
    num_machines: int,
    num_mpiprocs_per_machine: int,
    max_wallclock_seconds: int | None,
    dry_run: bool,
) -> dict[str, Any]:
    """Validate inputs, build a protocol-based workflow, and optionally submit it."""
    connection.ensure_profile()
    if not workflow_available(entry_point):
        raise ToolError(f"Workflow entry point {entry_point!r} is not installed.")

    workflow_cls = WorkflowFactory(entry_point)
    available_protocols = workflow_cls.get_available_protocols()
    chosen_protocol = DEFAULT_PROTOCOL if protocol is None else protocol
    if chosen_protocol not in available_protocols:
        raise ToolError(
            f"Unknown protocol {chosen_protocol!r}. "
            f"Available protocols: {', '.join(available_protocols)}."
        )

    e_type, s_type = _validate_electronic_and_spin(
        electronic_type, spin_type, initial_magnetic_moments
    )
    options = _build_options(num_machines, num_mpiprocs_per_machine, max_wallclock_seconds)
    structure = _resolve_structure(structure_pk, structure_inline, structure_text, structure_format)
    pw_code = _resolve_pw_code(code)

    protocol_inputs = workflow_cls.get_protocol_inputs(chosen_protocol)
    default_family = protocol_inputs.get("pseudo_family") or (protocol_inputs.get("scf") or {}).get(
        "pseudo_family"
    )
    if default_family is None and workflow_kind == "bands":
        default_family = (
            WorkflowFactory(PW_BASE_ENTRY_POINT)
            .get_protocol_inputs(chosen_protocol)
            .get("pseudo_family")
        )
    resolved_family = (
        (overrides or {}).get("pseudo_family")
        or ((overrides or {}).get("scf") or {}).get("pseudo_family")
        or default_family
    )

    kwargs: dict[str, Any] = {
        "code": pw_code,
        "structure": structure,
        "protocol": chosen_protocol,
        "overrides": overrides,
        "options": options,
        "electronic_type": e_type,
        "spin_type": s_type,
    }
    if initial_magnetic_moments is not None:
        kwargs["initial_magnetic_moments"] = initial_magnetic_moments

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            builder = workflow_cls.get_builder_from_protocol(**kwargs)
        except (ValueError, TypeError) as exc:
            raise _translate_build_error(exc, default_family, overrides) from exc

    unrecognised = [
        str(item.message).removeprefix(UNRECOGNISED_OVERRIDE_PREFIX).strip()
        for item in caught
        if str(item.message).startswith(UNRECOGNISED_OVERRIDE_PREFIX)
    ]
    if unrecognised:
        raise ToolError(f"Unrecognised key(s) in overrides: {', '.join(unrecognised)}.")

    port_error = builder._process_spec.inputs.validate(builder._inputs(prune=True))
    if port_error is not None:
        raise ToolError(f"Workflow input validation failed: {port_error.message}")

    effective = _extract_effective_parameters(builder, workflow_kind, str(resolved_family))
    profile = get_profile()
    daemon_running = bool(profile is not None and get_daemon_client(profile.name).is_daemon_running)

    if dry_run:
        return {
            "dry_run": True,
            "workflow": workflow_kind,
            "entry_point": entry_point,
            "protocol": chosen_protocol,
            "code": pw_code.full_label,
            "structure_pk": structure.pk,
            "electronic_type": electronic_type,
            "spin_type": spin_type,
            "resources": options,
            "effective_parameters": effective,
            "daemon_running": daemon_running,
        }

    node = submit(builder)
    response: dict[str, Any] = {
        "dry_run": False,
        "pk": node.pk,
        "uuid": str(node.uuid),
        "workflow": workflow_kind,
        "entry_point": entry_point,
        "protocol": chosen_protocol,
        "code": pw_code.full_label,
        "structure_pk": structure.pk,
        "electronic_type": electronic_type,
        "spin_type": spin_type,
        "resources": options,
        "effective_parameters": effective,
        "daemon_running": daemon_running,
    }
    if not daemon_running:
        response["daemon_note"] = (
            "The AiiDA daemon is not running; the workflow is queued in a waiting state "
            "until the daemon starts."
        )
    return response


def submit_pw_singlepoint(
    structure_pk: int | None = None,
    structure_inline: dict[str, Any] | None = None,
    structure_text: str | None = None,
    structure_format: str | None = None,
    code: str | int | None = None,
    protocol: str | None = None,
    overrides: dict[str, Any] | None = None,
    electronic_type: str = "metal",
    spin_type: str = "none",
    initial_magnetic_moments: dict[str, float] | None = None,
    num_machines: int = 1,
    num_mpiprocs_per_machine: int = 1,
    max_wallclock_seconds: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Submit a self-consistent pw.x single-point workflow from a protocol."""
    return _build_and_validate_workflow(
        entry_point=PW_BASE_ENTRY_POINT,
        workflow_kind="singlepoint",
        structure_pk=structure_pk,
        structure_inline=structure_inline,
        structure_text=structure_text,
        structure_format=structure_format,
        code=code,
        protocol=protocol,
        overrides=overrides,
        electronic_type=electronic_type,
        spin_type=spin_type,
        initial_magnetic_moments=initial_magnetic_moments,
        num_machines=num_machines,
        num_mpiprocs_per_machine=num_mpiprocs_per_machine,
        max_wallclock_seconds=max_wallclock_seconds,
        dry_run=dry_run,
    )


def submit_pw_bands(
    structure_pk: int | None = None,
    structure_inline: dict[str, Any] | None = None,
    structure_text: str | None = None,
    structure_format: str | None = None,
    code: str | int | None = None,
    protocol: str | None = None,
    overrides: dict[str, Any] | None = None,
    electronic_type: str = "metal",
    spin_type: str = "none",
    initial_magnetic_moments: dict[str, float] | None = None,
    num_machines: int = 1,
    num_mpiprocs_per_machine: int = 1,
    max_wallclock_seconds: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Submit a pw.x band-structure workflow (SCF followed by bands) from a protocol."""
    return _build_and_validate_workflow(
        entry_point=PW_BANDS_ENTRY_POINT,
        workflow_kind="bands",
        structure_pk=structure_pk,
        structure_inline=structure_inline,
        structure_text=structure_text,
        structure_format=structure_format,
        code=code,
        protocol=protocol,
        overrides=overrides,
        electronic_type=electronic_type,
        spin_type=spin_type,
        initial_magnetic_moments=initial_magnetic_moments,
        num_machines=num_machines,
        num_mpiprocs_per_machine=num_mpiprocs_per_machine,
        max_wallclock_seconds=max_wallclock_seconds,
        dry_run=dry_run,
    )


def describe_qe_workflows() -> dict[str, Any]:
    """Describe available QE workflows, protocols, override structure, codes and pseudos."""
    connection.ensure_profile()
    base_cls = WorkflowFactory(PW_BASE_ENTRY_POINT)
    bands_cls = WorkflowFactory(PW_BANDS_ENTRY_POINT)

    codes = (
        orm.QueryBuilder()
        .append(orm.AbstractCode, filters={"attributes.input_plugin": PW_ENTRY_POINT})
        .all(flat=True)
    )
    families = orm.QueryBuilder().append(PseudoPotentialFamily).all(flat=True)

    return {
        "workflows": {
            "singlepoint": {
                "tool": "submit_pw_singlepoint",
                "entry_point": PW_BASE_ENTRY_POINT,
                "default_protocol": DEFAULT_PROTOCOL,
                "protocols": base_cls.get_available_protocols(),
                "override_example": {
                    "kpoints_distance": 0.5,
                    "pw": {"parameters": {"SYSTEM": {"ecutwfc": 30}}},
                },
            },
            "bands": {
                "tool": "submit_pw_bands",
                "entry_point": PW_BANDS_ENTRY_POINT,
                "default_protocol": DEFAULT_PROTOCOL,
                "protocols": bands_cls.get_available_protocols(),
                "override_example": {
                    "scf": {"kpoints_distance": 0.3},
                    "bands_kpoints_distance": 0.05,
                },
            },
        },
        "electronic_types": sorted(ALLOWED_ELECTRONIC_TYPES),
        "spin_types": sorted(ALLOWED_SPIN_TYPES),
        "structure_formats": sorted(ALLOWED_STRUCTURE_FORMATS),
        "codes": [{"pk": c.pk, "label": c.full_label} for c in codes],
        "pseudo_families": [
            {"pk": f.pk, "label": f.label, "type_string": f.type_string} for f in families
        ],
    }


def get_qe_workflow_results(pk: int) -> dict[str, Any]:
    """Summarise the state and results of a QE single-point or bands workflow."""
    connection.ensure_profile()
    try:
        node = orm.load_node(pk)
    except NotExistent as exc:
        raise ToolError(f"No node with PK {pk}.") from exc

    if node.process_type not in (PW_BASE_PROCESS_TYPE, PW_BANDS_PROCESS_TYPE):
        raise ToolError(
            f"Node {pk} is not a supported QE workflow (process_type: {node.process_type})."
        )

    result: dict[str, Any] = {
        "pk": node.pk,
        "uuid": str(node.uuid),
        "label": node.label,
        "process_type": node.process_type,
        "process_state": node.process_state.value if node.process_state else None,
        "exit_status": node.exit_status,
        "exit_message": node.exit_message,
    }

    if node.process_state != ProcessState.FINISHED:
        return result

    if node.exit_status != 0:
        result["hint"] = "Workflow failed; call get_process_report for details."
        return result

    outputs = set(node.outputs)
    if node.process_type == PW_BASE_PROCESS_TYPE:
        params = node.outputs.output_parameters.get_dict() if "output_parameters" in outputs else {}
        result["summary"] = summarise_pw_parameters(params)
        return result

    # PwBandsWorkChain
    scf_params = node.outputs.scf_parameters.get_dict() if "scf_parameters" in outputs else {}
    summary: dict[str, Any] = {
        "scf": {
            key: scf_params[key]
            for key in ("energy", "energy_units", "fermi_energy", "fermi_energy_units")
            if key in scf_params
        },
        "primitive_structure_pk": (
            node.outputs.primitive_structure.pk if "primitive_structure" in outputs else None
        ),
    }
    if "band_structure" in outputs:
        band_node = node.outputs.band_structure
        bands_array = band_node.get_bands()
        summary["band_structure_pk"] = band_node.pk
        summary["num_kpoints"] = int(bands_array.shape[-2])
        summary["num_bands"] = int(bands_array.shape[-1])
        summary["energy_range"] = [float(bands_array.min()), float(bands_array.max())]
        summary["band_labels"] = list(band_node.labels)
    result["summary"] = summary
    return result


def register(mcp: MCPServer) -> None:
    """Register the Quantum ESPRESSO workflow tools on the given MCP server.

    Parameters
    ----------
    mcp : MCPServer
        The server to register the tools on.
    """
    mcp.tool(name="submit_pw_singlepoint")(submit_pw_singlepoint)
    mcp.tool(name="submit_pw_bands")(submit_pw_bands)
    mcp.tool(name="describe_qe_workflows")(describe_qe_workflows)
    mcp.tool(name="get_qe_workflow_results")(get_qe_workflow_results)

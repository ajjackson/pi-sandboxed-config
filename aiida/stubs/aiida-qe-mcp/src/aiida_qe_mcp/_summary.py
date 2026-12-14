"""Shared internal helpers for summarising Quantum ESPRESSO pw.x outputs."""

from __future__ import annotations

from typing import Any

PW_SUMMARY_KEYS: tuple[str, ...] = (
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


def summarise_pw_parameters(parameters: dict[str, Any]) -> dict[str, Any]:
    """Select the summary keys present in a pw.x ``output_parameters`` dictionary.

    Parameters
    ----------
    parameters : dict[str, Any]
        Dictionary from a pw.x ``output_parameters`` ``Dict`` node.

    Returns
    -------
    dict[str, Any]
        Subset of ``PW_SUMMARY_KEYS`` present in ``parameters``.
    """
    return {key: parameters[key] for key in PW_SUMMARY_KEYS if key in parameters}

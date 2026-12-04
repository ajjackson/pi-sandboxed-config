"""Read-only, bounded QueryBuilder tools for aiida-mcp."""

from __future__ import annotations

import datetime
import json
import math
import re
import threading
import uuid
from typing import Any

from aiida.common.exceptions import DbContentError
from aiida.manage import get_manager
from aiida.orm import Node, QueryBuilder
from aiida_mcp import connection, limits
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

ALLOWED_KEYS: frozenset[str] = frozenset(
    {"path", "filters", "project", "order_by", "limit", "offset"}
)
ALLOWED_KEYS_TEXT = ", ".join(sorted(ALLOWED_KEYS))

MAX_PATH_STEPS = 6
DEFAULT_LIMIT = 20
MAX_LIMIT = 200
MAX_RESPONSE_BYTES = 1024 * 1024
QUERY_TIMEOUT_SECONDS = 30.0

STATIC_ENTITY_TYPES: frozenset[str] = frozenset({"computer", "group.core"})
NODE_TYPE_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*\.$")
RELATIVE_TIME_PATTERN = re.compile(r"^-(\d+(?:\.\d+)?)([smhdw])$")
RELATIVE_TIME_UNITS: dict[str, str] = {
    "s": "seconds",
    "m": "minutes",
    "h": "hours",
    "d": "days",
    "w": "weeks",
}
ACCEPTED_ENTITY_TYPES_TEXT = (
    "'computer', 'group.core', or an exact node type string ending in '.' "
    "(e.g. 'data.core.dict.Dict.')"
)


def is_available() -> bool:
    """Return whether the QueryBuilder tools are available.

    Returns
    -------
    bool
        Always True; depends only on aiida-core and aiida-mcp.
    """
    return True


def _validate_entity_type(entity_type: Any) -> None:
    """Validate a single entity type or sequence of entity types."""
    if isinstance(entity_type, (list, tuple)):
        if not entity_type:
            raise ToolError(
                f"Empty entity_type list. Accepted entity types: {ACCEPTED_ENTITY_TYPES_TEXT}."
            )
        for item in entity_type:
            _validate_entity_type(item)
        return

    if not isinstance(entity_type, str) or not entity_type:
        raise ToolError(
            f"Invalid entity_type {entity_type!r}. "
            f"Accepted entity types: {ACCEPTED_ENTITY_TYPES_TEXT}."
        )

    lowered = entity_type.lower()
    if lowered in STATIC_ENTITY_TYPES:
        return
    if lowered.startswith("group."):
        raise ToolError(
            f"Entity type {entity_type!r} is not accepted. "
            f"Accepted entity types: {ACCEPTED_ENTITY_TYPES_TEXT}."
        )
    if NODE_TYPE_PATTERN.match(entity_type):
        return

    raise ToolError(
        f"Entity type {entity_type!r} is not accepted. "
        f"Accepted entity types: {ACCEPTED_ENTITY_TYPES_TEXT}."
    )


def _check_projection_spec(projection: Any) -> None:
    """Reject whole-entity '*' projections."""
    if projection == "*":
        raise ToolError(
            "Whole-entity projection '*' is not allowed; "
            "specify named columns or attribute/extras paths."
        )
    if isinstance(projection, (list, tuple)):
        for item in projection:
            _check_projection_spec(item)
    elif isinstance(projection, dict):
        if "*" in projection:
            raise ToolError(
                "Whole-entity projection '*' is not allowed; "
                "specify named columns or attribute/extras paths."
            )


def _format_defined_tags(defined_tags: set[str]) -> str:
    """Format defined tags for error messages."""
    if not defined_tags:
        return "none (no explicit 'tag' was defined in 'path')"
    return ", ".join(sorted(defined_tags))


def _validate_tags(
    mapping: Any,
    defined_tags: set[str],
    section_name: str,
) -> None:
    """Verify every tag referenced in filters/project/order_by is defined in path."""
    if mapping is None:
        return
    if not isinstance(mapping, dict):
        raise ToolError(f"'{section_name}' must be a JSON object mapping tags to specs.")
    for tag in mapping:
        if tag not in defined_tags:
            raise ToolError(
                f"Unknown tag {tag!r} in '{section_name}'. "
                f"Defined tags: {_format_defined_tags(defined_tags)}."
            )


def _validate_path(path: Any) -> tuple[set[str], bool]:
    """Validate the query path and return (defined_tags, has_inline_projection)."""
    if not isinstance(path, (list, tuple)) or len(path) == 0:
        raise ToolError("'path' must be a non-empty list of path steps.")
    if len(path) > MAX_PATH_STEPS:
        raise ToolError(
            f"'path' has {len(path)} steps, exceeding the maximum of {MAX_PATH_STEPS} steps."
        )

    defined_tags: set[str] = set()
    has_inline_projection = False
    for index, step in enumerate(path):
        if isinstance(step, str):
            _validate_entity_type(step)
        elif isinstance(step, dict):
            if "cls" in step:
                raise ToolError(
                    f"Path step {index} uses 'cls', which is not allowed; use 'entity_type'."
                )
            if "entity_type" not in step:
                raise ToolError(
                    f"Path step {index} is missing 'entity_type'. "
                    f"Accepted entity types: {ACCEPTED_ENTITY_TYPES_TEXT}."
                )
            _validate_entity_type(step["entity_type"])

            tag = step.get("tag")
            if tag is not None:
                if not isinstance(tag, str) or not tag:
                    raise ToolError(f"Path step {index} 'tag' must be a non-empty string.")
                defined_tags.add(tag)

            edge_tag = step.get("edge_tag")
            if edge_tag is not None:
                if not isinstance(edge_tag, str) or not edge_tag:
                    raise ToolError(f"Path step {index} 'edge_tag' must be a non-empty string.")
                defined_tags.add(edge_tag)

            if "project" in step and step["project"] is not None:
                _check_projection_spec(step["project"])
                has_inline_projection = True
            if "edge_project" in step and step["edge_project"] is not None:
                _check_projection_spec(step["edge_project"])
                has_inline_projection = True
        else:
            raise ToolError(f"Path step {index} must be an entity type string or a step object.")

    return defined_tags, has_inline_projection


def _validate_query(query: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Validate a QueryBuilder dictionary and return (sanitised_dict, effective_limit)."""
    if not isinstance(query, dict):
        raise ToolError("query must be a JSON object.")

    unknown_keys = sorted(set(query) - ALLOWED_KEYS)
    if unknown_keys:
        unknown_text = ", ".join(unknown_keys)
        raise ToolError(
            f"Unknown query key(s): {unknown_text}. Accepted keys are: {ALLOWED_KEYS_TEXT}."
        )

    if "path" not in query:
        raise ToolError("'path' is required.")

    defined_tags, has_inline_projection = _validate_path(query["path"])

    has_top_projection = False
    if "project" in query and query["project"] is not None:
        _validate_tags(query["project"], defined_tags, "project")
        for projection in query["project"].values():
            _check_projection_spec(projection)
            if projection:
                has_top_projection = True

    if "filters" in query and query["filters"] is not None:
        _validate_tags(query["filters"], defined_tags, "filters")

    if "order_by" in query and query["order_by"] is not None:
        order_by = query["order_by"]
        if isinstance(order_by, dict):
            _validate_tags(order_by, defined_tags, "order_by")
        elif isinstance(order_by, (list, tuple)):
            for item in order_by:
                _validate_tags(item, defined_tags, "order_by")
        else:
            raise ToolError("'order_by' must be a dict or a list of dicts.")

    if not has_top_projection and not has_inline_projection:
        raise ToolError(
            "At least one projection is required; specify named columns or attribute/extras paths."
        )

    raw_limit = query.get("limit")
    if isinstance(raw_limit, bool) or (raw_limit is not None and not isinstance(raw_limit, int)):
        raise ToolError(f"limit must be an integer, got {raw_limit!r}.")
    effective_limit = limits.clamp_limit(raw_limit, DEFAULT_LIMIT, MAX_LIMIT)

    raw_offset = query.get("offset")
    if raw_offset is not None:
        if isinstance(raw_offset, bool) or not isinstance(raw_offset, int) or raw_offset < 0:
            raise ToolError(f"offset must be a non-negative integer, got {raw_offset!r}.")

    validated: dict[str, Any] = {"path": query["path"]}
    for key in ("filters", "project", "order_by", "offset"):
        if key in query and query[key] is not None:
            validated[key] = query[key]
    return validated, effective_limit


def _to_json_value(value: Any) -> Any:
    """Convert AiiDA query values into JSON-serialisable primitives."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _to_json_value(val) for key, val in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_json_value(item) for item in value]
    return str(value)


def _apply_size_cap(
    rows: list[list[Any]],
    truncated: bool,
    max_bytes: int = MAX_RESPONSE_BYTES,
) -> dict[str, Any]:
    """Build the response dict, dropping trailing rows if serialised JSON exceeds max_bytes."""
    response: dict[str, Any] = {
        "rows": rows,
        "returned": len(rows),
        "truncated": truncated,
    }
    encoded_len = len(json.dumps(response, allow_nan=False).encode("utf-8"))
    if encoded_len <= max_bytes:
        return response

    trimmed_rows = list(rows)
    response = {
        "rows": trimmed_rows,
        "returned": len(trimmed_rows),
        "truncated": True,
        "truncation_reason": "Response exceeded 1 MB limit; trailing rows were dropped.",
    }
    while trimmed_rows:
        encoded_len = len(json.dumps(response, allow_nan=False).encode("utf-8"))
        if encoded_len <= max_bytes:
            break
        trimmed_rows.pop()
        response["returned"] = len(trimmed_rows)

    return response


def _cancel_db_connection(raw_conn: Any) -> None:
    """Attempt best-effort cancellation of a running DBAPI connection."""
    if raw_conn is None:
        return
    try:
        if hasattr(raw_conn, "interrupt"):
            raw_conn.interrupt()
        elif hasattr(raw_conn, "cancel"):
            raw_conn.cancel()
    except Exception:
        pass


def _run_query_with_timeout(
    query_dict: dict[str, Any],
    timeout_seconds: float,
) -> list[list[Any]]:
    """Execute QueryBuilder.from_dict in a worker thread with a deadline."""
    result_holder: dict[str, Any] = {}
    conn_holder: dict[str, Any] = {}
    done = threading.Event()

    def _worker() -> None:
        session = None
        try:
            backend = get_manager().get_profile_storage()
            if hasattr(backend, "get_session"):
                session = backend.get_session()
                try:
                    conn_holder["raw_conn"] = session.connection().connection.dbapi_connection
                except Exception:
                    pass
                try:
                    dialect = session.bind.dialect.name if session.bind is not None else ""
                    if dialect == "postgresql":
                        from sqlalchemy import text

                        timeout_ms = max(1, int(timeout_seconds * 1000))
                        session.execute(text(f"SET LOCAL statement_timeout = {timeout_ms}"))
                except Exception:
                    pass

            qb = QueryBuilder.from_dict(query_dict)
            result_holder["rows"] = qb.all()
        except Exception as exc:
            result_holder["error"] = exc
        finally:
            if session is not None:
                try:
                    session.close()
                except Exception:
                    pass
            done.set()

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()

    if not done.wait(timeout=timeout_seconds):
        _cancel_db_connection(conn_holder.get("raw_conn"))
        thread.join(timeout=1.0)
        raise ToolError(f"Query timed out after {timeout_seconds:g} seconds.")

    if "error" in result_holder:
        raise result_holder["error"]

    return result_holder["rows"]


def _coerce_datetime_value(value: Any, field_name: str) -> Any:
    """Convert ISO 8601 strings or relative offsets ('-1h', 'now') to datetimes."""
    if isinstance(value, datetime.datetime):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.lower() == "now":
            return datetime.datetime.now(datetime.UTC)
        match = RELATIVE_TIME_PATTERN.match(stripped)
        if match:
            amount = float(match.group(1))
            unit_key = RELATIVE_TIME_UNITS[match.group(2)]
            return datetime.datetime.now(datetime.UTC) - datetime.timedelta(**{unit_key: amount})
        try:
            parsed = datetime.datetime.fromisoformat(stripped)
        except ValueError as exc:
            raise ToolError(
                f"Invalid timestamp for '{field_name}': {value!r}. "
                "Use ISO 8601 or a relative offset such as '-1h', '-30m', '-7d', or 'now'."
            ) from exc
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=datetime.UTC)
        return parsed
    if isinstance(value, list):
        return [_coerce_datetime_value(item, field_name) for item in value]
    if isinstance(value, dict):
        return {op: _coerce_datetime_value(arg, field_name) for op, arg in value.items()}
    return value


def _coerce_filter_spec(spec: Any) -> Any:
    """Recursively convert ctime/mtime filter values from ISO strings to datetimes."""
    if not isinstance(spec, dict):
        return spec
    coerced: dict[str, Any] = {}
    for key, value in spec.items():
        if key in ("ctime", "mtime"):
            coerced[key] = _coerce_datetime_value(value, key)
        elif key in ("and", "or") and isinstance(value, list):
            coerced[key] = [_coerce_filter_spec(item) for item in value]
        else:
            coerced[key] = value
    return coerced


def _coerce_all_filters(validated: dict[str, Any]) -> dict[str, Any]:
    """Coerce datetime filter strings in top-level and path-step filters."""
    result = dict(validated)
    if "filters" in result:
        result["filters"] = {
            tag: _coerce_filter_spec(spec) for tag, spec in result["filters"].items()
        }
    coerced_path = []
    for step in result["path"]:
        if isinstance(step, dict) and "filters" in step and isinstance(step["filters"], dict):
            new_step = dict(step)
            new_step["filters"] = _coerce_filter_spec(step["filters"])
            coerced_path.append(new_step)
        else:
            coerced_path.append(step)
    result["path"] = coerced_path
    return result


def _execute_query(validated: dict[str, Any], effective_limit: int) -> dict[str, Any]:
    """Run QueryBuilder.from_dict and format the bounded response."""
    query_dict = _coerce_all_filters(validated)
    query_dict["limit"] = effective_limit + 1
    try:
        raw_rows = _run_query_with_timeout(query_dict, QUERY_TIMEOUT_SECONDS)
    except DbContentError as exc:
        if "type string" in str(exc):
            raise ToolError(
                f"Invalid node type string: {exc}. "
                "A node type string must match a node class exactly; "
                "call describe_query_builder to list available node type strings."
            ) from exc
        raise ToolError(f"Query failed: {exc}") from exc
    except ToolError:
        raise
    except Exception as exc:
        raise ToolError(f"Query failed ({type(exc).__name__}): {exc}") from exc

    truncated = len(raw_rows) > effective_limit
    kept_rows = raw_rows[:effective_limit]
    json_rows = [[_to_json_value(cell) for cell in row] for row in kept_rows]
    return _apply_size_cap(json_rows, truncated)


def query_builder(query: dict[str, Any]) -> dict[str, Any]:
    """Run a read-only, bounded QueryBuilder query against the loaded AiiDA profile.

    Parameters
    ----------
    query : dict[str, Any]
        QueryBuilder dictionary with allowlisted keys.

    Returns
    -------
    dict[str, Any]
        Query rows, count and truncation status.
    """
    validated, effective_limit = _validate_query(query)
    connection.ensure_profile()
    return _execute_query(validated, effective_limit)


def describe_query_builder() -> dict[str, Any]:
    """Describe the accepted keys, entity types, operators, limits and examples.

    Returns
    -------
    dict[str, Any]
        Discovery metadata and worked example queries.
    """
    connection.ensure_profile()
    qb = QueryBuilder(distinct=True).append(Node, project=["node_type"])
    node_types_in_profile = sorted({row[0] for row in qb.all() if row and row[0]})

    examples = [
        {
            "description": "Recent CalcJobNode processes from the last hour",
            "query": {
                "path": [
                    {
                        "entity_type": "process.calculation.calcjob.CalcJobNode.",
                        "tag": "calc",
                    }
                ],
                "filters": {
                    "calc": {
                        "ctime": {">=": "-1h"},
                        "process_type": "aiida.calculations:quantumespresso.pw",
                    }
                },
                "project": {
                    "calc": [
                        "id",
                        "label",
                        "ctime",
                        "attributes.process_state",
                        "attributes.exit_status",
                    ]
                },
                "order_by": [{"calc": {"ctime": "desc"}}],
                "limit": 20,
            },
        },
        {
            "description": "PwCalculation nodes joined to their output_parameters energy",
            "query": {
                "path": [
                    {
                        "entity_type": "process.calculation.calcjob.CalcJobNode.",
                        "tag": "calc",
                    },
                    {
                        "entity_type": "data.core.dict.Dict.",
                        "tag": "out",
                        "with_incoming": "calc",
                        "edge_filters": {"label": "output_parameters"},
                    },
                ],
                "filters": {
                    "calc": {
                        "process_type": "aiida.calculations:quantumespresso.pw",
                    }
                },
                "project": {
                    "calc": ["id", "label", "ctime"],
                    "out": ["attributes.energy", "attributes.energy_units"],
                },
                "order_by": [{"calc": {"ctime": "desc"}}],
                "limit": 20,
            },
        },
        {
            "description": "Dict nodes filtered by attribute value",
            "query": {
                "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
                "filters": {"d": {"attributes.a": {">=": 1}}},
                "project": {"d": ["id", "label", "attributes.a"]},
                "limit": 20,
            },
        },
        {
            "description": "Configured computers",
            "query": {
                "path": [{"entity_type": "computer", "tag": "c"}],
                "project": {"c": ["id", "label", "hostname", "scheduler_type"]},
                "limit": 20,
            },
        },
    ]

    return {
        "accepted_keys": sorted(ALLOWED_KEYS),
        "entity_types": {
            "static": sorted(STATIC_ENTITY_TYPES),
            "node_type_pattern": (
                "Exact AiiDA node_type string ending in '.' (e.g. 'data.core.dict.Dict.')"
            ),
            "rejected": ["user", "link"],
            "node_types_in_profile": node_types_in_profile,
        },
        "operators": {
            "comparison": ["==", "!==", "<", "<=", ">", ">="],
            "string": ["like", "ilike", "=~"],
            "membership": ["in"],
            "json_attributes": ["has_key", "contains"],
            "logical": ["and", "or"],
        },
        "limits": {
            "default_limit": DEFAULT_LIMIT,
            "max_limit": MAX_LIMIT,
            "max_path_steps": MAX_PATH_STEPS,
            "timeout_seconds": QUERY_TIMEOUT_SECONDS,
            "max_response_bytes": MAX_RESPONSE_BYTES,
        },
        "examples": examples,
    }


def register(mcp: MCPServer) -> None:
    """Register the QueryBuilder tools on the given MCP server.

    Parameters
    ----------
    mcp : MCPServer
        The server to register the tools on.
    """
    mcp.tool(name="query_builder")(query_builder)
    mcp.tool(name="describe_query_builder")(describe_query_builder)

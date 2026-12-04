import asyncio
import datetime
import json
import math
import time
from unittest import mock

import pytest
from aiida import orm
from aiida.common.links import LinkType
from aiida.manage import get_manager
from aiida_mcp.plugins import register_all
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy import text

from aiida_qe_mcp import query as qe_query


def test_query_is_available():
    assert qe_query.is_available() is True


def test_register_all_includes_query_tools_without_pw_entry_point():
    server = MCPServer("test")
    with mock.patch("aiida_qe_mcp.mcp.calcjob_available", return_value=False):
        registered = register_all(server)
    assert "aiida_qe_mcp_query" in registered
    assert "quantumespresso" not in registered
    names = {tool.name for tool in asyncio.run(server.list_tools())}
    assert {"query_builder", "describe_query_builder"} <= names


@pytest.mark.parametrize("bad_key", ["backend", "debug", "distinct"])
def test_reject_unknown_key_runs_no_query(bad_key):
    query = {
        "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
        "project": {"d": ["id"]},
        bad_key: True,
    }
    with mock.patch("aiida.orm.QueryBuilder.from_dict") as from_dict:
        with pytest.raises(ToolError) as exc_info:
            qe_query.query_builder(query)
        from_dict.assert_not_called()
    message = str(exc_info.value)
    assert bad_key in message
    for accepted in ("path", "filters", "project", "order_by", "limit", "offset"):
        assert accepted in message


def test_reject_missing_path_runs_no_query():
    with mock.patch("aiida.orm.QueryBuilder.from_dict") as from_dict:
        with pytest.raises(ToolError) as exc_info:
            qe_query.query_builder({"limit": 10})
        from_dict.assert_not_called()
    assert "path" in str(exc_info.value)
    assert "required" in str(exc_info.value)


def test_reject_path_over_6_steps_runs_no_query():
    query = {
        "path": [{"entity_type": "data.core.dict.Dict.", "tag": f"n{i}"} for i in range(7)],
        "project": {"n0": ["id"]},
    }
    with mock.patch("aiida.orm.QueryBuilder.from_dict") as from_dict:
        with pytest.raises(ToolError) as exc_info:
            qe_query.query_builder(query)
        from_dict.assert_not_called()
    message = str(exc_info.value)
    assert "6" in message
    assert "7" in message


@pytest.mark.parametrize("bad_entity", ["user", "link", "group.other", "not_a_node"])
def test_reject_disallowed_entity_type_runs_no_query(bad_entity):
    query = {
        "path": [{"entity_type": bad_entity, "tag": "x"}],
        "project": {"x": ["id"]},
    }
    with mock.patch("aiida.orm.QueryBuilder.from_dict") as from_dict:
        with pytest.raises(ToolError) as exc_info:
            qe_query.query_builder(query)
        from_dict.assert_not_called()
    message = str(exc_info.value)
    assert bad_entity in message
    assert "computer" in message
    assert "group.core" in message


@pytest.mark.parametrize(
    "query",
    [
        {
            "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
            "project": {"d": "*"},
        },
        {
            "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
            "project": {"d": ["id", "*"]},
        },
        {
            "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d", "project": "*"}],
        },
    ],
)
def test_reject_star_projection_runs_no_query(query):
    with mock.patch("aiida.orm.QueryBuilder.from_dict") as from_dict:
        with pytest.raises(ToolError) as exc_info:
            qe_query.query_builder(query)
        from_dict.assert_not_called()
    message = str(exc_info.value)
    assert "*" in message
    assert "named" in message


@pytest.mark.parametrize("bad_limit", [0, -5])
def test_reject_limit_below_one_runs_no_query(bad_limit):
    query = {
        "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
        "project": {"d": ["id"]},
        "limit": bad_limit,
    }
    with mock.patch("aiida.orm.QueryBuilder.from_dict") as from_dict:
        with pytest.raises(ToolError) as exc_info:
            qe_query.query_builder(query)
        from_dict.assert_not_called()
    assert "at least 1" in str(exc_info.value)


@pytest.mark.parametrize("section", ["project", "filters"])
def test_reject_unknown_tag_runs_no_query(section):
    query = {
        "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
        section: {"missing": ["id"] if section == "project" else {"id": 1}},
    }
    with mock.patch("aiida.orm.QueryBuilder.from_dict") as from_dict:
        with pytest.raises(ToolError) as exc_info:
            qe_query.query_builder(query)
        from_dict.assert_not_called()
    message = str(exc_info.value)
    assert "missing" in message
    assert "d" in message


def test_filter_and_project_node_attributes(aiida_profile):
    node = orm.Dict(dict={"a": 1, "b": 2})
    node.label = "x"
    node.store()
    other = orm.Dict(dict={"a": 0})
    other.label = "y"
    other.store()

    result = qe_query.query_builder(
        {
            "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
            "filters": {"d": {"attributes.a": {">=": 1}}},
            "project": {"d": ["id", "label", "attributes.a"]},
        }
    )
    assert result["returned"] == 1
    assert result["truncated"] is False
    assert result["rows"] == [[node.pk, "x", 1]]


def test_provenance_join_calculation_to_output(aiida_profile):
    calc = orm.CalculationNode()
    calc.store()
    output = orm.Dict(dict={"energy": -42.5}).store()
    output.base.links.add_incoming(calc, link_type=LinkType.CREATE, link_label="output_parameters")
    calc.seal()

    result = qe_query.query_builder(
        {
            "path": [
                {"entity_type": "process.calculation.CalculationNode.", "tag": "calc"},
                {
                    "entity_type": "data.core.dict.Dict.",
                    "tag": "out",
                    "with_incoming": "calc",
                    "edge_filters": {"label": "output_parameters"},
                },
            ],
            "project": {"calc": ["id"], "out": ["attributes.energy"]},
        }
    )
    assert result["returned"] == 1
    assert result["truncated"] is False
    assert result["rows"] == [[calc.pk, -42.5]]


def test_datetime_uuid_and_nan_conversion(aiida_profile):
    node = orm.Dict(dict={"val": 1}).store()
    result = qe_query.query_builder(
        {
            "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
            "filters": {"d": {"id": node.pk}},
            "project": {"d": ["uuid", "ctime"]},
        }
    )
    assert result["returned"] == 1
    row_uuid, row_ctime = result["rows"][0]
    assert row_uuid == str(node.uuid)
    assert isinstance(row_ctime, str)
    # Valid ISO 8601 timestamp
    datetime.datetime.fromisoformat(row_ctime)

    assert qe_query._to_json_value(math.nan) is None
    assert qe_query._to_json_value(math.inf) is None


def test_missing_attribute_returns_null(aiida_profile):
    node = orm.Dict(dict={"present": 10}).store()
    result = qe_query.query_builder(
        {
            "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
            "filters": {"d": {"id": node.pk}},
            "project": {"d": ["id", "attributes.missing_key"]},
        }
    )
    assert result["rows"] == [[node.pk, None]]


def test_computer_entity_projection(aiida_profile):
    computer = orm.Computer(
        label="test-comp",
        hostname="localhost",
        transport_type="core.local",
        scheduler_type="core.direct",
    ).store()
    result = qe_query.query_builder(
        {
            "path": [{"entity_type": "computer", "tag": "c"}],
            "project": {"c": ["label"]},
        }
    )
    assert [computer.label] in result["rows"]


def test_limit_default_clamped_and_untruncated(aiida_profile):
    for i in range(205):
        orm.Dict(dict={"idx": i}).store()

    # All rows fit
    fit_res = qe_query.query_builder(
        {
            "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
            "filters": {"d": {"attributes.idx": {"<": 3}}},
            "project": {"d": ["id"]},
            "limit": 10,
        }
    )
    assert fit_res["returned"] == 3
    assert fit_res["truncated"] is False
    assert len(fit_res["rows"]) == 3

    # Default limit (20)
    default_res = qe_query.query_builder(
        {
            "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
            "project": {"d": ["id"]},
        }
    )
    assert default_res["returned"] == 20
    assert default_res["truncated"] is True
    assert len(default_res["rows"]) == 20

    # Limit above maximum (500 -> clamped to 200)
    max_res = qe_query.query_builder(
        {
            "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
            "project": {"d": ["id"]},
            "limit": 500,
        }
    )
    assert max_res["returned"] == 200
    assert max_res["truncated"] is True
    assert len(max_res["rows"]) == 200


def test_response_capped_at_one_megabyte(aiida_profile):
    large_text = "x" * (400 * 1024)
    for _ in range(4):
        orm.Dict(dict={"blob": large_text}).store()

    result = qe_query.query_builder(
        {
            "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
            "filters": {"d": {"attributes": {"has_key": "blob"}}},
            "project": {"d": ["id", "attributes.blob"]},
            "limit": 10,
        }
    )
    encoded = json.dumps(result).encode("utf-8")
    assert len(encoded) <= qe_query.MAX_RESPONSE_BYTES
    assert result["truncated"] is True
    assert result["returned"] == len(result["rows"])
    assert result["returned"] < 4


def test_invalid_node_type_string_error(aiida_profile):
    with pytest.raises(ToolError) as exc_info:
        qe_query.query_builder(
            {
                "path": [{"entity_type": "process.", "tag": "p"}],
                "project": {"p": ["id"]},
            }
        )
    message = str(exc_info.value)
    assert "node class" in message
    assert "describe_query_builder" in message
    assert "Traceback" not in message


def test_slow_query_times_out_and_subsequent_call_succeeds(aiida_profile, monkeypatch):
    node = orm.Dict(dict={"marker": "after_timeout"}).store()

    def slow_all(self):
        session = get_manager().get_profile_storage().get_session()
        return session.execute(
            text(
                "WITH RECURSIVE cnt(x) AS "
                "(SELECT 1 UNION ALL SELECT x + 1 FROM cnt WHERE x < 100000000) "
                "SELECT count(*) FROM cnt"
            )
        ).fetchall()

    monkeypatch.setattr(qe_query, "QUERY_TIMEOUT_SECONDS", 0.2)
    with mock.patch.object(orm.QueryBuilder, "all", slow_all):
        started = time.monotonic()
        with pytest.raises(ToolError) as exc_info:
            qe_query.query_builder(
                {
                    "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
                    "project": {"d": ["id"]},
                }
            )
        elapsed = time.monotonic() - started

    assert "timed out" in str(exc_info.value)
    assert elapsed < 2.0

    # Subsequent call succeeds
    result = qe_query.query_builder(
        {
            "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
            "filters": {"d": {"id": node.pk}},
            "project": {"d": ["id", "attributes.marker"]},
        }
    )
    assert result["rows"] == [[node.pk, "after_timeout"]]


def test_database_unchanged_after_valid_and_invalid_queries(aiida_profile):
    orm.Dict(dict={"k": "v"}).store()

    def counts():
        return (
            orm.QueryBuilder().append(orm.Node).count(),
            orm.QueryBuilder().append(orm.Group).count(),
            orm.QueryBuilder().append(orm.Computer).count(),
        )

    before = counts()

    # Valid query
    qe_query.query_builder(
        {
            "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
            "project": {"d": ["id"]},
        }
    )

    # Invalid queries (validation error and execution error)
    for bad_query in (
        {"path": [{"entity_type": "user", "tag": "u"}], "project": {"u": ["id"]}},
        {"path": [{"entity_type": "process.", "tag": "p"}], "project": {"p": ["id"]}},
    ):
        with pytest.raises(ToolError):
            qe_query.query_builder(bad_query)

    assert counts() == before


def test_describe_query_builder_lists_profile_node_types_and_limits(aiida_profile):
    orm.Dict(dict={"x": 1}).store()
    info = qe_query.describe_query_builder()

    assert set(info["accepted_keys"]) == {
        "path",
        "filters",
        "project",
        "order_by",
        "limit",
        "offset",
    }
    assert "data.core.dict.Dict." in info["entity_types"]["node_types_in_profile"]
    assert info["limits"] == {
        "default_limit": 20,
        "max_limit": 200,
        "max_path_steps": 6,
        "timeout_seconds": 30.0,
        "max_response_bytes": 1024 * 1024,
    }
    assert len(info["examples"]) >= 1


def test_describe_query_builder_examples_validate_and_run(aiida_profile):
    orm.Dict(dict={"a": 2}).store()
    info = qe_query.describe_query_builder()
    for example in info["examples"]:
        query = example["query"]
        qe_query._validate_query(query)
        result = qe_query.query_builder(query)
        assert "rows" in result
        assert "returned" in result
        assert "truncated" in result


def test_relative_time_filters(aiida_profile):
    node = orm.Dict(dict={"recent": True}).store()

    recent = qe_query.query_builder(
        {
            "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
            "filters": {"d": {"id": node.pk, "ctime": {">=": "-1h", "<=": "now"}}},
            "project": {"d": ["id"]},
        }
    )
    assert recent["rows"] == [[node.pk]]

    with pytest.raises(ToolError) as exc_info:
        qe_query.query_builder(
            {
                "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
                "filters": {"d": {"ctime": {">=": "last_tuesday"}}},
                "project": {"d": ["id"]},
            }
        )
    assert "ctime" in str(exc_info.value)

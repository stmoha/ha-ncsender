"""M and T words inside G-code comments are not commands."""
import json

import pytest

from custom_components.ncsender.client import NcSenderClient


def _client():
    return NcSenderClient(None, "127.0.0.1", 8090, 1000, telemetry_interval=0)


def _ack(client, command, display=None):
    client._handle_message(
        json.dumps(
            {
                "type": "cnc-command-result",
                "data": {
                    "command": command,
                    "displayCommand": display or command,
                    "status": "success",
                },
            }
        )
    )


@pytest.mark.parametrize(
    "line",
    [
        "(M6)",
        "N5 (NEXT: M6 T2 QUARTER INCH)",
        "; M6 T2",
        "G0 X1 ; M6 later",
        "G0 X1 (M6 T2",  # never closed
        "(; M6) G0 X1",
        "; (M6) T2",
    ],
)
async def test_commented_m6_is_not_a_tool_change(line):
    client = _client()
    _ack(client, line)
    assert client.last_tool_change is None


@pytest.mark.parametrize(
    ("line", "tool"),
    [
        ("T1 M6", 1),
        ("M06 T5", 5),
        ("M6", None),
        ("M6 T2 (T9 IS NEXT)", 2),
        ("(T9) T3 M6", 3),
        ("T4 (M8 NOTE) M6 ; T9", 4),
        ("M6 (T9)", None),
        ("N40 (SWAP) M6 T7", 7),
    ],
)
async def test_real_m6_still_counts(line, tool):
    client = _client()
    _ack(client, line)
    assert client.last_tool_change["requested_tool"] == tool
    assert client.last_tool_change["command"] == line


async def test_m60_is_not_m6():
    client = _client()
    _ack(client, "G1 X10 M60")
    assert client.last_tool_change is None


@pytest.mark.parametrize(
    "line",
    [
        "(TURN M8 ON BY HAND)",
        "N5 (M7 MIST)",
        "(TURN M9 OFF BY HAND)",
        "G0 X1 ; M9 later",
        "G0 X1 ; M8",
        "(END OF PROGRAM M30 / M2)",
    ],
)
async def test_commented_coolant_codes_change_nothing(line):
    client = _client()
    for state in (False, True):
        client.coolant = {"flood": state, "mist": state}
        _ack(client, line)
        assert client.coolant == {"flood": state, "mist": state}


@pytest.mark.parametrize(
    ("line", "flood", "mist"),
    [
        ("M8", True, False),
        ("M7", False, True),
        ("M8 (M9 AFTERWARDS)", True, False),
        ("M7 ; flood is M8", False, True),
        ("(A) M8 M7 (M9)", True, True),
    ],
)
async def test_real_coolant_codes_still_count(line, flood, mist):
    client = _client()
    client.coolant = {"flood": False, "mist": False}
    _ack(client, line)
    assert client.coolant == {"flood": flood, "mist": mist}


@pytest.mark.parametrize("line", ["M9", "M2", "M30", "M9 (KEEP M8 OFF)", "\x18"])
async def test_coolant_off(line):
    client = _client()
    client.coolant = {"flood": True, "mist": True}
    _ack(client, line)
    assert client.coolant == {"flood": False, "mist": False}


async def test_ha_comment_command_still_dispatched():
    client = _client()
    calls = []
    client.add_ha_command_listener(lambda *a: calls.append(a))
    _ack(client, "(HA SWITCH.SHOP_M8 ON)", "(HA switch.shop_m8 ON)")
    assert calls == [("switch.shop_m8", "turn_on")]
    assert client.coolant == {"flood": None, "mist": None}

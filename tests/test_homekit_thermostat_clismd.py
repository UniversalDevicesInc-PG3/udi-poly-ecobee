"""HomeKit thermostat CLISMD / resume-schedule unit tests."""

from __future__ import annotations

from unittest.mock import MagicMock

from homekit_client.hap_apply import (
    hap_name_vendor_ecobee_clear_hold,
    vendor_ecobee_clear_hold_wire_values,
)
from node_funcs import climateMap
from nodes.backends.homekit.Thermostat import HomeKitThermostat


def _make_node() -> HomeKitThermostat:
    hk = MagicMock()
    hk.hub_command = MagicMock(return_value=True)
    hk.schedule_thermostat_refresh_after_hold_clear = MagicMock()
    node = HomeKitThermostat.__new__(HomeKitThermostat)
    node.hk = hk
    hk.persist_comfort_setpoint = MagicMock()
    hk.program_comfort_setpoints_for = MagicMock(return_value={})
    node.device_id_hub = 'dev-1'
    node.address = 't9243'
    node.thermostat_id = '9243'
    node.set_driver_safe = MagicMock()
    node.getDriver = MagicMock(return_value='1')
    node._hub_write = MagicMock(return_value=True)
    node._hk_sp_sig_to_gv3 = {}
    node._hk_gv3_to_sp = {}
    node._hk_vendor_comfort_sp = {}
    node._configured_climate_refs = MagicMock(return_value=['home', 'away', 'sleep'])
    node.use_celsius = False
    node._hk_vendor_partial = {}
    node._hk_gv3_command_in_progress = False
    node._hk_commanded_gv3 = None
    node._hk_last_comfort_byte = None
    hk.hub_get = None
    return node


def test_mode_change_requests_query_and_saves_only_when_it_returns():
    """Climate Type change must not store the previous heat/cool. The query result does."""
    node = _make_node()
    node._hk_last_comfort_byte = 0
    node._hk_save_comfort_from_query = False
    node._hk_in_comfort_query = False
    node._configured_climate_refs = MagicMock(
        return_value=['away', 'home', 'sleep', 'smart1', 'smart2']
    )
    drivers = {'CLISPH': 64.0, 'CLISPC': 82.0}
    node.getDriver = lambda driver: drivers[driver]

    node.hk_comfort_gv3_resolver(3)
    node.hk.request_comfort_setpoint_query.assert_called_once_with(node)
    node.hk.persist_comfort_setpoint.assert_not_called()
    assert node._hk_save_comfort_from_query is True
    assert node._hk_sp_sig_to_gv3 == {}

    drivers['CLISPH'] = 70.0
    drivers['CLISPC'] = 74.0
    node._hk_save_comfort_from_query = False
    node.seed_comfort_setpoints_from_query()
    assert node._hk_gv3_to_sp[int(climateMap['smart1'])] == (70.0, 74.0)
    assert int(climateMap['smart2']) not in node._hk_gv3_to_sp


def test_new_temp_pair_fills_next_blank_comfort():
    """Smart1's saved pair must stay put. A different Temp pair fills Smart2."""
    node = _make_node()
    node._hk_last_comfort_byte = 3
    node._hk_sp_sig_to_gv3 = {}
    node._hk_gv3_to_sp = {}
    node._configured_climate_refs = MagicMock(
        return_value=['home', 'away', 'sleep', 'smart1', 'smart2']
    )
    node.hk.program_comfort_setpoints_for = MagicMock(return_value={'smart1': (45.0, 90.0)})
    drivers = {'CLISPH': 63.0, 'CLISPC': 73.0}
    node.getDriver = lambda driver: drivers[driver]
    node.seed_comfort_setpoints_from_query()
    node.hk.persist_comfort_setpoint.assert_called_with(
        '9243', 'smart2', 63.0, 73.0, device_id='dev-1'
    )
    node.set_driver_safe.assert_called_with('GV3', int(climateMap['smart2']))


def test_saved_extra_comfort_is_not_overwritten():
    """A new Temp pair must not replace Smart1 or Smart2 once both have values."""
    node = _make_node()
    node._hk_last_comfort_byte = 3
    node._configured_climate_refs = MagicMock(
        return_value=['home', 'away', 'sleep', 'smart1', 'smart2']
    )
    node.hk.program_comfort_setpoints_for = MagicMock(
        return_value={'smart1': (45.0, 90.0), 'smart2': (63.0, 73.0)}
    )
    drivers = {'CLISPH': 60.0, 'CLISPC': 80.0}
    node.getDriver = lambda driver: drivers[driver]
    node.seed_comfort_setpoints_from_query()
    node.hk.persist_comfort_setpoint.assert_not_called()
    node.set_driver_safe.assert_not_called()


def test_home_query_updates_a_saved_row():
    """Home is named by the hub, so a later read replaces that row while the schedule is running."""
    node = _make_node()
    node._hk_last_comfort_byte = 0
    node.hk.program_comfort_setpoints_for = MagicMock(return_value={'home': (64.0, 82.0)})
    drivers = {'CLISPH': 68.0, 'CLISPC': 76.0, 'CLISMD': 0}
    node.getDriver = lambda driver: drivers[driver]
    node.seed_comfort_setpoints_from_query()
    node.hk.persist_comfort_setpoint.assert_called_once_with(
        '9243', 'home', 68.0, 76.0, device_id='dev-1'
    )


def test_home_query_skips_live_setpoints_during_a_hold():
    """A hold's heat/cool are not the Home comfort, so the Home row stays as saved."""
    node = _make_node()
    node._hk_last_comfort_byte = 0
    node._hk_vendor_comfort_sp = {'home': (73.0, 78.0)}
    drivers = {'CLISPH': 71.0, 'CLISPC': 78.0, 'CLISMD': 1}
    node.getDriver = lambda driver: drivers[driver]
    node.seed_comfort_setpoints_from_query()
    node.hk.persist_comfort_setpoint.assert_not_called()
    assert node._hk_vendor_comfort_sp['home'] == (73.0, 78.0)


def test_home_query_skips_live_setpoints_that_differ_from_named_targets():
    """A device hold still reports Home while the setpoints are the hold."""
    node = _make_node()
    node._hk_last_comfort_byte = 0
    node._hk_vendor_comfort_sp = {'home': (73.0, 78.0)}
    drivers = {'CLISPH': 71.0, 'CLISPC': 78.0, 'CLISMD': 0}
    node.getDriver = lambda driver: drivers[driver]
    node.seed_comfort_setpoints_from_query()
    node.hk.persist_comfort_setpoint.assert_not_called()


def test_home_query_writes_configuration_row():
    """Home, Away, and Sleep drivers must be copied onto that comfort's configuration row."""
    node = _make_node()
    node._hk_last_comfort_byte = 0
    node._hk_vendor_partial = {}
    drivers = {'CLISPH': 68.0, 'CLISPC': 76.0}
    node.getDriver = lambda driver: drivers[driver]
    node.seed_comfort_setpoints_from_query()
    node.hk.persist_comfort_setpoint.assert_called_once_with(
        '9243', 'home', 68.0, 76.0, device_id='dev-1'
    )


def test_hap_clear_hold_names_and_wire_sequence():
    assert hap_name_vendor_ecobee_clear_hold() == 'VENDOR_ECOBEE_CLEAR_HOLD'
    assert vendor_ecobee_clear_hold_wire_values() == (False, True)


def test_cmd_set_schedule_mode_resume_clears_hold_and_refreshes():
    node = _make_node()
    node.getDriver.return_value = '1'

    node.cmd_set_schedule_mode({'value': 0})

    assert node._hub_write.call_args_list == [
        (('VENDOR_ECOBEE_CLEAR_HOLD', False),),
        (('VENDOR_ECOBEE_CLEAR_HOLD', True),),
    ]
    node.set_driver_safe.assert_called_once_with('CLISMD', 0)
    node.hk.schedule_thermostat_refresh_after_hold_clear.assert_called_once_with(node)


def test_cmd_set_schedule_mode_resume_noop_when_already_running():
    node = _make_node()
    node.getDriver.return_value = '0'

    node.cmd_set_schedule_mode({'value': 0})

    node._hub_write.assert_not_called()
    node.set_driver_safe.assert_not_called()
    node.hk.schedule_thermostat_refresh_after_hold_clear.assert_not_called()


def test_cmd_set_schedule_mode_hold_next_records_local_only():
    node = _make_node()
    node.getDriver.return_value = '0'

    node.cmd_set_schedule_mode({'value': 1})

    node._hub_write.assert_not_called()
    node.set_driver_safe.assert_called_once_with('CLISMD', 1)
    node.hk.schedule_thermostat_refresh_after_hold_clear.assert_not_called()


def test_mark_hold_active_after_gv3_write():
    node = _make_node()
    node.getDriver.return_value = '0'

    node.cmd_set_gv3({'value': 1})

    node.set_driver_safe.assert_any_call('GV3', 1)
    node.set_driver_safe.assert_any_call('CLISMD', 1)


def test_gv3_hold_type_defaults_to_hold_next_without_query():
    node = _make_node()
    assert node._hold_type_from_cmd({}) == 1
    assert node._hold_type_from_cmd({'query': {}}) == 1


def test_gv3_hold_type_from_query():
    node = _make_node()
    node.getDriver.return_value = '0'

    node.cmd_set_gv3({'value': 2, 'query': {'HoldType.uom25': '2'}})

    node.set_driver_safe.assert_any_call('GV3', 2)
    node.set_driver_safe.assert_any_call('CLISMD', 2)


def test_hold_setpoints_45f_writes_ecobee_heat_minimum():
    """GV3 comfort with heat 45 °F must not send TEMPERATURE_HEATING_THRESHOLD=7.0."""
    node = _make_node()
    node.use_celsius = False
    node._climd_write_mode = lambda: 3
    node._heat_cool_min_span = lambda: 3.0
    node._hub_write = MagicMock(return_value=True)

    assert node._hub_write_hold_setpoints(45.0, 78.0) is True

    assert node._hub_write.call_args_list[0].args == (
        'TEMPERATURE_HEATING_THRESHOLD',
        7.2,
    )
    assert node._hub_write.call_args_list[1].args[0] == 'TEMPERATURE_COOLING_THRESHOLD'
    assert node._hub_write.call_args_list[1].args[1] == 25.3


def test_cmd_set_gv3_vacation_writes_setpoints_then_hold():
    node = _make_node()
    node.getDriver.return_value = '3'
    node.use_celsius = False
    node.thermostat_id = '21892113032'
    node.device_id_hub = 'dev-1'
    node._configured_climate_refs = MagicMock(
        return_value=['home', 'away', 'sleep', 'vacation', 'smartAway']
    )
    node._program_comfort_sp = MagicMock(return_value={})
    node._hk_gv3_to_sp = {climateMap['vacation']: (50.0, 85.0)}
    node._hk_sp_sig_to_gv3 = {}
    node._hk_vendor_comfort_sp = {}
    node._hub_write_hold_setpoints = MagicMock(return_value=True)

    node.cmd_set_gv3({'value': climateMap['vacation']})

    node._hub_write_hold_setpoints.assert_called_once_with(50.0, 85.0)
    assert node._hub_write.call_args_list[0][0] == ('VENDOR_ECOBEE_SET_HOLD_SCHEDULE', 2)
    node.set_driver_safe.assert_any_call('GV3', climateMap['vacation'])
    node.set_driver_safe.assert_any_call('CLISPH', 50.0)
    node.set_driver_safe.assert_any_call('CLISPC', 85.0)


def test_cmd_set_gv3_working_uses_program_setpoints():
    node = _make_node()
    node.getDriver.return_value = '3'
    node.use_celsius = False
    node.thermostat_id = '421892113032'
    node._configured_climate_refs = MagicMock(
        return_value=['home', 'away', 'sleep', 'smart1']
    )
    node._program_comfort_sp = MagicMock(return_value={'smart1': (73.0, 78.0)})
    node._hk_gv3_to_sp = {}
    node._hk_sp_sig_to_gv3 = {}
    node._hk_vendor_comfort_sp = {}
    node._hub_write_hold_setpoints = MagicMock(return_value=True)

    node.cmd_set_gv3({'value': climateMap['smart1']})

    node._hub_write_hold_setpoints.assert_called_once_with(73.0, 78.0)
    assert node._hub_write.call_args_list[0][0] == ('VENDOR_ECOBEE_SET_HOLD_SCHEDULE', 3)


def test_cmd_set_pf_auto_respects_hk_heat_cool_min_delta():
    node = _make_node()
    node.getDriver = MagicMock(
        side_effect=lambda d: {'CLIMD': '3', 'CLISPH': '69', 'CLISPC': '71'}.get(d, '0')
    )
    node.use_celsius = False
    node.controller = MagicMock(effective_params={'hk_heat_cool_min_delta': '2'})
    node.set_clisph = MagicMock()
    node.set_clispc = MagicMock()
    node._mark_hold_active = MagicMock()

    node.cmd_set_pf({'cmd': 'CLISPH', 'value': 70})

    node.set_clisph.assert_called_once_with(70)
    node.set_clispc.assert_called_once_with(72)


def test_cmd_set_gv3_temp_slot_aborts_without_known_setpoints():
    node = _make_node()
    node.getDriver.return_value = '3'
    node.thermostat_id = '21892113032'
    node.device_id_hub = 'dev-1'
    node._configured_climate_refs = MagicMock(
        return_value=['home', 'away', 'sleep', 'vacation', 'smartAway']
    )
    node._program_comfort_sp = MagicMock(return_value={})
    node._hk_gv3_to_sp = {}
    node._hk_sp_sig_to_gv3 = {}
    node._hk_vendor_comfort_sp = {}

    node.cmd_set_gv3({'value': climateMap['smart1']})

    node._hub_write.assert_not_called()
    node.set_driver_safe.assert_not_called()


def test_hold_setpoints_heat_mode_writes_temperature_target():
    """In heat, a custom comfort must move TEMPERATURE_TARGET, not only the threshold."""
    node = _make_node()
    node.use_celsius = False
    node._climd_write_mode = lambda: 1
    node._heat_cool_min_span = lambda: 3.0
    node._hub_write = MagicMock(return_value=True)

    assert node._hub_write_hold_setpoints(71.0, 78.0) is True

    names = [call.args[0] for call in node._hub_write.call_args_list]
    assert names == ['TEMPERATURE_TARGET']


def test_hold_setpoints_cool_mode_writes_temperature_target():
    node = _make_node()
    node.use_celsius = False
    node._climd_write_mode = lambda: 2
    node._heat_cool_min_span = lambda: 3.0
    node._hub_write = MagicMock(return_value=True)

    assert node._hub_write_hold_setpoints(71.0, 78.0) is True

    names = [call.args[0] for call in node._hub_write.call_args_list]
    assert names == ['TEMPERATURE_TARGET']


def test_shared_pair_keeps_commanded_retiring():
    """Wakeup and Retiring can share 71/78. The comfort just commanded stays selected."""
    node = _make_node()
    node._hk_last_comfort_byte = 3
    node._hk_commanded_gv3 = int(climateMap['smart4'])
    node._configured_climate_refs = MagicMock(
        return_value=['home', 'away', 'sleep', 'smart1', 'smart4']
    )
    node.hk.program_comfort_setpoints_for = MagicMock(
        return_value={'smart4': (71.0, 78.0), 'smart1': (71.0, 78.0)}
    )
    node._hk_sp_sig_to_gv3 = {}
    drivers = {'CLISPH': 71.0, 'CLISPC': 78.0, 'CLIMD': 1}
    node.getDriver = lambda driver: drivers[driver]
    node._climd_write_mode = lambda: 1

    assert node._resolve_hk_comfort_gv3() == int(climateMap['smart4'])


def test_sleep_command_keeps_sleep_when_mode_byte_lags():
    """Sleep can leave CURRENT_MODE at Away. The Sleep heat still keeps Climate Type."""
    node = _make_node()
    node._configured_climate_refs = MagicMock(return_value=['home', 'away', 'sleep'])
    node.hk.program_comfort_setpoints_for = MagicMock(
        return_value={'away': (67.0, 82.0), 'sleep': (68.0, 75.0)}
    )
    drivers = {'CLISPH': 67.0, 'CLISPC': 82.0, 'CLIMD': 1, 'GV3': 1, 'CLISMD': 0}
    node.getDriver = lambda driver: drivers[driver]
    node._climd_write_mode = lambda: 1
    node.hk.hub_get = MagicMock(
        return_value=[
            {'characteristic': 'VENDOR_ECOBEE_CURRENT_MODE', 'value': 2},
            {'characteristic': 'TEMPERATURE_TARGET', 'value': 20.0},
        ]
    )

    node.cmd_set_gv3({'value': climateMap['sleep']})

    node.set_driver_safe.assert_any_call('GV3', climateMap['sleep'])


def test_config_edit_replaces_stale_smart5_signature():
    """Smart5 stored as 40/78 must not keep a leftover 50/85 mapping."""
    node = _make_node()
    node._hk_last_comfort_byte = 3
    node._configured_climate_refs = MagicMock(
        return_value=['home', 'away', 'sleep', 'smart1', 'smart5']
    )
    node.hk.program_comfort_setpoints_for = MagicMock(
        return_value={'smart1': (50.0, 85.0), 'smart5': (40.0, 78.0)}
    )
    node._hk_sp_sig_to_gv3 = {(50.0, 85.0): int(climateMap['smart5'])}
    drivers = {'CLISPH': 50.0, 'CLISPC': 85.0, 'CLIMD': 3}
    node.getDriver = lambda driver: drivers[driver]
    node._climd_write_mode = lambda: 3

    node.reload_comfort_from_config()

    assert node._resolve_hk_comfort_gv3() == int(climateMap['smart1'])
    node.set_driver_safe.assert_any_call('GV3', climateMap['smart1'])


def test_away_hold_stays_away_when_sleep_row_has_the_same_pair():
    """Office Hallway Away is 64/82. A stored Sleep row of 64/82 must not rename it."""
    node = _make_node()
    node._hk_last_comfort_byte = 2
    node._hk_commanded_gv3 = int(climateMap['away'])
    node._configured_climate_refs = MagicMock(return_value=['home', 'away', 'sleep'])
    node.hk.program_comfort_setpoints_for = MagicMock(
        return_value={'away': (68.0, 74.0), 'sleep': (64.0, 82.0)}
    )
    drivers = {'CLISPH': 64.0, 'CLISPC': 82.0, 'CLIMD': 3}
    node.getDriver = lambda driver: drivers[driver]
    node._climd_write_mode = lambda: 3

    assert node._resolve_hk_comfort_gv3() == int(climateMap['away'])
    node.seed_comfort_setpoints_from_query()
    node.hk.persist_comfort_setpoint.assert_called_with(
        '9243', 'away', 64.0, 82.0, device_id='dev-1'
    )
    node.set_driver_safe.assert_any_call('GV3', climateMap['away'])


def test_named_away_sleep_targets_do_not_replace_live_rows():
    """Named Away/Sleep targets on this hub are reversed. Live comfort rows stay."""
    node = _make_node()
    node.use_celsius = False
    node._hk_vendor_partial = {}
    node.hk.program_comfort_setpoints_for = MagicMock(
        return_value={'away': (67.0, 82.0), 'sleep': (68.0, 75.0)}
    )

    node.remember_hk_vendor_comfort_target('away', 'heat', 20.0)
    node.remember_hk_vendor_comfort_target('away', 'cool', 23.9)
    node.remember_hk_vendor_comfort_target('sleep', 'heat', 19.4)
    node.remember_hk_vendor_comfort_target('sleep', 'cool', 27.8)
    node.hk.persist_comfort_setpoint.assert_not_called()

    node._hk_last_comfort_byte = 1
    drivers = {'CLISPH': 68.0, 'CLISPC': 75.0, 'CLIMD': 1}
    node.getDriver = lambda driver: drivers[driver]
    node._climd_write_mode = lambda: 1
    node.seed_comfort_setpoints_from_query()
    node.hk.persist_comfort_setpoint.assert_called_with(
        '9243', 'sleep', 68.0, 75.0, device_id='dev-1'
    )

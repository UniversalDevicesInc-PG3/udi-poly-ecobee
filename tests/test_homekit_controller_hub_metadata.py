"""Hub ``list_devices`` metadata: pairing row vs ``accessories[]`` thermostat detection."""

from __future__ import annotations

from types import SimpleNamespace

from nodes.backends.homekit.Controller import HomeKitBackend


def _hk():
    d = SimpleNamespace(
        poly=SimpleNamespace(),
        address='ctrl',
        Notices=SimpleNamespace(),
        Data={},
        Params={},
        TypedData={},
        effective_params={},
    )
    return HomeKitBackend(d)


def test_thermostat_rows_top_level_category_still_works():
    hk = _hk()
    devices = [
        {'device_id': 'AA:BB', 'category': 9, 'primary_aid': 1},
    ]
    rows = hk._thermostat_rows_from_hub(devices)
    assert len(rows) == 1
    assert hk._hub_device_id(rows[0]) == 'aa:bb'


def test_thermostat_rows_from_accessories_when_pairing_not_cat9():
    hk = _hk()
    devices = [
        {
            'device_id': 'AA:BB',
            'category': 2,
            'primary_aid': 1,
            'accessories': [
                {'aid': 3, 'category': 9},
                {'aid': 5, 'name': 'Other'},
            ],
        },
    ]
    rows = hk._thermostat_rows_from_hub(devices)
    assert len(rows) == 1
    assert hk._thermostat_primary_aid_from_hub_row(rows[0]) == 3


def test_thermostat_rows_thermostat_like_flag():
    hk = _hk()
    devices = [
        {
            'device_id': 'cc:dd',
            'category': 2,
            'accessories': [{'aid': 7, 'thermostat_like': True}],
        },
    ]
    rows = hk._thermostat_rows_from_hub(devices)
    assert len(rows) == 1
    assert hk._thermostat_primary_aid_from_hub_row(rows[0]) == 7


def test_thermostat_primary_aid_min_of_multiple_thermostat_aids():
    hk = _hk()
    dev = {
        'device_id': 'x',
        'primary_aid': 1,
        'accessories': [
            {'aid': 4, 'thermostat_like': True},
            {'aid': 2, 'category': 9},
        ],
    }
    assert hk._thermostat_primary_aid_from_hub_row(dev) == 2


def test_thermostat_primary_aid_falls_back_when_no_accessory_match():
    hk = _hk()
    dev = {'device_id': 'x', 'primary_aid': 3, 'accessories': [{'aid': 2, 'category': 5}]}
    assert hk._thermostat_primary_aid_from_hub_row(dev) == 3


def test_accessory_category_label_thermostat():
    hk = _hk()
    assert HomeKitBackend._hub_accessory_row_is_thermostat({'aid': 1, 'category_label': 'THERMOSTAT'})


def test_empty_devices_no_rows():
    hk = _hk()
    assert hk._thermostat_rows_from_hub([]) == []


def test_thermostat_display_name_prefers_matching_accessory_row():
    hk = _hk()
    dev = {
        'device_id': 'aa',
        'name': 'Lake Living Room Occupancy',
        'primary_aid': 2,
        'accessories': [
            {'aid': 2, 'name': 'Lake Living Room', 'category': 9},
            {'aid': 3, 'name': 'Bedroom', 'thermostat_like': False},
        ],
    }
    assert hk._thermostat_primary_aid_from_hub_row(dev) == 2
    assert hk._thermostat_display_name_from_hub_row(dev) == 'Lake Living Room'


def test_thermostat_display_name_falls_back_to_pairing_name():
    hk = _hk()
    dev = {'device_id': 'bb', 'name': 'Only Top-Level'}
    assert hk._thermostat_display_name_from_hub_row(dev) == 'Only Top-Level'


def test_hub_devices_topology_fingerprint_stable_under_accessory_order():
    hk = _hk()
    a = [
        {
            'device_id': 'dc:9b:cc:02:9a:fe',
            'primary_aid': 1,
            'accessories': [
                {'aid': 2, 'name': 'B', 'serial_number': 'x'},
                {'aid': 1, 'name': 'A', 'serial_number': 'y'},
            ],
        },
    ]
    b = [
        {
            'device_id': 'dc:9b:cc:02:9a:fe',
            'primary_aid': 1,
            'accessories': [
                {'aid': 1, 'name': 'A', 'serial_number': 'y'},
                {'aid': 2, 'name': 'B', 'serial_number': 'x'},
            ],
        },
    ]
    assert hk._hub_devices_topology_fingerprint(a) == hk._hub_devices_topology_fingerprint(b)


def test_hub_devices_topology_fingerprint_changes_when_aid_added():
    hk = _hk()
    before = [
        {'device_id': 'aa:bb', 'primary_aid': 1, 'accessories': [{'aid': 1, 'name': 'T'}]},
    ]
    after = [
        {
            'device_id': 'aa:bb',
            'primary_aid': 1,
            'accessories': [{'aid': 1, 'name': 'T'}, {'aid': 3, 'name': 'S'}],
        },
    ]
    assert hk._hub_devices_topology_fingerprint(before) != hk._hub_devices_topology_fingerprint(after)


def test_hub_devices_topology_fingerprint_ignores_volatile_model_string():
    hk = _hk()
    a = [{'device_id': 'aa:bb', 'primary_aid': 1, 'accessories': [{'aid': 1}], 'model': 'ecobee4'}]
    b = [{'device_id': 'aa:bb', 'primary_aid': 1, 'accessories': [{'aid': 1}], 'model': 'ecobee5'}]
    assert hk._hub_devices_topology_fingerprint(a) == hk._hub_devices_topology_fingerprint(b)


def test_handler_typed_data_refreshes_profile_without_hub(tmp_path, monkeypatch):
    from node_funcs import climateMap

    class _TypedStore:
        def __init__(self, data: dict):
            self._data = data

        def load(self, data):
            self._data = data

        def __contains__(self, key):
            return key in self._data

        def __getitem__(self, key):
            return self._data[key]

        def keys(self):
            return self._data.keys()

    hk = _hk()
    profile_updates: list[bool] = []
    hk.poly = SimpleNamespace(updateProfile=lambda: profile_updates.append(True))
    hk._ws = None
    hk.Data = {}
    store = {
        'climate_programs': [
            {
                'thermostat_id': '001',
                'climates': [
                    {'climateRef': 'smart1', 'name': 'Workshop'},
                ],
            }
        ]
    }
    hk.TypedData = _TypedStore(store)
    monkeypatch.setattr(
        'nodes.backends.homekit.Controller.get_profile_info',
        lambda _log: {'version': '9.9.9'},
    )
    monkeypatch.setattr(
        'nodes.backends.homekit.Controller.customdata_user_snapshot',
        lambda _data: {},
    )
    monkeypatch.setattr(hk, '_plugin_root', lambda: tmp_path)
    (tmp_path / 'template').mkdir()
    (tmp_path / 'template' / 'en_us.txt').write_text('BASE-NLS = 1\n', encoding='utf-8')
    (tmp_path / 'template' / 'thermostat.xml').write_text('<nodedef id="EcobeeC_tstatid">\n', encoding='utf-8')
    (tmp_path / 'template' / 'thermostat_homekit.xml').write_text('', encoding='utf-8')
    (tmp_path / 'template' / 'editors.xml').write_text('<editor id="CT_tstatid" max="tstatcnt"/>\n', encoding='utf-8')

    hk.handler_typed_data(store)

    assert profile_updates == [True]
    nls = (tmp_path / 'profile' / 'nls' / 'en_us.txt').read_text(encoding='utf-8')
    assert f'CT_001-{climateMap["smart1"]} = Workshop' in nls


def test_typed_heat_cool_edit_replaces_learned_smart5_copy():
    """A Climate program labels edit must replace the learned climate_setpoints copy."""
    class _TypedStore:
        def __init__(self, data: dict):
            self._data = data

        def load(self, data):
            self._data = data

        def __contains__(self, key):
            return key in self._data

        def __getitem__(self, key):
            return self._data[key]

        def keys(self):
            return self._data.keys()

    hk = _hk()
    hk._ws = None
    hk.Data = {
        'climate_setpoints': {
            '001': {'smart5': {'heat': 50.0, 'cool': 85.0}},
        }
    }
    store = {
        'climate_programs': [
            {
                'thermostat_id': '001',
                'climates': [
                    {'climateRef': 'smart5', 'name': 'Smart5', 'heat': '40', 'cool': '78'},
                ],
            }
        ]
    }
    hk.TypedData = _TypedStore(store)
    node = SimpleNamespace(reload_comfort_from_config=lambda: None, thermostat_id='001')
    hk._thermostat_by_device = {'dev-1': node}

    hk.handler_typed_data(store)

    assert hk.Data['climate_setpoints']['001']['smart5'] == {'heat': 40.0, 'cool': 78.0}
    assert hk.program_comfort_setpoints_for('001')['smart5'] == (40.0, 78.0)


class _Notices(dict):
    def delete(self, key):
        self.pop(key, None)


def test_hub_warning_for_other_pairing_is_ignored():
    hk = _hk()
    hk.Notices = _Notices()
    hk._on_hub_warnings(
        [
            {
                'level': 'error',
                'code': 'accessories_load_failed',
                'message': 'list_accessories_and_characteristics failed',
                'device_id': '23:8d:f1:57:46:2e',
            }
        ]
    )
    assert 'homekit_hub_warnings' not in hk.Notices


def test_hub_warning_for_our_thermostat_is_kept():
    hk = _hk()
    hk.Notices = _Notices()
    hk._thermostat_by_device['5d:1a:eb:a5:3c:3e'] = object()
    hk._on_hub_warnings(
        [
            {
                'level': 'error',
                'code': 'accessories_load_failed',
                'message': 'list_accessories_and_characteristics failed',
                'device_id': '5D:1A:EB:A5:3C:3E',
            }
        ]
    )
    assert 'accessories_load_failed' in hk.Notices['homekit_hub_warnings']
    assert '5D:1A:EB:A5:3C:3E' in hk.Notices['homekit_hub_warnings']


def test_hub_warning_without_device_id_is_kept():
    hk = _hk()
    hk.Notices = _Notices()
    hk._on_hub_warnings(
        [{'level': 'warning', 'code': 'metadata_incomplete', 'message': 'hub-wide'}]
    )
    assert 'metadata_incomplete' in hk.Notices['homekit_hub_warnings']


def test_hub_warning_republish_after_device_is_known():
    hk = _hk()
    hk.Notices = _Notices()
    hk._on_hub_warnings(
        [
            {
                'level': 'error',
                'code': 'accessories_load_failed',
                'message': 'failed',
                'device_id': '5d:1a:eb:a5:3c:3e',
            }
        ]
    )
    assert 'homekit_hub_warnings' not in hk.Notices
    hk._thermostat_by_device['5d:1a:eb:a5:3c:3e'] = object()
    hk._publish_hub_warnings()
    assert 'accessories_load_failed' in hk.Notices['homekit_hub_warnings']


def test_maybe_update_profile_writes_custom_nls(tmp_path, monkeypatch):
    hk = _hk()
    hk.poly = SimpleNamespace(updateProfile=lambda: None)
    monkeypatch.setattr(
        'nodes.backends.homekit.Controller.get_profile_info',
        lambda _log: {'version': '9.9.9'},
    )
    monkeypatch.setattr(
        'nodes.backends.homekit.Controller.customdata_user_snapshot',
        lambda _data: {},
    )
    monkeypatch.setattr(hk, '_plugin_root', lambda: tmp_path)
    (tmp_path / 'template').mkdir()
    (tmp_path / 'template' / 'en_us.txt').write_text('BASE-NLS = 1\n', encoding='utf-8')
    (tmp_path / 'template' / 'thermostat.xml').write_text('<nodedef id="EcobeeC_tstatid">\n', encoding='utf-8')
    (tmp_path / 'template' / 'thermostat_homekit.xml').write_text('', encoding='utf-8')
    (tmp_path / 'template' / 'editors.xml').write_text('<editor id="CT_tstatid" max="tstatcnt"/>\n', encoding='utf-8')
    climates = {'123': [{'ref': 'home', 'name': 'Home'}]}
    hk._maybe_update_profile(climates)
    nls = tmp_path / 'profile' / 'nls' / 'en_us.txt'
    assert nls.is_file()
    assert 'CT_123-1 = Home' in nls.read_text(encoding='utf-8')

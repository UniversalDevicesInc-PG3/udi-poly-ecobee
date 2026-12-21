"""IoX thermostat node for HomeKit hub path (EcobeeHKF/EcobeeHKC drivers; hub read/write)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, TYPE_CHECKING

from udi_interface import LOGGER, Node

from const import driver_uom_from_list, driversMap, restore_template_uoms
from homekit_client import hap_apply
from node_funcs import get_valid_node_name

if TYPE_CHECKING:
    from .Controller import HomeKitBackend


class HomeKitThermostat(Node):
    """Thermostat child; *hk* is the active :class:`HomeKitBackend` instance.

    Uses nodedefs ``EcobeeHKC_*`` / ``EcobeeHKF_*`` (slim vs cloud ``EcobeeC_*`` / ``EcobeeF_*``):
    only drivers/commands supported via HomeKit. See README.
    """

    hint = '0x010c0100'

    def __init__(
        self,
        controller,
        primary: str,
        address: str,
        name: str,
        thermostat_id: str,
        use_celsius: bool,
        device_id_hub: str,
        hk: 'HomeKitBackend',
    ):
        self.controller = controller
        self.thermostat_id = thermostat_id
        self.device_id_hub = device_id_hub
        self.use_celsius = use_celsius
        self.hk = hk
        # Set True after HAP ``CurrentHeatingCoolingState`` value 3 is seen (extended 4-value encoding).
        self._hap_cur_hc_four_value = False
        self._hk_last_comfort_byte: int | None = None
        # Set when Climate Type or a setpoint event should be followed by one hub read.
        # The read's mode and both setpoints are saved together when it returns.
        self._hk_save_comfort_from_query = False
        self._hk_in_comfort_query = False
        # Hold Climate Type status until the command readback finishes.
        self._hk_gv3_command_in_progress = False
        self._hk_commanded_gv3: int | None = None
        self._hk_sp_sig_to_gv3: dict[tuple[float, float], int] = {}
        self._hk_gv3_to_sp: dict[int, tuple[float, float]] = {}
        self._hk_vendor_comfort_sp: dict[str, tuple[float, float]] = {}
        self._hk_vendor_partial: dict[tuple[str, str], float] = {}
        base = 'EcobeeHKC' if use_celsius else 'EcobeeHKF'
        self.drivers = deepcopy(driversMap[base])
        self.id = f'{base}_{thermostat_id}'
        nm = get_valid_node_name(name)
        super().__init__(controller.poly, primary, address, nm)
        self.name = nm
        # PG3 may overlay stale F UOMs from the node DB after a unit switch.
        restore_template_uoms(self.drivers, driversMap[base])

    def _drivers_map_key(self) -> str:
        return 'EcobeeHKC' if self.use_celsius else 'EcobeeHKF'

    def apply_display_units(self, use_celsius: bool) -> bool:
        """Switch ``EcobeeHKC_*`` / ``EcobeeHKF_*`` and restore template UOMs.

        Returns True when nodedef or any driver UOM changed (caller should ``add_node``).
        Driver values are kept; the next hub snapshot rewrites temperatures in the new units.
        """
        want = bool(use_celsius)
        base = 'EcobeeHKC' if want else 'EcobeeHKF'
        new_id = f'{base}_{self.thermostat_id}'
        changed = bool(self.use_celsius) != want or self.id != new_id
        self.use_celsius = want
        if self.id != new_id:
            old_vals = {d.get('driver'): d.get('value') for d in (self.drivers or [])}
            self.id = new_id
            merged = deepcopy(driversMap[base])
            for d in merged:
                key = d.get('driver')
                if key in old_vals:
                    d['value'] = old_vals[key]
            self.drivers = merged
            return True
        return restore_template_uoms(self.drivers, driversMap[base]) > 0 or changed

    def set_driver_safe(self, driver: str, val: Any, report: bool = True) -> None:
        uom = driver_uom_from_list(self.drivers, driver)
        if uom is None:
            uom = driver_uom_from_list(driversMap[self._drivers_map_key()], driver)
        try:
            self.setDriver(driver, val, report=report, force=True, uom=uom)
        except Exception:
            LOGGER.debug('setDriver %s=%r failed for %s', driver, val, self.address, exc_info=True)

    def set_st(self, val: float) -> None:
        self.set_driver_safe('ST', val)

    def set_climd(self, val: int) -> None:
        self.set_driver_safe('CLIMD', int(val))

    def set_clihcs(self, val: int) -> None:
        self.set_driver_safe('CLIHCS', int(val))

    def set_clifs(self, val: int) -> None:
        self.set_driver_safe('CLIFS', int(val))

    def set_clifrs(self, val: int) -> None:
        self.set_driver_safe('CLIFRS', int(val))

    def set_clisph(self, val: float, from_hap_c: bool = True) -> None:
        _ = from_hap_c
        self.set_driver_safe('CLISPH', float(val))
        self.refresh_gv3_after_hk_setpoint()

    def set_clispc(self, val: float, from_hap_c: bool = True) -> None:
        _ = from_hap_c
        self.set_driver_safe('CLISPC', float(val))
        self.refresh_gv3_after_hk_setpoint()

    def _configured_climate_refs(self) -> list[str]:
        if self.hk:
            return self.hk.command_climate_refs_for(self.thermostat_id, self.device_id_hub)
        return []

    def hk_comfort_gv3_resolver(self, hub_byte: int) -> int:
        """Resolve IoX ``GV3`` from Ecobee HAP comfort byte (uses setpoints for Temp / byte 3)."""
        prev = self._hk_last_comfort_byte
        byte = int(hub_byte)
        self._hk_last_comfort_byte = byte
        if getattr(self, '_hk_gv3_command_in_progress', False):
            try:
                return int(float(self.getDriver('GV3')))
            except (TypeError, ValueError):
                return self._resolve_hk_comfort_gv3()
        saved = dict(self._hk_sp_sig_to_gv3)
        gv3 = self._resolve_hk_comfort_gv3()
        # Mode is not ordered ahead of the thresholds, and a threshold that did not
        # change is omitted. Do not store the pair on hand. A query returns the mode
        # and both setpoints together; that result is what gets saved.
        if getattr(self, '_hk_in_comfort_query', False):
            self._hk_sp_sig_to_gv3 = saved
            return gv3
        if byte == hap_apply.ECOBEE_HK_COMFORT_TEMP and prev != byte:
            self._hk_sp_sig_to_gv3 = saved
            self._hk_save_comfort_from_query = True
            request = getattr(self.hk, 'request_comfort_setpoint_query', None) if self.hk else None
            if callable(request):
                request(self)
            return gv3
        if byte != hap_apply.ECOBEE_HK_COMFORT_TEMP:
            return gv3
        if byte == hap_apply.ECOBEE_HK_COMFORT_TEMP and not self._hk_save_comfort_from_query:
            self._remember_hk_comfort_signature(gv3)
        return gv3

    def refresh_gv3_after_hk_setpoint(self) -> None:
        if (
            self._hk_save_comfort_from_query
            or getattr(self, '_hk_in_comfort_query', False)
            or getattr(self, '_hk_gv3_command_in_progress', False)
        ):
            return
        if getattr(self, '_hk_last_comfort_byte', None) != hap_apply.ECOBEE_HK_COMFORT_TEMP:
            return
        gv3 = self._resolve_hk_comfort_gv3()
        self.set_driver_safe('GV3', gv3)

    def _bind_saved_extra_comfort_signatures(self) -> None:
        """Stored heat/cool always wins. A leftover learned pair must not keep the old row."""
        from node_funcs import climateMap

        stored_cache: dict[tuple[float, float], int] = {}
        occupied: set[int] = set()
        if not hasattr(self, '_hk_gv3_to_sp'):
            self._hk_gv3_to_sp = {}
        for ref, sp in self._program_comfort_sp().items():
            if ref in ('home', 'away', 'sleep'):
                continue
            if ref not in climateMap:
                continue
            gv = int(climateMap[ref])
            sig = hap_apply.comfort_setpoint_key(sp[0], sp[1])
            if sig not in stored_cache:
                stored_cache[sig] = gv
            occupied.add(gv)
            self._hk_gv3_to_sp[gv] = (float(sp[0]), float(sp[1]))
        learned: dict[tuple[float, float], int] = {}
        for sig, gv in (getattr(self, '_hk_sp_sig_to_gv3', None) or {}).items():
            gv_i = int(gv)
            if gv_i in occupied or sig in stored_cache:
                continue
            learned[sig] = gv_i
        learned.update(stored_cache)
        self._hk_sp_sig_to_gv3 = learned

    def reload_comfort_from_config(self) -> None:
        """Rebuild Climate Type matching from the current Climate program labels."""
        self._hk_sp_sig_to_gv3 = {}
        self._bind_saved_extra_comfort_signatures()
        if getattr(self, '_hk_last_comfort_byte', None) != hap_apply.ECOBEE_HK_COMFORT_TEMP:
            return
        if getattr(self, '_hk_gv3_command_in_progress', False):
            return
        self.set_driver_safe('GV3', self._resolve_hk_comfort_gv3())

    def _resolve_hk_comfort_gv3(self) -> int:
        self._bind_saved_extra_comfort_signatures()
        heat = cool = None
        try:
            heat = float(self.getDriver('CLISPH'))
            cool = float(self.getDriver('CLISPC'))
        except (TypeError, ValueError):
            pass
        hub_byte = self._hk_last_comfort_byte if self._hk_last_comfort_byte is not None else 0
        cache_in = getattr(self, '_hk_sp_sig_to_gv3', None) or {}
        gv3, cache = hap_apply.resolve_hk_comfort_gv3(
            hub_byte,
            heat_sp=heat,
            cool_sp=cool,
            configured_refs=self._configured_climate_refs(),
            sp_sig_to_gv3=cache_in,
        )
        self._hk_sp_sig_to_gv3 = cache
        gv3 = self._prefer_commanded_comfort(int(hub_byte), gv3, heat, cool)
        return gv3

    def _comfort_pair_for_ref(self, ref: str) -> tuple[float, float] | None:
        saved = self._program_comfort_sp().get(ref)
        if saved is not None:
            return float(saved[0]), float(saved[1])
        from node_funcs import climateMap

        cached = getattr(self, '_hk_gv3_to_sp', {}).get(int(climateMap.get(ref, -1)))
        if cached is not None:
            return float(cached[0]), float(cached[1])
        return None

    def _live_matches_comfort(self, ref: str, heat: float | None, cool: float | None) -> bool:
        saved = self._comfort_pair_for_ref(ref)
        if saved is None or heat is None:
            return False
        mode = self._climd_write_mode()
        if mode in (1, 4):
            return abs(float(heat) - float(saved[0])) < 0.6
        if mode == 2:
            return cool is not None and abs(float(cool) - float(saved[1])) < 0.6
        if cool is None:
            return False
        return hap_apply.comfort_setpoint_key(heat, cool) == hap_apply.comfort_setpoint_key(
            saved[0], saved[1]
        )

    def _prefer_commanded_comfort(
        self,
        hub_byte: int,
        gv3: int,
        heat: float | None,
        cool: float | None,
    ) -> int:
        """Keep the comfort just commanded when the live pair is shared or the mode byte lags."""
        from node_funcs import climateMap

        commanded = getattr(self, '_hk_commanded_gv3', None)
        if hub_byte == hap_apply.ECOBEE_HK_COMFORT_TEMP and commanded is not None:
            ref = hap_apply.gv3_to_comfort_ref(int(commanded), self._configured_climate_refs())
            if ref and self._live_matches_comfort(ref, heat, cool):
                return int(commanded)
        if hub_byte == hap_apply.gv3_to_ecobee_set_hold_schedule(int(climateMap['away'])):
            # Sleep can leave the mode byte at Away. Only keep Sleep when that
            # command is the one just sent. An Away hold whose pair matches the
            # stored Sleep row must stay Away.
            if commanded == int(climateMap['sleep']) and self._live_matches_comfort(
                'sleep', heat, cool
            ):
                return int(climateMap['sleep'])
        if hub_byte == hap_apply.ECOBEE_HK_COMFORT_TEMP:
            return gv3
        return gv3

    def _remember_hk_comfort_signature(self, gv3: int) -> None:
        heat = cool = None
        try:
            heat = float(self.getDriver('CLISPH'))
            cool = float(self.getDriver('CLISPC'))
        except (TypeError, ValueError):
            return
        if heat is None or cool is None:
            return
        if not hasattr(self, '_hk_sp_sig_to_gv3'):
            self._hk_sp_sig_to_gv3 = {}
        if not hasattr(self, '_hk_gv3_to_sp'):
            self._hk_gv3_to_sp = {}
        sig = hap_apply.comfort_setpoint_key(heat, cool)
        ref = hap_apply.gv3_to_comfort_ref(int(gv3), self._configured_climate_refs())
        saved = self._program_comfort_sp().get(ref) if ref else None
        if saved is not None:
            return
        for old_sig, old_gv in list(self._hk_sp_sig_to_gv3.items()):
            if int(old_gv) == int(gv3) and old_sig != sig:
                del self._hk_sp_sig_to_gv3[old_sig]
        self._hk_sp_sig_to_gv3[sig] = int(gv3)
        self._hk_gv3_to_sp[int(gv3)] = (float(heat), float(cool))
        if ref and self.hk:
            self.hk.persist_comfort_setpoint(
                self.thermostat_id,
                ref,
                float(heat),
                float(cool),
                device_id=self.device_id_hub,
            )

    def remember_hk_vendor_comfort_target(self, ref: str, band: str, hap_celsius: float) -> None:
        """Cache Ecobee vendor comfort target heat/cool from hub snapshot (home / sleep / away)."""
        r = str(ref or '').strip()
        b = str(band or '').strip().lower()
        if not r or b not in ('heat', 'cool'):
            return
        sp = hap_apply.driver_st_from_hap_celsius(self.use_celsius, float(hap_celsius))
        self._hk_vendor_partial[(r, b)] = float(sp)
        heat = self._hk_vendor_partial.get((r, 'heat'))
        cool = self._hk_vendor_partial.get((r, 'cool'))
        if heat is None or cool is None:
            return
        self._hk_vendor_comfort_sp[r] = (float(heat), float(cool))
        # Home's named target matches the program. Away and Sleep named targets on this
        # hub are reversed relative to the hold the thermostat actually applies.
        if r == 'home' and self.hk:
            self.hk.persist_comfort_setpoint(
                self.thermostat_id,
                r,
                float(heat),
                float(cool),
                device_id=self.device_id_hub,
            )

    def _program_comfort_sp(self) -> dict[str, tuple[float, float]]:
        if self.hk:
            return self.hk.program_comfort_setpoints_for(
                self.thermostat_id,
                device_id=self.device_id_hub,
            )
        return {}

    def _live_setpoints_follow_named_comfort(self, ref: str, heat: float, cool: float) -> bool:
        """True when the current heat/cool are that comfort's program, not a hold.

        HomeKit does not report a hold placed on the thermostat. Schedule Mode is a hold
        after this plugin places one. Home follows the named Home target. Away and Sleep
        follow the live pair while that comfort is active. A different Home pair is the hold
        (or a custom-comfort write that has not changed the mode byte yet).
        """
        try:
            if int(float(self.getDriver('CLISMD'))) != 0:
                return False
        except (TypeError, ValueError, KeyError):
            pass
        if ref in ('away', 'sleep'):
            return True
        vendor = getattr(self, '_hk_vendor_comfort_sp', {}).get(ref)
        if vendor is None:
            return True
        return hap_apply.comfort_setpoint_key(*vendor) == hap_apply.comfort_setpoint_key(
            heat, cool
        )

    def seed_comfort_setpoints_from_query(self) -> None:
        """After hub snapshot, seed GV3→setpoint cache from program + vendor targets."""
        from ecobee_program import seed_gv3_to_sp_from_comfort_maps
        from node_funcs import climateMap

        seed_gv3_to_sp_from_comfort_maps(
            self._hk_gv3_to_sp,
            program_sp=self._program_comfort_sp(),
            vendor_sp=self._hk_vendor_comfort_sp,
            climate_map=climateMap,
        )
        byte = getattr(self, '_hk_last_comfort_byte', None)
        if byte is None or not self.hk:
            return
        if int(byte) == hap_apply.ECOBEE_HK_COMFORT_TEMP:
            gv3 = self._resolve_hk_comfort_gv3()
            ref = hap_apply.gv3_to_comfort_ref(int(gv3), self._configured_climate_refs())
            saved = self._program_comfort_sp().get(ref) if ref else None
            try:
                heat = float(self.getDriver('CLISPH'))
                cool = float(self.getDriver('CLISPC'))
                sig = hap_apply.comfort_setpoint_key(heat, cool)
            except (TypeError, ValueError):
                return
            if saved is not None and hap_apply.comfort_setpoint_key(*saved) != sig:
                return
            if saved is not None:
                self.set_driver_safe('GV3', gv3)
                return
            self._remember_hk_comfort_signature(gv3)
            self.set_driver_safe('GV3', gv3)
            return
        try:
            heat = float(self.getDriver('CLISPH'))
            cool = float(self.getDriver('CLISPC'))
        except (TypeError, ValueError):
            heat = cool = None
        gv3 = self._prefer_commanded_comfort(
            int(byte),
            hap_apply.ecobee_hk_comfort_to_gv3(int(byte)),
            heat,
            cool,
        )
        ref = hap_apply.gv3_to_comfort_ref(int(gv3), self._configured_climate_refs())
        if not ref or heat is None or cool is None:
            return
        if ref in ('away', 'sleep'):
            self._hk_gv3_to_sp[int(gv3)] = (heat, cool)
            self.hk.persist_comfort_setpoint(
                self.thermostat_id,
                ref,
                heat,
                cool,
                device_id=self.device_id_hub,
            )
            self.set_driver_safe('GV3', gv3)
            return
        if not self._live_setpoints_follow_named_comfort(ref, heat, cool):
            return
        self._hk_gv3_to_sp[int(gv3)] = (heat, cool)
        self.hk.persist_comfort_setpoint(
            self.thermostat_id,
            ref,
            heat,
            cool,
            device_id=self.device_id_hub,
        )

    def _comfort_setpoints_for_gv3_command(self, gv3: int) -> tuple[float, float] | None:
        return hap_apply.resolve_gv3_comfort_setpoints(
            int(gv3),
            configured_refs=self._configured_climate_refs(),
            vendor_comfort_sp=self._hk_vendor_comfort_sp,
            program_comfort_sp=self._program_comfort_sp(),
            gv3_to_sp=self._hk_gv3_to_sp,
            sp_sig_to_gv3=self._hk_sp_sig_to_gv3,
        )

    def _hub_write_hold_setpoints(self, heat: float, cool: float) -> bool:
        """Write heat/cool for a comfort hold.

        Heat and cool follow ``TEMPERATURE_TARGET``. A threshold ack does not move that
        target. Auto writes both thresholds. Values are clamped to Ecobee's Celsius
        limits (45 °F heat is **7.2 °C**, not the **7.0** low-bias bin that returns
        **-70410**).
        """
        span = self._heat_cool_min_span()
        if cool < heat + span:
            cool = heat + span
        hv = hap_apply.iox_heat_to_hap_celsius(self, heat)
        cv = hap_apply.iox_cool_to_hap_celsius(self, cool)
        m = self._climd_write_mode()
        # Heat and cool follow TEMPERATURE_TARGET. A threshold ack does not move it.
        if m in (1, 4):
            return self._hub_write(hap_apply.hap_name_target_temperature(), hv)
        if m == 2:
            return self._hub_write(hap_apply.hap_name_target_temperature(), cv)
        if self._hub_write(
            hap_apply.hap_name_heating_threshold(), hv
        ) and self._hub_write(hap_apply.hap_name_cooling_threshold(), cv):
            return True
        return False

    def set_clismd(self, val: int) -> None:
        self.set_driver_safe('CLISMD', int(val))

    def _hold_type_from_cmd(self, cmd: dict, default: int = 1) -> int:
        """IoX optional ``HoldType`` on multi-select commands; default hold-next when omitted."""
        query = cmd.get('query') or {}
        raw = query.get('HoldType.uom25')
        if raw is None or raw == '':
            return default
        try:
            v = int(float(raw))
        except (TypeError, ValueError):
            return default
        return v if v in (1, 2) else default

    def _mark_hold_active(self, cmd: dict | None = None, hold_type: int | None = None) -> None:
        """Setpoint / comfort holds imply a manual hold; HAP does not expose hold duration."""
        if hold_type is None:
            hold_type = self._hold_type_from_cmd(cmd or {}, default=1)
        self.set_clismd(hold_type)

    def _hub_clear_hold(self) -> bool:
        """Resume programmed schedule via Ecobee vendor clear-hold button."""
        c = hap_apply.hap_name_vendor_ecobee_clear_hold()
        ok = True
        for val in hap_apply.vendor_ecobee_clear_hold_wire_values():
            if not self._hub_write(c, val):
                ok = False
        return ok

    def apply_hub_characteristic(self, characteristic: str, value: Any) -> bool:
        # Delegate to hap_apply (handles vendor UUIDs before :func:`classify` marks them UNKNOWN).
        return hap_apply.apply_characteristic_to_thermostat(self, characteristic, value, log=LOGGER)

    def query(self, cmd=None):
        if self.hk:
            self.hk.refresh_thermostat(self)
        self.reportDrivers()

    def _hub_write(self, hap_name: str, hap_value: Any) -> bool:
        if not self.hk:
            return False
        return self.hk.hub_command(self.device_id_hub, hap_name, hap_value)

    def _climd_write_mode(self) -> int:
        """IoX ``CLIMD`` for hub writes: 0 off, 1 heat, 2 cool, 3 auto, 4 aux."""
        try:
            return int(float(self.getDriver('CLIMD')))
        except (TypeError, ValueError):
            return 3

    def _heat_cool_min_span(self) -> float:
        """Minimum heat/cool separation when writing both thresholds (auto / CLIMD 3).

        HomeKit sends independent heating and cooling thresholds. Ecobee firmware enforces a
        **compressor minimum delta** (commonly **3 °F** or **2 °F** in the app, user-configurable).
        The plugin reserves at least that gap before writing so IoX and the physical stat agree.

        Configure **Custom Param** ``hk_heat_cool_min_delta`` to match your Ecobee app setting
        (degrees in the stat's display units; default **3**).
        """
        from params_flat import heat_cool_min_span_degrees

        ep = getattr(self.controller, 'effective_params', None) or {}
        return heat_cool_min_span_degrees(self.use_celsius, ep)

    def _hap_char_for_heat_driver_write(self) -> str:
        """HAP name for **CLISPH** writes.

        **Auto** uses heating/cooling **thresholds**. **Heat / aux** use the single
        ``TEMPERATURE_TARGET`` (Ecobee rejects threshold writes in single-setpoint modes).
        **Cool** keeps the heat **threshold** (inactive band for auto).
        """
        m = self._climd_write_mode()
        if m == 3:
            return hap_apply.hap_name_heating_threshold()
        if m == 2:
            return hap_apply.hap_name_heating_threshold()
        return hap_apply.hap_name_target_temperature()

    def _hap_char_for_cool_driver_write(self) -> str:
        """HAP name for **CLISPC** writes (inverse of :meth:`_hap_char_for_heat_driver_write`)."""
        m = self._climd_write_mode()
        if m == 3:
            return hap_apply.hap_name_cooling_threshold()
        if m in (1, 4):
            return hap_apply.hap_name_cooling_threshold()
        return hap_apply.hap_name_target_temperature()

    def cmd_set_pf(self, cmd):
        driver = cmd.get('cmd')
        if driver == 'CLISPH':
            heat = float(cmd['value'])
            m = self._climd_write_mode()
            span = self._heat_cool_min_span()
            if m == 3:
                cool = float(self.getDriver('CLISPC'))
                if cool < heat + span:
                    cool = heat + span
                hv = hap_apply.iox_heat_to_hap_celsius(self, heat)
                cv = hap_apply.iox_cool_to_hap_celsius(self, cool)
                if self._hub_write(
                    hap_apply.hap_name_heating_threshold(), hv
                ) and self._hub_write(hap_apply.hap_name_cooling_threshold(), cv):
                    self.set_clisph(heat)
                    self.set_clispc(cool)
                    self._mark_hold_active(cmd)
                return
            c = self._hap_char_for_heat_driver_write()
            v = hap_apply.iox_heat_to_hap_celsius(self, heat)
            if self._hub_write(c, v):
                self.set_clisph(heat)
                self._mark_hold_active(cmd)
        elif driver == 'CLISPC':
            cool = float(cmd['value'])
            m = self._climd_write_mode()
            span = self._heat_cool_min_span()
            if m == 3:
                heat = float(self.getDriver('CLISPH'))
                if heat > cool - span:
                    heat = cool - span
                hv = hap_apply.iox_heat_to_hap_celsius(self, heat)
                cv = hap_apply.iox_cool_to_hap_celsius(self, cool)
                if self._hub_write(
                    hap_apply.hap_name_heating_threshold(), hv
                ) and self._hub_write(hap_apply.hap_name_cooling_threshold(), cv):
                    self.set_clisph(heat)
                    self.set_clispc(cool)
                    self._mark_hold_active(cmd)
                return
            c = self._hap_char_for_cool_driver_write()
            v = hap_apply.iox_cool_to_hap_celsius(self, cool)
            if self._hub_write(c, v):
                self.set_clispc(cool)
                self._mark_hold_active(cmd)
        elif driver == 'CLIFS':
            c = hap_apply.hap_name_target_fan_state()
            v = int(cmd['value'])
            hap_v = hap_apply.clifs_to_hap_fan_target(v)
            if self._hub_write(c, hap_v):
                self.set_clifs(v)

    def cmd_set_mode(self, cmd):
        v = hap_apply.climd_to_hap_target_mode(int(cmd['value']))
        name = hap_apply.hap_name_target_heating_cooling()
        if self._hub_write(name, v):
            self.set_climd(int(cmd['value']))

    def cmd_set_humidity(self, cmd):
        if self._hub_write('TargetRelativeHumidity', int(cmd['value'])):
            self.set_driver_safe('GV1', int(cmd['value']))

    def _hub_read_hold_state(self) -> dict[str, float] | None:
        """Read mode and the active target after a hold. None means the read is unavailable."""
        getter = getattr(self.hk, 'hub_get', None) if self.hk else None
        if not callable(getter):
            return None
        try:
            rows = getter(
                self.device_id_hub,
                [
                    hap_apply.hap_name_vendor_ecobee_current_mode(),
                    hap_apply.hap_name_target_temperature(),
                    hap_apply.hap_name_heating_threshold(),
                    hap_apply.hap_name_cooling_threshold(),
                ],
            )
        except Exception:
            LOGGER.debug('HomeKit %s: hold readback failed', self.address, exc_info=True)
            return None
        if not isinstance(rows, (list, tuple)):
            return None
        out: dict[str, float] = {}
        for row in rows:
            name = str(row.get('characteristic') or '')
            if 'value' not in row:
                continue
            try:
                val = float(row.get('value'))
            except (TypeError, ValueError):
                continue
            if hap_apply.is_ecobee_current_mode_characteristic(name):
                out['mode'] = val
            elif name == hap_apply.hap_name_target_temperature() or name.endswith('TEMPERATURE_TARGET'):
                out['target_c'] = val
            elif 'HEATING_THRESHOLD' in name:
                out['heat_c'] = val
            elif 'COOLING_THRESHOLD' in name:
                out['cool_c'] = val
        return out or None

    def _hold_readback_took(
        self,
        gv3: int,
        hub_byte: int,
        comfort_sp: tuple[float, float] | None,
        state: dict[str, float],
    ) -> bool:
        """True when the thermostat applied the commanded comfort."""
        from node_funcs import climateMap

        mode = state.get('mode')
        target_c = state.get('target_c')
        target = None
        if target_c is not None:
            target = hap_apply.driver_st_from_hap_celsius(self.use_celsius, float(target_c))
        ref = hap_apply.gv3_to_comfort_ref(int(gv3), self._configured_climate_refs())
        if comfort_sp is None and ref in ('home', 'away', 'sleep'):
            comfort_sp = self._comfort_pair_for_ref(ref)
        if int(hub_byte) == hap_apply.ECOBEE_HK_COMFORT_TEMP:
            if target is None or comfort_sp is None:
                return mode is not None and int(mode) == hap_apply.ECOBEE_HK_COMFORT_TEMP
            want = comfort_sp[1] if self._climd_write_mode() == 2 else comfort_sp[0]
            return abs(float(target) - float(want)) < 0.6
        if mode is not None and int(mode) == int(hub_byte):
            return True
        if ref in ('away', 'sleep') and target is not None and comfort_sp is not None:
            want = comfort_sp[1] if self._climd_write_mode() == 2 else comfort_sp[0]
            if abs(float(target) - float(want)) < 0.6:
                return True
        if int(gv3) == int(climateMap['home']) and mode is not None and int(mode) == 0:
            return True
        return False

    def _apply_hold_readback(self, state: dict[str, float]) -> None:
        mode = state.get('mode')
        if mode is not None:
            self._hk_last_comfort_byte = int(mode)
        target_c = state.get('target_c')
        if target_c is not None:
            target = hap_apply.driver_st_from_hap_celsius(self.use_celsius, float(target_c))
            climd = self._climd_write_mode()
            if climd in (1, 4):
                self.set_driver_safe('CLISPH', target)
            elif climd == 2:
                self.set_driver_safe('CLISPC', target)
        heat = cool = None
        try:
            heat = float(self.getDriver('CLISPH'))
            cool = float(self.getDriver('CLISPC'))
        except (TypeError, ValueError):
            pass
        if mode is None:
            return
        gv3 = self._prefer_commanded_comfort(
            int(mode),
            hap_apply.ecobee_hk_comfort_to_gv3(int(mode)),
            heat,
            cool,
        )
        if int(mode) == hap_apply.ECOBEE_HK_COMFORT_TEMP:
            gv3 = self._resolve_hk_comfort_gv3()
        self.set_driver_safe('GV3', gv3)

    def cmd_set_gv3(self, cmd):
        """Climate / comfort index: maps to Ecobee ``VENDOR_ECOBEE_SET_HOLD_SCHEDULE`` on the hub."""
        try:
            v = int(float(cmd['value']))
        except (KeyError, TypeError, ValueError):
            LOGGER.debug('cmd_set_gv3: bad value %r', cmd)
            return
        c = hap_apply.hap_name_vendor_ecobee_set_hold_schedule()
        hub_byte = hap_apply.gv3_to_ecobee_set_hold_schedule(v)
        comfort_sp = None
        self._hk_gv3_command_in_progress = True
        self._hk_commanded_gv3 = v
        try:
            if hap_apply.gv3_command_needs_setpoints(v):
                comfort_sp = self._comfort_setpoints_for_gv3_command(v)
                if comfort_sp is None:
                    ref = hap_apply.gv3_to_comfort_ref(v, self._configured_climate_refs())
                    LOGGER.info(
                        'HomeKit %s: GV3=%s (%s) needs comfort setpoints but none are cached yet; '
                        'run QUERY while the stat is on this comfort, or activate it once on the Ecobee '
                        'app so the plugin can learn heat/cool, then retry.',
                        self.address,
                        v,
                        ref or '?',
                    )
                    return
                if not self._hub_write_hold_setpoints(comfort_sp[0], comfort_sp[1]):
                    return
            if not self._hub_write(c, hub_byte):
                return
            state = self._hub_read_hold_state()
            if state is not None and not self._hold_readback_took(v, hub_byte, comfort_sp, state):
                self._hk_commanded_gv3 = None
                self._apply_hold_readback(state)
                return
            self._hk_last_comfort_byte = int(hub_byte)
            self.set_driver_safe('GV3', v)
            if comfort_sp is not None:
                self.set_driver_safe('CLISPH', comfort_sp[0])
                self.set_driver_safe('CLISPC', comfort_sp[1])
            elif state is not None and state.get('target_c') is not None:
                target = hap_apply.driver_st_from_hap_celsius(
                    self.use_celsius, float(state['target_c'])
                )
                if self._climd_write_mode() in (1, 4):
                    self.set_driver_safe('CLISPH', target)
                elif self._climd_write_mode() == 2:
                    self.set_driver_safe('CLISPC', target)
            self._remember_hk_comfort_signature(v)
            self._mark_hold_active(cmd)
        finally:
            self._hk_gv3_command_in_progress = False

    def cmd_set_schedule_mode(self, cmd):
        """Schedule mode: **CLISMD** 0 = resume program; 1/2 recorded locally only on HomeKit."""
        try:
            v = int(float(cmd['value']))
        except (KeyError, TypeError, ValueError):
            LOGGER.debug('cmd_set_schedule_mode: bad value %r', cmd)
            return
        try:
            cur = int(float(self.getDriver('CLISMD')))
        except (TypeError, ValueError):
            cur = None
        if cur == v:
            return
        if v == 0:
            if self._hub_clear_hold():
                self.set_clismd(0)
                if self.hk:
                    self.hk.schedule_thermostat_refresh_after_hold_clear(self)
            return
        self.set_clismd(v)
        LOGGER.info(
            'HomeKit %s: CLISMD=%s stored locally; hold-next/indefinite are not set via HAP. '
            'Use GV3 or setpoints to place a hold, or CLISMD=0 to resume the schedule.',
            self.address,
            v,
        )

    def set_point(self, cmd):
        step = float(cmd.get('value', 1))
        if cmd.get('cmd') == 'DIM':
            step = -step
        mode = int(self.getDriver('CLIMD'))
        if mode == 0:
            return
        h_c = hap_apply.hap_name_heating_threshold()
        c_c = hap_apply.hap_name_cooling_threshold()
        t_t = hap_apply.hap_name_target_temperature()
        min_span = self._heat_cool_min_span()
        if mode == 3:
            heat = float(self.getDriver('CLISPH')) + step
            cool = float(self.getDriver('CLISPC')) + step
            if cool < heat + min_span:
                cool = heat + min_span
            hv = hap_apply.iox_heat_to_hap_celsius(self, heat)
            cv = hap_apply.iox_cool_to_hap_celsius(self, cool)
            if self._hub_write(h_c, hv) and self._hub_write(c_c, cv):
                self.set_clisph(heat)
                self.set_clispc(cool)
                self._mark_hold_active(cmd)
            return
        if mode == 1 or mode == 4:
            cur = float(self.getDriver('CLISPH'))
            nxt = cur + step
            v = hap_apply.iox_heat_to_hap_celsius(self, nxt)
            if self._hub_write(t_t, v):
                self.set_clisph(nxt)
                self._mark_hold_active(cmd)
            return
        cur = float(self.getDriver('CLISPC'))
        nxt = cur + step
        v = hap_apply.iox_cool_to_hap_celsius(self, nxt)
        if self._hub_write(t_t, v):
            self.set_clispc(nxt)
            self._mark_hold_active(cmd)

    commands = {
        'QUERY': query,
        'CLISPH': cmd_set_pf,
        'CLISPC': cmd_set_pf,
        'CLIFS': cmd_set_pf,
        'CLIMD': cmd_set_mode,
        'GV1': cmd_set_humidity,
        'CLISMD': cmd_set_schedule_mode,
        'GV3': cmd_set_gv3,
        'BRT': set_point,
        'DIM': set_point,
    }

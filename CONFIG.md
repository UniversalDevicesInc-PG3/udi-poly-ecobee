# Ecobee Node Server — configuration

**Start here.** This file is the main setup guide for new **HomeKit hub** installations.

---

## Prerequisites

1. **Install and pair on [udi-poly-homekit-hub](https://github.com/jimboca/udi-poly-homekit-hub) first** — follow its [CONFIG.md — Ecobee + IoX quick start](https://github.com/jimboca/udi-poly-homekit-hub/blob/master/CONFIG.md#ecobee--iox-quick-start). Your Ecobee must be paired on that hub and **not** left paired only to Apple Home.
2. This Node Server does **not** replace the HomeKit hub; it connects to it over **MQTT** (default) or **WebSocket**.

**Ecobee cloud (REST API):** Ecobee has cut off UDI / Polyglot Cloud OAuth for this integration. **New setups should use HomeKit hub mode.** Cloud mode only remains viable with a **personal Ecobee developer `api_key`** you registered before shared keys stopped working — see [Cloud backend (legacy)](#cloud-backend-legacy) below.

---

## Ecobee quick start (HomeKit)

1. Complete [HomeKit hub pairing](https://github.com/jimboca/udi-poly-homekit-hub/blob/master/CONFIG.md#ecobee--iox-quick-start) first. Confirm hub **GV0** = `1` and **GV1** = `2` (MQTT connected).
2. Add **Ecobee** from the PG3 store and start the Node Server.
3. Open **Configuration** → **Custom Configuration Parameters**.
4. On a **fresh install** you should see:
   - **`backend`** = `homekit` (seeded automatically)
   - **`hk_transport`** = `mqtt` (preferred default)
5. Confirm these match your HomeKit hub (see [Defaults checklist](#defaults-checklist) below). On a typical Polisy/eISY install, **do not change them** — just **Save**.
6. On the **Ecobee Controller** node, within about a minute:
   - **Ecobee Connection Status** = **true** when hello to the hub succeeded
   - **HomeKit MQTT** = **Connected** when using MQTT
7. Thermostat nodes (`t…`) and remote sensor nodes (`rs…`) should appear. If not, see [Verify success](#verify-success) and [Troubleshooting](#troubleshooting).

**`backend` seeding:** If **`backend`** is missing, the plugin sets it once: **`homekit`** for a brand-new NS; **`cloud`** only when OAuth, **`api_key`**, saved Ecobee tokens/PIN, or existing thermostat nodes indicate a legacy install. A value already stored in PG3 is never overwritten.

---

## Defaults checklist

On a typical single-hub Polisy/eISY install, these values should already match. Change only if you use a non-default broker or multiple hubs.

| HomeKit hub param | Ecobee param | Typical value |
|-------------------|--------------|---------------|
| `mqtt_enable` = `true` | `hk_transport` = `mqtt` | MQTT enabled on both sides |
| `mqtt_host` | `hk_mqtt_host` | `localhost` |
| `mqtt_port` | `hk_mqtt_port` | `1884` |
| `mqtt_hub_slug` | `hk_mqtt_hub_slug` | `default` |

**WebSocket fallback:** set **`hk_transport`** to **`websocket`**, **`hk_ws_url`** to e.g. `ws://127.0.0.1:8163`, and optionally **`hk_ws_token`** if the hub requires it. Enable MQTT on the hub is still recommended for production.

Saving Custom Params after changing **`hk_transport`** or any **`hk_ws_*` / `hk_mqtt_*`** field restarts the hub client immediately (no full Node Server restart required).

---

## Verify success

On the **Ecobee Controller** node (HomeKit mode):

| IoX status | Good value | Meaning |
|------------|------------|---------|
| **Ecobee Connection Status** | `true` | Active transport completed hello to the hub. |
| **HomeKit MQTT** | `Connected` | MQTT connected (when **`hk_transport`** is `mqtt`). |
| **HomeKit WebSocket** | `Connected` | WebSocket connected (only when **`hk_transport`** is `websocket`). |
| **Authorized** | reflects hub | Hub reported paired devices. |

**Healthy signs:** thermostat nodes (`t…`) and sensors (`rs…`) in IoX; no persistent **Notices** named **`homekit_hub_unreachable`**, **`homekit_no_thermostat`**, or **`homekit_hub_warnings`**.

**Logs:** `logs/debug.log` records **INFO** when the client starts and when **hello** succeeds; **WARNING** on transport problems.

**Notices:**

- **`homekit_hub_unreachable`** — cannot connect or hello failed; check hub is running and slug/host/port match.
- **`homekit_hub_disconnected`** — session dropped while retrying (deduped in UI about every 45 seconds).
- **`homekit_hub_warnings`** — structured warnings from the hub for **this** Ecobee's devices only (see udi-poly-homekit-hub **PROTOCOL.md**). A pairing that is not an imported thermostat or sensor, such as another accessory's **`accessories_load_failed`**, is not shown here.
- **`homekit_no_thermostat`** — hub sent devices but none became a thermostat node (includes JSON snapshot).

---

## Optional settings

- **`use_celsius`**: `auto`, `true`, or `false`. Default `auto` (treated as Fahrenheit on HomeKit). Set **`true`** so IoX status, setpoint commands, and program **If** conditions all use °C. Saving the param updates existing thermostat/sensor nodedefs; reopen the Admin Console if the degree symbol looks stale.
- **`dry_run`**: default **`false`**. Set **`true`** to log commands without sending them; Notice **`homekit_dry_run`** reminds you.
- **`hk_mqtt_client_slug`**: default **`udi-poly-ecobee`**. Set a unique value only if multiple Ecobee NS instances share one broker.
- **Custom Typed Params** (address overrides, [climate program labels](#climate-program-labels)): only needed for advanced installs — see [Reference: Typed params](#reference-custom-typed-configuration-parameters).

---

## Troubleshooting

### Ecobee NS starts but no thermostats appear

1. Confirm **udi-poly-homekit-hub** has the Ecobee paired (child node **ST** = paired on the hub).
2. Confirm hub **GV0** = `1` and **GV1** = `2`.
3. Confirm **`hk_mqtt_hub_slug`** matches hub **`mqtt_hub_slug`** (usually both `default`).
4. Check Notice **`homekit_no_thermostat`** and hub **`homekit_hub_warnings`**.

### `homekit_hub_unreachable` after reboot

The Ecobee client retries hello until the hub is up. If it persists more than a few minutes, restart the **HomeKit Hub** Node Server first, then Ecobee. Confirm MQTT broker on port **1884** is available on the Polisy/eISY.

### Wrong backend (`cloud` instead of `homekit`)

If this is a **new** HomeKit install but **`backend`** shows `cloud`, you may be upgrading a legacy NS. Set **`backend`** to **`homekit`** manually and **Save**, or remove and re-add the Node Server on a clean install. See seeding rules under [Ecobee quick start](#ecobee-quick-start-homekit).

### Celsius numbers with a Fahrenheit symbol

If **`use_celsius`** is **`true`** but IoX still shows °F (or program **If** wants Fahrenheit-scale values while **Heat Setpoint** commands use °C), restart the Node Server after this fix and reopen the Admin Console. The plugin now rewrites driver UOMs and switches ``EcobeeHKC_*`` / ``EcobeeHKF_*`` when you save **`use_celsius`**.

### Slug or broker mismatch

**`hk_mqtt_hub_slug`** must exactly match the hub's **`mqtt_hub_slug`**. **`hk_mqtt_host`** / **`hk_mqtt_port`** must reach the same broker the hub uses.

---

## Reference: Custom Configuration Parameters

Flat **Custom Params** (PG3). New installs: keys are seeded at startup so every row appears in the editor.

| Parameter | Required | Description |
| --------- | -------- | ----------- |
| `backend` | No | **`homekit`** or **`cloud`**. Seeding rules in [Ecobee quick start](#ecobee-quick-start-homekit). **`cloud`**: only realistic with a personal developer **`api_key`**. |
| `hk_transport` | No | **`mqtt`** (default, preferred) or **`websocket`**. Saving transport or `hk_*` fields restarts the hub client. |
| `hk_ws_url` | WS fallback | WebSocket URL of **udi-poly-homekit-hub**, e.g. `ws://127.0.0.1:8163`. |
| `hk_ws_token` | No | Optional hello token (**WebSocket only**). |
| `hk_mqtt_host` | MQTT | Broker hostname. Default `localhost`. |
| `hk_mqtt_port` | MQTT | Broker port. Default `1884`. |
| `hk_mqtt_username` | No | Broker username when required. |
| `hk_mqtt_password` | No | Broker password when required. |
| `hk_mqtt_hub_slug` | MQTT | Must match hub **`mqtt_hub_slug`**. Default `default`. Characters: `[A-Za-z0-9_-]`, length 1–128. |
| `hk_mqtt_client_slug` | MQTT | Client topic segment. Default **`udi-poly-ecobee`**. Unique per NS instance if sharing a broker. |
| `use_celsius` | No | `auto`, `true`, or `false`. Default `auto` (HomeKit: Fahrenheit). **`true`** = Celsius nodedefs and driver UOM 4 for **Temperature**, **Heat Setpoint**, and **Cool Setpoint** (status and program **If** match command editors). |
| `dry_run` | No | `true` / `false`. Default `false`. |
| `hk_heat_cool_min_delta` | No | HomeKit **Auto** mode: minimum separation between **Heat Setpoint** and **Cool Setpoint** when co-writing HAP thresholds (matches Ecobee app **Compressor minimum delta**). Integer **1–10** in the stat's display units (°F or °C). Default **`3`**. Set to **`2`** when the Ecobee app allows a 2° minimum. Cloud mode ignores this (Ecobee API enforces limits on the stat). |
| `api_key` | Cloud / PIN | Ecobee developer application key. See [Cloud backend](#cloud-backend-legacy). |

---

## Reference: Custom Typed Configuration Parameters

| Section | Purpose |
| ------- | ------- |
| **HomeKit thermostat address overrides** | Map hub `device_id` to thermostat id for IoX address `t<id>`. |
| **HomeKit remote sensor address overrides** | Optional hints for `rs_*` sensor addresses. |
| **Climate program labels** | Per-thermostat comfort display names for IoX **Climate Type** labels and editors. See [Climate program labels](#climate-program-labels). |

---

## Climate program labels

**Custom Typed Data → Climate program labels** stores friendly comfort names **per thermostat**. The plugin uses these names in IoX nodedef labels (**CTA_***, **CT_***, **CT_HK_***) and in per-thermostat **Climate Type** command lists.

### Structure

One top-level row per thermostat:

| Field | Purpose |
| ----- | ------- |
| `thermostat_id` | IoX address suffix (`t<id>`), e.g. `123456789012` |
| `name` | Thermostat display name (informational) |
| `device_id` | HomeKit hub device id (optional; helps match hub-only stats) |
| `climates` | Nested list of comforts for this stat |

Each nested **climates** row:

| Field | Purpose |
| ----- | ------- |
| `climateRef` | Ecobee program ref (e.g. `home`, `away`, `sleep`, `smart2`) |
| `name` | Label shown in IoX for that comfort |
| `heat` / `cool` | **Heat setpoint** / **Cool setpoint** for that comfort. **Home** is updated from the hub's named **Home** target. **Away** and **Sleep** follow the heat and cool reported while that comfort is active. While **Schedule Mode** is a hold, the live setpoints are not copied onto **Home**. Extra HomeKit comforts (**Smart1**–**Smart7**, **Vacation**, **Away Extended**, and the rest) are optional local copies. HomeKit does not publish those Ecobee program values. Leave the extra row blank and the plugin fills it once from the live pair, or type the values yourself. Those extra values are never replaced. See [Set up HomeKit extra comforts](#set-up-homekit-extra-comforts) and [How learning works](#how-learning-works). |

Example (cloud stat with custom Smart comforts):

```json
{
  "thermostat_id": "123456789012",
  "name": "Downstairs",
  "climates": [
    {"climateRef": "home", "name": "Home"},
    {"climateRef": "away", "name": "Away"},
    {"climateRef": "sleep", "name": "Sleep"},
    {"climateRef": "smart1", "name": "Workshop"},
    {"climateRef": "smart2", "name": "Guest"}
  ]
}
```

### Auto-initialization

You usually do **not** need to create rows manually:

- **Cloud:** rows are created or updated on **DISCOVER**. A new comfort takes its name from `program.climates` in the Ecobee API. A name already on the row is left as it is.
- **HomeKit:** rows are created when the hub device list is processed. Names start from the default catalog until you edit them here. A later hub update does not change a name you already have, including **Home**, **Away**, and **Smart1**.

After you change labels in Custom Typed Data, the plugin refreshes the IoX profile so **Climate Type** pick lists pick up the new text (cloud immediately on save; HomeKit on the next hub device list / profile write).

### Effect on **Climate Type** (cloud vs HomeKit)

**Cloud backend**

- **Climate Type** **status** uses the full comfort catalog with your custom names where configured.
- **Climate Type** **commands** list only comforts **configured on that thermostat** (from the Ecobee API), not the entire fixed catalog. Custom names appear in the command editor (**CT_***).

**HomeKit backend**

- **Climate Type** **status** uses the full comfort label range (**CTA_***) so current comfort and all configured names can display correctly. When Ecobee reports HAP byte **3** (Temp) for comforts beyond Home / Sleep / Away (e.g. **Vacation** and **Away Extended**), status resolves **Climate Type** from **Heat Setpoint** / **Cool Setpoint** signatures against the thermostat’s configured comfort list (not always **Smart1**).
- **Climate Type** **commands** use the four HomeKit hold slots (**CT_HK_***) indices **0–3** (Home / Away / Sleep / Temp). For comforts that need explicit setpoints (Temp slot, Vacation, Away Extended, etc.), the plugin writes the active target in **Heat** or **Cool**, and both thresholds in **Auto**, before the vendor hold. See [HomeKit Climate Type — commands and setpoints](#homekit-climate-type-commands-and-setpoints).

### HomeKit extra comforts

On HomeKit, **Climate Type** can put the thermostat on **Home**, **Away**, or **Sleep** directly. Those three holds tell the Ecobee to use the comfort already programmed on the stat.

Every other comfort is optional. HomeKit does not expose **Vacation**, **Away Extended**, **Smart5**, or the other extra programs as named holds. The plugin can keep a local copy of each extra row’s **Display name** and **Heat setpoint** / **Cool setpoint**, then write those temperatures and place a **Temp** hold. That is a hold at the stored temperatures. The Ecobee app and the thermostat show a temperature hold. They do not show that comfort’s name.

HomeKit also cannot sync those extra rows with the Ecobee app. If you change a comfort from 50 / 85 to 40 / 78 in the app, the plugin row stays at the old pair. **Climate Type** status for an extra comfort is only as good as that local copy. Live **Heat Setpoint**, **Cool Setpoint**, and **Schedule Mode** still follow the thermostat.

Use the extra rows only if you want IoX to place those temperature holds and to label a matching **Temp** pair. After an Ecobee app change, edit the plugin row to match, or clear the extra rows and learn them again. Saving **Climate program labels** reloads those **Heat setpoint** and **Cool setpoint** values immediately. **Climate Type** then matches the live pair against the edited rows. If you do not need that, leave the extra rows unused and use **Home**, **Away**, **Sleep**, and the live setpoints.

#### Set up HomeKit extra comforts

HomeKit never tells the plugin the Ecobee comfort name. The plugin fills the next blank extra row from the live **Heat Setpoint** and **Cool Setpoint**. You then rename that row.

1. Open **Custom Typed Data → Climate program labels** and find the thermostat.
2. Leave **Home**, **Away**, and **Sleep** as they are.
3. On each extra row (**Smart1** through **Smart7**, and any other extra row that already has values), clear **Heat setpoint** and **Cool setpoint**. Set **Display name** back to the catalog name, such as **Smart1**. Leave the rows in place. The plugin adds **Smart1**–**Smart7** again if those rows are removed, and a blank row is filled from the saved copy if the old heat and cool are still stored.
4. **Save**. A Node Server restart is not required. Saving clears the stored extra copies and reloads **Climate Type** matching.
5. In the Ecobee app, put the thermostat on one extra comfort.
6. Wait a few seconds until IoX shows the new **Heat Setpoint** and **Cool Setpoint**, and **Climate Type** shows the extra row that was just filled. **Query** on the thermostat does the same read by hand.
7. Refresh the configuration page. On that filled row, change **Display name** to the name used in the Ecobee app, such as **Vacation** or **Workshop**. Leave **Heat setpoint** and **Cool setpoint** as the plugin filled them.
8. **Save**.
9. Repeat steps 5 through 8 for the next extra comfort. Each new pair fills the next blank extra row, in **Smart1**, **Smart2**, and so on.

After this setup, choosing that **Climate Type** in IoX writes the stored temperatures and places a **Temp** hold. The Ecobee app and the thermostat still show a temperature hold, not the comfort name you typed.

If you later change that comfort’s temperatures in the Ecobee app and put the thermostat on it, the live pair no longer matches the saved row. The plugin fills the next blank extra row with the new pair, such as **Smart2** after **Smart1**. Rename that new row if you want a second local copy. Edit the original row’s **Heat setpoint** and **Cool setpoint** if you want IoX to keep using the new temperatures under the old name.

### HomeKit Climate Type — commands and setpoints

Ecobee HomeKit exposes only **four** hold choices on the wire: **Home**, **Sleep**, **Away**, and **Temp**. **Home**, **Away**, and **Sleep** tell the thermostat to use the comfort it already has programmed. Every other **Climate Type** (**Smart1** through **Smart7**, **Vacation**, **Away Extended**, and the rest) is sent as **Temp**, and the plugin has to write that comfort’s **Heat Setpoint** and **Cool Setpoint** first. HomeKit does not publish those temperatures until the thermostat is actually running that comfort. See [HomeKit extra comforts](#homekit-extra-comforts).

#### How learning works

1. On Node Server start, hub connect, and **Query**, the plugin reads the thermostat. **Home** has its own target on the hub, and that target updates **Heat setpoint** and **Cool setpoint** on the **Home** row. The live **Heat Setpoint** and **Cool Setpoint** are copied onto **Home** only while **Schedule Mode** is **Running** and they match the named **Home** target. A hold set on the thermostat can still report **Home** while the setpoints are the hold; those setpoints are not stored as **Home** when they differ from the hub's **Home** target. **Away** and **Sleep** take the heat and cool reported while that comfort is active. The hub's named **Away** and **Sleep** targets are not copied onto those rows. **Climate Type** commands for these three use the hold only. Ecobee applies the temperatures stored in the comfort; the plugin does not send setpoints.
2. **Smart1** and the other extra comforts are not named by HomeKit. They all share the **Temp** hold. Those rows stay blank until you type **Heat setpoint** and **Cool setpoint**, or until a blank row is filled once as described below. Values already on an extra comfort are never replaced. To learn the extra comforts from the Ecobee app, follow [Set up HomeKit extra comforts](#set-up-homekit-extra-comforts).
3. Choosing **Climate Type** **Smart1** (or **Smart2**, **Vacation**, and so on) before those two numbers exist does not change the thermostat. The plugin does not send the command. **Climate Type** stays on the comfort the thermostat is already using, and the next status update shows that comfort again.
4. HomeKit does not promise that **Climate Type** arrives before the new temperatures, and a temperature that did not change is not sent at all. On this hub, comfort changes showed up as **Heat Setpoint** / **Cool Setpoint** events and **Climate Type** was not in the event stream. When either a **Climate Type** change or one of those setpoint events arrives, the plugin asks the hub for **Climate Type**, **Heat Setpoint**, and **Cool Setpoint** in one read. **Home** takes that read only when **Schedule Mode** is **Running** and the pair matches the hub's named **Home** target. A hold leaves the **Home** row as it is. **Away** and **Sleep** take the live pair while that comfort is active. For an extra comfort, a pair that matches a row already saved is left alone. A new pair fills one extra comfort that is still blank, such as **Smart2** when **Smart1** already has values. **Query** does the same read by hand. An extra comfort that already has values is never replaced.
5. Send **Climate Type** for that comfort again. In **Heat** or **Cool**, the plugin writes the active target for that comfort, then places the hold. In **Auto**, it writes both thresholds first. **Schedule Mode** becomes **Hold Next**. **Schedule Mode** **Running** resumes the program. After the hold, the plugin reads **Climate Type** and the active target. If the thermostat did not take the hold, **Climate Type** stays on the comfort the hub reports.

Type **Heat setpoint** and **Cool setpoint** on an extra comfort yourself. Those numbers are what the next **Climate Type** command sends, and a later hub read does not replace them. Changing the temperatures of that comfort on the thermostat does not move it to another row and does not change the values already saved. A blank extra row can still be filled the first time a new pair is seen. **Home** follows the hub's named **Home** target and does not follow the live setpoints while **Schedule Mode** is a hold. **Away** and **Sleep** follow the setpoint reported while that comfort is active.

**Heat setpoint** and **Cool setpoint** are kept across a Node Server restart. Restarting does not clear them. Comfort names on those rows are kept the same way. A restart does not put them back to **Home**, **Away**, or **Smart1**.

| Source | What is stored |
|--------|----------------|
| **Startup / hub reconnect / Query** | **Home** from the hub's named **Home** target. Live setpoints are stored on **Home** only while **Schedule Mode** is **Running** and they match that target. **Away** and **Sleep** from the live pair while that comfort is active |
| **Climate Type** changes to **Home**, **Away**, or **Sleep** | **Home** is updated from the hub's named **Home** target. **Away** and **Sleep** are updated from the active setpoint after the hold |
| **Climate Type** or a heat/cool event for an extra comfort | One hub read. A new pair fills one blank extra comfort. A row that already has values is not changed |
| **Values you type** on an extra comfort | Kept. A hub read does not replace them |

**Climate Type** index **Smart1** is also the HomeKit **Temp** slot. If this thermostat has no **Smart1** program, that command selects the first extra comfort configured on the stat (often **Vacation**).

---

## Reference: HomeKit behavior vs cloud

### Overview

- **No Ecobee OAuth or PIN** on the HomeKit path; pairing lives in **udi-poly-homekit-hub**.
- Thermostats appear as **`t…`** nodes; remote sensors as **`rs…`**. **No weather / forecast nodes** on HomeKit.
- **Realtime updates** from hub events; **Query** triggers a snapshot read. On hub connect / Node Server start, each thermostat also gets an automatic debounced snapshot to cache comfort setpoints for **Climate Type** commands.
- Hub metadata characteristics are informational only (not copied to IoX drivers). That includes Wi-Fi/transport, Siri, AirPlay, media, and diagnostics. Other unknown HAP chars may log **`homekit_unknown_chars`** notices.
- Temperature display follows **`use_celsius`** in Custom Params, not HAP Temperature Display Units. Status UOM and command editors stay aligned (Celsius = UOM 4 / °C). Changing **`use_celsius`** on an existing install republishes the C/F nodedef so program **If** and **Then** use the same scale.

### HomeKit thermostat node (drivers and commands)

HomeKit thermostats use **`EcobeeHKC_*`** / **`EcobeeHKF_*`** (Celsius / Fahrenheit) — slimmer than cloud nodedefs.

**Supported via hub:** **Temperature**, **Heat Setpoint**, **Cool Setpoint**, **Mode**, **Fan Mode**, **Humidity**, **HVAC State**, **Fan State**, **Humidification Setpoint**, **Schedule Mode**, **Climate Type**, **Setpoint Up** / **Setpoint Down**, **Query**.

In **Auto** mode, **Heat Setpoint** / **Cool Setpoint** commands enforce a minimum gap before writing to the hub so IoX matches the physical thermostat. Default gap is **3** degrees; set Custom Param **`hk_heat_cool_min_delta`** to **`2`** (or your Ecobee app **Compressor minimum delta**) when the stat allows a narrower range. Value is in the stat's display units (°F or °C per **`use_celsius`**).

**Climate Type** **(HomeKit):** **Status** uses the full comfort label range with per-thermostat custom names. When the hub reports HAP byte **3** (Temp), status disambiguates **Vacation**, **Away Extended**, and other extra comforts using setpoint signatures (not always catalog **Smart1**). If two extra comforts share the same heat and cool, the comfort just commanded stays selected. An **Away** hold stays **Away** even when the live heat and cool match the stored **Sleep** row. **Commands** use **CT_HK_*** indices **home (0), away (1), sleep (2), smart1 (3)**; index **3** maps to the first configured extra comfort when **smart1** is not on the stat. For Temp-slot and collision comforts, the plugin writes the active target in **Heat** or **Cool**, and both thresholds in **Auto**, before the vendor hold. See [HomeKit Climate Type — commands and setpoints](#homekit-climate-type-commands-and-setpoints).

**Schedule Mode** **(HomeKit):** **Running** sends the Ecobee vendor **clear hold** sequence on the hub and refreshes the thermostat snapshot. **Hold Next** (1) and **Hold Indefinite** (2) update the IoX driver only — HomeKit does not expose hold duration the way the cloud API does. **Heat Setpoint** / **Cool Setpoint** and **Climate Type** writes imply a hold (**Schedule Mode** becomes **Hold Next**); use **Schedule Mode** = **Running** to resume the programmed schedule.

**Removed vs cloud (not on HomeKit node):** **Fan On Time**, **Backlight On Intensity**, **Backlight Sleep Intensity**, **ECO+**, etc. Use the Ecobee app or cloud if you need those.

**Hold duration:** HomeKit cannot set hold-next vs indefinite independently. After a hold is placed via setpoints or **Climate Type**, **Schedule Mode** reports **Hold Next** (hold active). Use the Ecobee app or cloud backend if you need the exact hold type.

**Fan Mode** uses the same IoX values as cloud (**auto = 0**, **on = 1**); HAP TargetFanState is translated at the hub boundary.

### Limitations (HomeKit path)

The Ecobee app's full program list is not exposed as distinct HomeKit **hold bytes** — only **Home, Sleep, Away,** and **Temp** on the wire. **Home**, **Away**, and **Sleep** can be commanded directly. Extra comforts are optional local copies in **Climate program labels**. HomeKit does not sync those rows with the Ecobee app. Custom names for additional comforts appear in **Climate Type** status only while the stored heat and cool still match the live pair. Commanding them from IoX writes those stored setpoints and a **Temp** hold. The Ecobee app and the thermostat show that hold, not the comfort name. A later temperature change in the Ecobee app fills the next blank extra row. See [HomeKit extra comforts](#homekit-extra-comforts). Schedules, hold duration, and some comfort features may not map 1:1 to HomeKit.

After profile upgrades, restart the Node Server and let the profile refresh so nodedefs update.

---

## Cloud backend (legacy)

Use only if you have a **working personal Ecobee developer API key** (not UDI / Polyglot Cloud OAuth) which is an oauth key pointing back to the portal.

1. Set **`backend`** to **`cloud`** and configure **`api_key`**.
2. On first start you receive a PIN.
3. Log in at the Ecobee web site → Profile → **My Apps** → **Add Application** → enter the PIN.
4. Wait for approval (checked every 60 seconds; do not restart during this step).
5. Thermostats, sensors, weather, and forecast nodes are added via the Ecobee API (refreshes about every 3 minutes). The access token lasts about an hour; the plugin refreshes it and keeps updating those nodes with the new token. A restart is not required for that refresh.

**Climate Type** **(cloud):** **Status** and **commands** use per-thermostat comfort lists from the Ecobee API. The command editor (**CT_***) shows only comforts configured on that stat, with labels from [Climate program labels](#climate-program-labels) when set. See [Effect on Climate Type](#effect-on-climate-type-cloud-vs-homekit) for details.

**Schedule mode:** **Schedule Mode** — **Running** / **Hold Next** / **Hold Indefinite** on all backends. On **HomeKit**, only **Running** is sent to the hub (vendor clear hold); **Hold Next** and **Hold Indefinite** are IoX-only. See [HomeKit behavior vs cloud](#reference-homekit-behavior-vs-cloud) for **Climate Type** hold limits.

With Polyglot OAuth, **`api_key`** overrides injected defaults and must use a redirect URI matching `https://polyglot.isy.io/api/oauth/callback`. Do not rely on historical UDI-provided keys for new setups.

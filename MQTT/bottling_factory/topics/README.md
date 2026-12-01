# MQTT topics for the two AnyLog nodes

Node A is the standalone operator and the query node. Its broker takes Line 2 only: capper settings, measured torque, capper inlet pressure, and inspection counts.

Node B is the second operator. Its broker takes Line 1 bottle-format records, Line 3 run-state samples, and pressure at the compressed-air supply.

Each stream goes to one broker. Subscribing both nodes to the same topic would copy the rows onto both operators.

`broker=local` is that node's own broker. `master_node=!ledger_conn` is the ledger that node is already using. `dynamic=true` stores the topic policies there. Those topic namespaces are the transport view. The logical paths in the table below are the `bottling_plant` namespace, and they are different strings.

The commands match `config.yaml` as shipped. If you change a broker host to something other than localhost, run `python install_ingestion.py --print` and use that output. A non-local host is written as `broker=<host> and port=<port>` instead of `broker=local`.

## Source map

| Node | Broker | MQTT topic | Table | UNS path |
| --- | --- | --- | --- | --- |
| A | 127.0.0.1:32150 | `mqtt/node_a/src/capper_settings` | `mydb.capper_settings` | `bottling_plant/line_2/capper/settings` |
| A | 127.0.0.1:32150 | `mqtt/node_a/src/capper_torque` | `mydb.capper_torque` | `bottling_plant/line_2/capper/torque_nm` |
| A | 127.0.0.1:32150 | `mqtt/node_a/src/capper_inlet_pressure` | `mydb.capper_inlet_pressure` | `bottling_plant/line_2/capper/inlet_pressure_kpa` |
| A | 127.0.0.1:32150 | `mqtt/node_a/src/inspection_counts` | `mydb.inspection_counts` | `bottling_plant/line_2/inspection/counts` |
| B | 127.0.0.1:32160 | `mqtt/node_b/src/line1_bottle_format` | `mydb.line1_bottle_format` | `bottling_plant/line_1/production/bottle_format` |
| B | 127.0.0.1:32160 | `mqtt/node_b/src/line3_run_state` | `mydb.line3_run_state` | `bottling_plant/line_3/run_state` |
| B | 127.0.0.1:32160 | `mqtt/node_b/src/air_supply_pressure` | `mydb.air_supply_pressure` | `bottling_plant/utilities/compressed_air/supply_pressure_kpa` |

Timestamps in every payload are UTC (`YYYY-MM-DD HH:MM:SS`). `plant_timezone` is `UTC`. `torque_nm` is N·m. `pressure_kpa` is kPa. `bottles_inspected` and `bottles_rejected_improper_cap` are counts for `interval_seconds` of 60. `data_label` is `simulated`. The reject rate is `sum(bottles_rejected_improper_cap) / sum(bottles_inspected)`.

`bottles_rejected_improper_cap` counts bottles rejected for improperly seated caps. Line 1 rows include `bottle_format`, `batch_id`, and `effective_time`. Line 3 rows include `run_state` (`stopped`, `starting`, `running`). Capper settings include `bottle_format`, `torque_setpoint_nm`, and `inlet_pressure_min_kpa` on every sample.

## Node A

REST `http://127.0.0.1:32149`. Broker `127.0.0.1:32150`.

From `bottling_factory`:

```bash
python3 install_ingestion.py
```

Or paste this block at the Node A prompt (`make attach ANYLOG_TYPE=standalone-operator` in the AnyLog docker-compose checkout):

```text
<run msg client where
  broker=local and
  user-agent=anylog and
  master_node=!ledger_conn and
  log=false and
  topic=(
    name=mqtt/node_a/src/capper_settings and
    dbms="mydb" and
    table="capper_settings" and
    dynamic=true and
    column.timestamp.timestamp="bring [timestamp]" and
    column.scenario_id.str="bring [scenario_id]" and
    column.event_id.str="bring [event_id]" and
    column.data_label.str="bring [data_label]" and
    column.plant_timezone.str="bring [plant_timezone]" and
    column.site.str="bring [site]" and
    column.line.str="bring [line]" and
    column.asset.str="bring [asset]" and
    column.bottle_format.str="bring [bottle_format]" and
    column.torque_setpoint_nm.float="bring [torque_setpoint_nm]" and
    column.inlet_pressure_min_kpa.float="bring [inlet_pressure_min_kpa]"
  )>

<run msg client where
  broker=local and
  user-agent=anylog and
  master_node=!ledger_conn and
  log=false and
  topic=(
    name=mqtt/node_a/src/capper_torque and
    dbms="mydb" and
    table="capper_torque" and
    dynamic=true and
    column.timestamp.timestamp="bring [timestamp]" and
    column.scenario_id.str="bring [scenario_id]" and
    column.event_id.str="bring [event_id]" and
    column.data_label.str="bring [data_label]" and
    column.plant_timezone.str="bring [plant_timezone]" and
    column.site.str="bring [site]" and
    column.line.str="bring [line]" and
    column.asset.str="bring [asset]" and
    column.sensor_id.str="bring [sensor_id]" and
    column.torque_nm.float="bring [torque_nm]"
  )>

<run msg client where
  broker=local and
  user-agent=anylog and
  master_node=!ledger_conn and
  log=false and
  topic=(
    name=mqtt/node_a/src/capper_inlet_pressure and
    dbms="mydb" and
    table="capper_inlet_pressure" and
    dynamic=true and
    column.timestamp.timestamp="bring [timestamp]" and
    column.scenario_id.str="bring [scenario_id]" and
    column.event_id.str="bring [event_id]" and
    column.data_label.str="bring [data_label]" and
    column.plant_timezone.str="bring [plant_timezone]" and
    column.site.str="bring [site]" and
    column.line.str="bring [line]" and
    column.asset.str="bring [asset]" and
    column.sensor_id.str="bring [sensor_id]" and
    column.pressure_kpa.float="bring [pressure_kpa]"
  )>

<run msg client where
  broker=local and
  user-agent=anylog and
  master_node=!ledger_conn and
  log=false and
  topic=(
    name=mqtt/node_a/src/inspection_counts and
    dbms="mydb" and
    table="inspection_counts" and
    dynamic=true and
    column.timestamp.timestamp="bring [timestamp]" and
    column.scenario_id.str="bring [scenario_id]" and
    column.event_id.str="bring [event_id]" and
    column.data_label.str="bring [data_label]" and
    column.plant_timezone.str="bring [plant_timezone]" and
    column.site.str="bring [site]" and
    column.line.str="bring [line]" and
    column.asset.str="bring [asset]" and
    column.sensor_id.str="bring [sensor_id]" and
    column.interval_seconds.int="bring [interval_seconds]" and
    column.bottles_inspected.int="bring [bottles_inspected]" and
    column.bottles_rejected_improper_cap.int="bring [bottles_rejected_improper_cap]"
  )>
```

Watch the broker:

```bash
mosquitto_sub -h 127.0.0.1 -p 32150 -t 'mqtt/node_a/#' -v
```

After a replay, on Node A:

```text
get data nodes where dbms = mydb and table = inspection_counts
get columns where dbms = mydb and table = capper_settings
get columns where dbms = mydb and table = capper_torque
get columns where dbms = mydb and table = capper_inlet_pressure
get columns where dbms = mydb and table = inspection_counts
```

## Node B

REST `http://127.0.0.1:32159`. Broker `127.0.0.1:32160`.

Paste this block at the Node B prompt (`make attach ANYLOG_TYPE=operator`):

```text
<run msg client where
  broker=local and
  user-agent=anylog and
  master_node=!ledger_conn and
  log=false and
  topic=(
    name=mqtt/node_b/src/line1_bottle_format and
    dbms="mydb" and
    table="line1_bottle_format" and
    dynamic=true and
    column.timestamp.timestamp="bring [timestamp]" and
    column.scenario_id.str="bring [scenario_id]" and
    column.event_id.str="bring [event_id]" and
    column.data_label.str="bring [data_label]" and
    column.plant_timezone.str="bring [plant_timezone]" and
    column.site.str="bring [site]" and
    column.line.str="bring [line]" and
    column.asset.str="bring [asset]" and
    column.bottle_format.str="bring [bottle_format]" and
    column.batch_id.str="bring [batch_id]" and
    column.effective_time.timestamp="bring [effective_time]"
  )>

<run msg client where
  broker=local and
  user-agent=anylog and
  master_node=!ledger_conn and
  log=false and
  topic=(
    name=mqtt/node_b/src/line3_run_state and
    dbms="mydb" and
    table="line3_run_state" and
    dynamic=true and
    column.timestamp.timestamp="bring [timestamp]" and
    column.scenario_id.str="bring [scenario_id]" and
    column.event_id.str="bring [event_id]" and
    column.data_label.str="bring [data_label]" and
    column.plant_timezone.str="bring [plant_timezone]" and
    column.site.str="bring [site]" and
    column.line.str="bring [line]" and
    column.asset.str="bring [asset]" and
    column.run_state.str="bring [run_state]"
  )>

<run msg client where
  broker=local and
  user-agent=anylog and
  master_node=!ledger_conn and
  log=false and
  topic=(
    name=mqtt/node_b/src/air_supply_pressure and
    dbms="mydb" and
    table="air_supply_pressure" and
    dynamic=true and
    column.timestamp.timestamp="bring [timestamp]" and
    column.scenario_id.str="bring [scenario_id]" and
    column.event_id.str="bring [event_id]" and
    column.data_label.str="bring [data_label]" and
    column.plant_timezone.str="bring [plant_timezone]" and
    column.site.str="bring [site]" and
    column.line.str="bring [line]" and
    column.asset.str="bring [asset]" and
    column.sensor_id.str="bring [sensor_id]" and
    column.pressure_kpa.float="bring [pressure_kpa]"
  )>
```

Watch the broker:

```bash
mosquitto_sub -h 127.0.0.1 -p 32160 -t 'mqtt/node_b/#' -v
```

On Node B:

```text
get data nodes where dbms = mydb and table = line1_bottle_format
get data nodes where dbms = mydb and table = line3_run_state
get data nodes where dbms = mydb and table = air_supply_pressure
```

Node A can query those three tables with `run client ()` because both operators advertise `mydb` and share the master. The walkthrough is [../README.md](../README.md).

AnyLog topic filters in these clients are exact names. Do not add a `+` wildcard to them.

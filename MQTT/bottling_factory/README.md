# Bottling-line incident

One simulated shift on a bottling plant. Line 2 caps and inspects bottles. Around 9:20 a.m. the inspection station records more improperly seated caps. The demo gives an agent the measurements and the plant relationships it needs to investigate that increase from a single question.

Node A is the standalone operator from [MQTT/factory/README.md](../factory/README.md). It is the query node, and it stores Line 2. Node B is the second operator. It stores Line 1 production, Line 3 run state, and pressure at the compressed-air supply. The nodes share one ledger and keep different cluster names, so one SQL statement or one MCP connection on Node A can read both.

MQTT topics are the broker subscriptions. The logical paths live in the `bottling_plant` namespace and are not the same strings. The relationships an operator would otherwise have to type — which line supplies bottles, which machine feeds the next, and which equipment draws from the shared air header — are object policies under `bottling_plant/knowledge`.

Timezone: `UTC`. Scenario date: `2026-03-18`. 09:20 is `2026-03-18 09:20:00`. Row timestamps and `plant_timezone` are `UTC`, including on the `bottling_plant` object.

Values are labeled `data_label = simulated`. Torque is in N·m (`torque_nm`). Pressure is in kPa (`pressure_kpa`). Inspection fields are counts for a 60-second interval. The reject rate is `sum(bottles_rejected_improper_cap) / sum(bottles_inspected)`.

| Node | Broker | What it stores |
| --- | --- | --- |
| A, standalone-operator | `127.0.0.1:32150` | capper settings, torque, capper inlet pressure, inspection counts |
| B, operator | `127.0.0.1:32160` | Line 1 bottle format, Line 3 run state, supply pressure |

The topic, table, and UNS path for every source are in [topics/README.md](topics/README.md).

## Requirements

- The two AnyLog nodes from [MQTT/factory/README.md](../factory/README.md), already sharing a ledger
- Docker, for those nodes
- Python 3.10 or newer
- An AnyLog license in the node environment, not in this directory

Default ports, matching that factory layout:

| Node | TCP | REST | MQTT broker | Cluster |
| --- | --- | --- | --- | --- |
| A, standalone-operator | 32148 | 32149 | 32150 | `anylog-cluster1` |
| B, operator | 32158 | 32159 | 32160 | `anylog-cluster2` |

`LEDGER_CONN` on the operator is `127.0.0.1:32148`. Leave the cluster names different so the nodes do not form one high-availability pair. Set `ENABLE_MQTT=false` on both so the sample public broker is not subscribed. On the standalone node set `SYSTEM_QUERY=true` and `ENABLE_MCP=true` so an MCP client can connect.

If the brokers or REST ports on your machines differ, change `bottling_factory/config.yaml` or export the variables in [.env.example](.env.example). Do not put a license key or an `Authorization` value in `config.yaml`.

## Install the publisher

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r bottling_factory/requirements.txt
```

The remaining commands run from `bottling_factory`:

```bash
cd bottling_factory
```

Optional authentication and address overrides:

```bash
cp .env.example .env
# edit .env, then:
set -a
source .env
set +a
```

`ANYLOG_AUTHORIZATION` is sent as the HTTP `Authorization` header when it is non-empty. `.env` is local and is not part of the demo data.

## Check the scenario before any node is involved

```bash
python3 validate_scenario.py
python3 publisher.py --dry-run
```

`validate_scenario.py` rebuilds the shift from `config.yaml` and checks the evidence: reject rates, a stable capper, a Line 1 format that matches that capper, distinct pressure sensors, and the order from the Line 3 restart through the pressure drop, torque variation, higher rejects, and recovery. With the default seed the local rates are:

| Window (plant time) | Rejected | Inspected | Rate |
| --- | --- | --- | --- |
| 08:40–09:19 baseline | 40 | 4726 | 0.8464% |
| 09:20–09:37 incident | 151 | 2160 | 6.9907% |
| 09:38–09:50 recovery | 13 | 1558 | 0.8344% |

Torque standard deviation is about 0.022 N·m before 09:16 and about 0.103 N·m from 09:16 until 09:34. `--dry-run` prints the same payloads with their UTC timestamps and does not open a socket.

## Configure the nodes

Start the standalone node, then the operator, using the steps in [MQTT/factory/README.md](../factory/README.md):

```bash
make up ANYLOG_TYPE=standalone-operator
make up ANYLOG_TYPE=operator
make full-test ANYLOG_TYPE=standalone-operator
make full-test ANYLOG_TYPE=operator
```

Those `make` commands run in the AnyLog `docker-compose` checkout, not in this repository.

Install the MQTT clients. This POSTs one `run msg client` command per topic to the node that should store it:

```bash
python3 install_ingestion.py
```

To read the commands without contacting the nodes:

```bash
python3 install_ingestion.py --print
```

The same text is in [ingestion/node_a.anylog](ingestion/node_a.anylog), [ingestion/node_b.anylog](ingestion/node_b.anylog), and [topics/README.md](topics/README.md). Paste a node's block at that node's prompt if you prefer the CLI. Reach the prompt with `make attach ANYLOG_TYPE=standalone-operator` or `make attach ANYLOG_TYPE=operator`, then detach with `ctrl-d`.

Publish the plant namespace and the relationship policies through Node A:

```bash
python3 uns/publish_plant.py
```

That inserts `uns/plant.json` on Node A. The message clients use `master_node=!ledger_conn`, so table policies go to the ledger the node is already using. Inside these containers that is `host.docker.internal:32148`, not `127.0.0.1`. Running it again leaves policies that already exist in place. Object names in the file are resolved to policy ids at insert time.

Confirm both clients and both sides of the data:

```text
get streaming
get data nodes where dbms = mydb and table = inspection_counts
get data nodes where dbms = mydb and table = line3_run_state
blockchain get uns where namespace = bottling_plant
blockchain get object where name = rel_line2_capper_draws_from_air
```

Run the first three on Node A after data has arrived. `inspection_counts` should be on Node A. `line3_run_state` should be on Node B. The relationship object is metadata, so Node A can read it either way.

## Run the factory

```bash
python3 publisher.py
```

This stays connected. Every row is stamped with the current UTC time. From 06:00 to 18:00 the lines are in production. Every morning Line 3 restarts at 09:12, shared supply pressure falls, capper inlet pressure drops below 550 kPa, and inspection records the higher cap-reject rate around 09:20. After 09:50 the shift continues normally until 18:00. Overnight, Line 3 is stopped and inspection counts are zero. Ctrl-C stops the publisher. The node subscriptions stay in place.

`publish.live_sleep_seconds` in `config.yaml`, or `--sleep 60`, is the real pause between samples. The default publishes one sample per second.

The live run does not drop tables. Two samples in the same second would share an `event_id`, so the publisher waits for the clock to move before it sends another.

## Replay one shift

```bash
python3 publisher.py --once
```

`--once` connects to both brokers, connects the `mydb` database when the node does not already have it, drops only this demo's local tables, then writes the 08:40–09:50 shift from `scenario_date` as fast as the brokers accept it. Payload timestamps stay on that scenario clock. `publish.replay_sleep_seconds` in `config.yaml`, or `--sleep 0.2`, inserts a pause between scenario minutes.

Tables cleared on Node A, database `mydb`:

- `capper_settings`
- `capper_torque`
- `capper_inlet_pressure`
- `inspection_counts`

Tables cleared on Node B, database `mydb`:

- `line1_bottle_format`
- `line3_run_state`
- `air_supply_pressure`

No other database is dropped. Each of these seven tables is dropped on both nodes when that node still has a local copy, so a replica is not left behind. A table that has not been created yet is left alone, so the first replay can publish into an empty node. Dropping a table that is only still declared on the blockchain returns the same err 3 and is skipped. Run `python3 publisher.py --once` again to replay. The drop happens before the new messages, so inspection totals are replaced rather than added together. `python3 validate_nodes.py` fails if any `event_id` is stored more than once.

`--no-replace` skips the drop. A second publish with that flag duplicates rows. Use it only when you mean to append.

If a message client still has these topics buffered, wait until `get streaming` shows the new rows, then run `validate_nodes.py`. Do not run `exit msg client all` on a node that also serves other subscriptions.

Watch either broker while the replay runs:

```bash
mosquitto_sub -h 127.0.0.1 -p 32150 -t 'mqtt/node_a/#' -v
mosquitto_sub -h 127.0.0.1 -p 32160 -t 'mqtt/node_b/#' -v
```

## What the records show

Default clocks are plant time on `2026-03-18`.

- From 08:40 until 09:12, Line 2 is running. Capper settings stay on bottle format `BTL-500ML`, torque setpoint 1.8 N·m, and inlet minimum 550 kPa. Line 1 reports the same format, batch `L1-20260318-A`, effective at 06:00 (`2026-03-18 06:00:00`). Torque and both pressures move inside a narrow band. The cap reject rate stays near 0.8%. Line 3 is `stopped`.
- At 09:12 Line 3 is `starting`. At 09:13 it is `running`.
- Supply pressure then falls. By 09:14 it is about 641 kPa, down from about 689 kPa at 09:12. The inlet sensor is a different instrument (`PT-L2-CAPPER-INLET`, not `PT-AIR-SUPPLY`) and reads lower.
- At 09:16 the inlet reading is about 536 kPa, below the 550 kPa minimum still present in the capper settings. Torque from 09:16 until 09:34 is more variable than the earlier samples.
- Inspection counts bottles that were capped four minutes earlier. The higher fraction of improperly seated caps begins at 09:20.
- Supply and inlet pressure recover, torque tightens again at 09:34, and the reject rate is back near the baseline at 09:38.

Capper settings are published every minute of the shift, including during the incident. Line 1's format, batch, and effective time are published every minute as well. Those rows are the comparison. An empty changeover list is not what the agent has to go on.

The simulated schedule that produces this shape stays in `scenario.py` and `validate_scenario.py`. It is not a column in the MQTT payload.

## Operator prompt

Give the agent only this question, in a new conversation, with the MCP client connected to Node A (`http://127.0.0.1:32149/mcp/sse`).

```text
Why did cap rejects increase on Line 2 around 9:20 a.m.?
```

## Expected interpretation

This section is the reading of the default shift. It is not an agent transcript, and it is not part of the operator prompt.

A first answer should weigh three possibilities and cite rows from both nodes.

1. The capper settings changed. The settings rows disagree. `bottle_format`, `torque_setpoint_nm`, and `inlet_pressure_min_kpa` stay at `BTL-500ML`, 1.8, and 550 from 08:40 through recovery.
2. Line 1 supplied a different bottle. The Line 1 rows disagree. Through the incident they still show format `BTL-500ML`, batch `L1-20260318-A`, effective at 06:00 plant time, which is the format on the Line 2 capper.
3. The shared compressed-air header lost pressure. This is the explanation the timings support. `bottling_plant/knowledge/draws_from/line_2_capper` and `bottling_plant/knowledge/draws_from/line_3_equipment` both point at `asset_compressed_air_supply`. The Line 3 link’s subject is `asset_line_3`, whose stored rows are `bottling_plant/line_3/run_state`. The supply-pressure sensor measures that header. The inlet-pressure sensor measures the Line 2 capper inlet. `bottling_plant/knowledge/feeds/capper_to_inspection` says the capper feeds inspection, so inspection is downstream of capping. Line 3 goes from `stopped` to `starting` at 09:12. Supply pressure falls after that. Inlet pressure, on the other sensor, then crosses the configured minimum. Torque variation increases. The higher improper-cap fraction shows up at 09:20, four minutes after the inlet crossing, and the reject rate moves from under 1% to about 7%. After inlet pressure and torque recover, the reject rate follows by the same four minutes.

The leading explanation is the shared-air pressure drop, because the settings and the Line 1 format stay matched while the pressure, torque, and reject series move together. The records show that Line 3's restart comes first and the supply-pressure drop comes after it. They do not isolate Line 3 from every other consumer on that header, so the order is not proof that the restart caused the drop.

Walk the agent can do from Node A without being told those links:

- `blockchain get root policies` and the children of `bottling_plant`
- `bottling_plant/line_2/inspection/counts`, `bottling_plant/line_2/capper/settings`, `bottling_plant/line_2/capper/torque_nm`, `bottling_plant/line_2/capper/inlet_pressure_kpa`
- `bottling_plant/line_1/production/bottle_format`
- `bottling_plant/line_3/run_state`
- `bottling_plant/utilities/compressed_air/supply_pressure_kpa`
- `bottling_plant/knowledge/supplies/line_1_to_line_2`
- `bottling_plant/knowledge/feeds/filler_to_capper` and `capper_to_inspection`
- `bottling_plant/knowledge/draws_from/line_2_capper` and `line_3_equipment`
- `bottling_plant/knowledge/measures/supply_pressure` and `inlet_pressure`

Each measurement object carries `dbms`, `table`, and `where`. Relationship objects carry `relation`, `subject_name`, and `target_name`.

## Validate through Node A

```bash
python3 validate_nodes.py
```

The script calls Node A only. It prints `get data nodes` for every demo table, then the SQL rows behind the baseline and incident rates, the capper settings, the Line 1 batch, and the timestamps of the Line 3 restart, supply drop, inlet crossing, torque spread, reject increase, and recovery. It then reads `rel_line2_capper_draws_from_air` and `rel_line3_equipment_draws_from_air` from Node A and requires Line 1, Line 3, and supply-pressure rows to come back through that same connection.

A query you can paste on Node A:

```text
run client () sql mydb format=table and timezone=utc "SELECT timestamp, bottles_inspected, bottles_rejected_improper_cap FROM inspection_counts WHERE scenario_id = 'bottling-20260318' AND timestamp >= '2026-03-18 09:20:00' AND timestamp < '2026-03-18 09:38:00' ORDER BY timestamp"
```

That window is 09:20 through 09:37 plant time. The upper bound is exclusive.

If Node A is not reachable, `validate_nodes.py` exits with status 2 and lists the live checks it could not run. `validate_scenario.py` remains the local check.

## Ask from an MCP client

Point the client at Node A only:

```text
http://127.0.0.1:32149/mcp/sse
```

Start a new conversation. Send the operator question and nothing about Line 1, Line 3, or compressed air. Keep the reply next to the expected interpretation above. Agreement is the interesting result. A write-up should show which policies and rows the agent actually opened.

This repository does not record a live agent answer. Run that conversation on your nodes and keep it separate from the expected interpretation.

## Stop

Stop the publisher with `ctrl-c` if it is still in a paced replay. The fast replay exits on its own.

Leave the AnyLog nodes up if you want to query the shift. To stop them, use the `docker-compose` checkout:

```bash
make down ANYLOG_TYPE=operator
make down ANYLOG_TYPE=standalone-operator
```

That stops the nodes. It is separate from the table drop the publisher uses for a replay.

# Data center digital twin

A small simulated data center you can watch in a browser. Press a button to fail the cooling, and it warns you before the racks overheat. **All data is simulated.**

![The building with cooling unit 1 failed and a warning that four racks are heating up](docs/2-warning.png)

**Status:** the 10-rack version works on my Windows laptop, and I have run it with its backend on real AWS in Mumbai. I removed the AWS part afterwards, so nothing is running there now.

## Run it on Windows

You need Python 3.11 or newer. In PowerShell, from this folder:

```powershell
python -m tools.demo
```

Your browser opens the live page. The first readings take up to a minute. Press **Fail the cooling**, wait about two minutes for the warning, then press **Repair the cooling**. It stops by itself after 30 minutes.

## What a cooling failure looks like

These screenshots are from one run on my laptop.

**1. The cooling fails.** Unit 1 stops, and cool air no longer reaches racks 1 to 5. The racks are still near 23 °C.

![Cooling unit 1 crossed out while every rack still shows a normal temperature](docs/1-cooling-failed.png)

**2. The system warns early.** The warning came 2 minutes after the failure. The hottest racks were near 26 °C, well below the 32 °C limit. The picture at the top of this page shows that moment.

**3. Each rack shows its own state.** Racks 1, 2, 3 and 5 are heating up. Rack 4 is warming more slowly, so it has no warning yet. Racks 6 to 10 have their own cooling unit and stay normal.

![Rack temperatures: four racks marked heating up, six marked normal](docs/3-rack-temperatures.png)

**4. The cooling is repaired.** Cool air reaches racks 1 to 5 again. Two racks still show a warning, because the rule looks at the last three minutes.

![Both cooling units running, with racks 1 and 3 still marked as heating up](docs/4-cooling-repaired.png)

**5. The warnings clear.** This took 60 seconds after the repair. No rack was heading for 32 °C any more, but racks 1 to 3 were still near 27 °C and needed longer to return to about 23 °C.

![All racks marked normal while racks 1 to 5 are still warmer than the rest](docs/5-warnings-cleared.png)

The page in this screenshot says "back to normal". It now says "All warnings cleared", which is more exact.

| Measured in this run | Result |
| --- | --- |
| Failure to first warning | 2 minutes |
| Repair to all warnings cleared | 60 seconds |
| Hottest rack shown in the screenshots | 27.7 °C, below the 32 °C limit |

## How it works

```text
Simulator ──> Gateway ──> Backend ──> Live page
10 racks      keeps each   stores it    drawing,
              reading      and checks   alert and
              until it is  for heat     button
              stored
```

[NOTES.md](NOTES.md) explains each part in simple words.

## Test it

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

## Put it on AWS

It needs the AWS CLI and Terraform.

```powershell
aws login
python -m tools.aws check
python -m tools.aws up
python -m tools.demo --aws
python -m tools.aws down
```

`check` changes nothing. `up` creates the backend and `down` removes it. Both show a list and wait for you to type yes.

### One run on real AWS

On 28 December 2026 I ran the same cooling drill with the backend on AWS in Mumbai. The simulator, the gateway and the web page still ran on my laptop. The readings were simulated.

| Measured in this run | Result |
| --- | --- |
| Failure to first warning | 2 minutes 30 seconds (the page rounds this to 3 minutes) |
| Repair to all warnings cleared | 60 seconds |
| Hottest rack printed by the simulator | 27.7 °C, below the 32 °C limit |
| Batches sent (30 minutes of simulated readings) | 60 |
| Batches the backend confirmed as stored | 60 |

The laptop run took 2 minutes to warn and this one took 30 seconds longer. These are two single runs, so they don't show that AWS is slower. The rule checks every 30 seconds and needs two checks in a row, so small changes in the simulated temperatures can move the warning.

![Cooling unit 1 failed, with racks 1, 2, 3 and 5 marked as heating up](docs/6-aws-warning.png)

![Both cooling units running and every rack marked normal, 60 seconds after the repair](docs/7-aws-warnings-cleared.png)

**This was not one continuous run.** The cooling drill finished first. After batch 37, AWS heard nothing for almost 18 hours: its event log shows the hall going offline at 2:21 AM on 28 December and coming back at 8:08 PM, India time. The likely cause is that my laptop went to sleep. When it came back, the simulator quickly caught up on the remaining batches.

Batches 38 and 39 got no "stored" answer at first, so the gateway kept them on disk and sent them again with batch 40. In the end all 60 were stored.

![Simulator output: stored stays at 37 while waiting rises to 2, then stored reaches 40 and waiting returns to 0. The last line says 60 of 60, stored 60, waiting 0](docs/8-aws-all-stored.png)

**Removing it.** After the run, one command removed everything the project had created on AWS. Terraform reported 18 items destroyed.

The Terraform files here create 14 items, not 18, because I later removed four duplicate permissions. That version has only been tested on a pretend AWS. [NOTES.md](NOTES.md) tells the story.

## Later

Items marked "code ready" are written and tested on one computer, and switched off or not shown for now.

- 200 racks in four halls (code ready: set `TWIN_SIZE` to `full`; the page still shows one hall)
- Power and network failure drills (code ready, no buttons yet)
- History for each rack and an incident timeline (code ready, no screens yet)
- Load test (code ready, for one computer only)
- Business planner: cost, revenue and break-even
- Public demo on GitHub Pages with sample data
- Automatic deployment from GitHub without stored keys
- Recovery drill in a second region
- Architecture page and cost estimates for 2,000 and 20,000 racks

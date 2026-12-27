# Notes: what each part does and why

Read this before an interview. Each part has what it does, why we chose it, and a sentence you can say out loud.

## The whole thing in 30 seconds

> "I built a simulated data center with 10 racks. Every rack reports its temperature every 10 seconds. If the cooling fails, my system spots the rising trend and warns before a rack reaches 32 °C. I can trigger the failure from a web page and watch it happen."

If asked whether it is real: no, all readings are simulated. So far it runs on my Windows laptop, not on AWS. In my first cooling drill there, the warning came 2 minutes after the failure, with the hottest racks near 26 °C. After the repair, all warnings cleared in 60 seconds.

**Be careful with "cleared":** it means no rack was heading for 32 °C any more. Racks 1 to 3 were still near 27 °C and took longer to cool back to about 23 °C.

## 1. Simulator (`simulator/model.py`)

**What it does:** pretends to be 10 racks and 2 cooling units. Racks use more power in the afternoon and less at night. When cooling unit 1 fails, racks 1 to 5 slowly heat up.

**Why:** I don't have a real data center, and a simulator lets me cause failures safely.

**Say it:** "Each rack drifts towards a settling temperature. More power or less cooling makes that temperature higher."

## 2. Gateway (`simulator/gateway.py`)

**What it does:** every 30 seconds it packs the readings into one batch, saves it to a small file on disk, then sends it. It marks the batch as done only when the backend answers "stored".

**Why:** if the network drops, nothing is lost. Waiting batches go out later, oldest first.

**Say it:** "It works like an outbox. A message stays in the outbox until I know it arrived."

## 3. Backend (`backend/app.py`)

**What it does:** checks the secret, saves the batch, checks for overheating, and answers "stored".

**Why the same batch can arrive twice safely:** each batch is filed under its hall and time. A second copy lands in the same place, so nothing is counted twice. This is called being *idempotent*.

**Say it:** "I don't try to stop duplicates. I make them harmless."

## 4. Overheating alert (`backend/rules.py`)

**What it does:** draws a straight line through a rack's last three minutes of temperature and works out when that line reaches 32 °C. If that is under 10 minutes away, twice in a row, it warns.

**Example:** a rack at 27 °C rising 0.5 °C a minute has 5 °C to go. 5 ÷ 0.5 = 10 minutes.

**Why 32 °C:** it is the top of the allowable range for class A1 equipment in the ASHRAE guidelines, the industry standard.

**Why a straight line and not AI:** I can explain it, test it, and it needs no training data.

**Its weakness:** real heating slows down over time, so a straight line can warn about racks that never reach 32 °C. I prefer an early warning to a missed one.

## 5. Live page (`web/index.html`)

**What it does:** asks the backend for the latest readings every 5 seconds and redraws the building. It has one button, to fail or repair the cooling.

**Why one plain HTML file:** there is nothing to install or build, and I can explain every line.

**Why symbols as well as colours:** some people cannot tell red from green, so each state also has a symbol and a word.

**Why the button is not instant:** the page tells the backend, and the simulator hears about it when it sends its next batch, up to 30 seconds later. The simulator only makes outgoing calls, so nobody needs to open a port on my computer.

## 6. Secrets (`tools/make_secrets.py`)

**What it does:** makes a random secret for the gateway and a passcode for the page. They stay in the `local` folder, which Git ignores.

**Why the backend only gets a hash:** a hash can check a secret but cannot be turned back into it, so a leaked hash does not let anyone in.

## 7. AWS setup files (`infra`), not used yet

**What they will create:** four main things.

| AWS service | Job | Why this one |
| --- | --- | --- |
| Lambda | Runs the backend code | Only charges while code runs, so there is no server to leave on |
| DynamoDB | Keeps the latest readings and alerts | Charges per read and write, nothing by the hour |
| S3 | Keeps the raw readings | Very cheap storage for files |
| IAM | Decides what each part may do | The page's code cannot touch the raw files at all |

**Why Terraform:** the setup is written down in files, so I can create everything with one command and remove it with one command.

**Why no IoT Core or SQS queue:** the gateway already keeps unsent batches on disk, which is the job a queue would do here. With many real devices, I would add them.

## Words to know

- **Rack:** a tall cabinet full of servers.
- **Serverless:** the cloud company runs the servers, and I pay per use.
- **Idempotent:** doing it twice gives the same result as doing it once.
- **Least privilege:** each part gets only the permissions it needs.
- **PUE:** total power used by the building divided by power used by the computers. Lower is better, and 1.0 is perfect.

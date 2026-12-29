"""Puts the backend on AWS, checks it, and removes it.

    python -m tools.aws check     shows your plan and credit; changes nothing
    python -m tools.aws up        creates the backend, after you type yes
    python -m tools.aws down      removes everything again, after you type yes

Sign in first with:  aws login
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from tools.make_secrets import LOCAL, load_secrets

REGION = "ap-south-1"
INFRA = Path(__file__).resolve().parent.parent / "infra"
ADDRESSES = LOCAL / "aws.json"


def program(name):
    path = shutil.which(name)
    if not path:
        sys.exit(f"{name} is not installed, or this window was open before you installed it. "
                 "Open a new PowerShell window and try again.")
    return path


def aws(*words, region=REGION):
    """Run one AWS command and return its answer, or None if it was refused."""
    done = subprocess.run([program("aws"), *words, "--region", region, "--output", "json"],
                          capture_output=True, text=True)
    return json.loads(done.stdout or "{}") if done.returncode == 0 else None


def who():
    me = aws("sts", "get-caller-identity")
    if not me:
        sys.exit("You are not signed in to AWS. Run:  aws login")
    return me


def check():
    me = who()
    kind = "root user" if me["Arn"].endswith(":root") else me["Arn"].split(":")[-1].split("/")[0]
    print(f"Signed in as: {kind}, account ending {me['Account'][-4:]}")
    plan = aws("freetier", "get-account-plan-state", region="us-east-1")
    if plan:
        credit = plan.get("accountPlanRemainingCredits", {})
        print(f"Plan:         {plan.get('accountPlanType')} ({plan.get('accountPlanStatus')})")
        print(f"Credit left:  {credit.get('amount')} {credit.get('unit')}")
        print(f"Plan ends:    {str(plan.get('accountPlanExpirationDate', 'not given'))[:10]}")
    else:
        print("Plan:         could not be read. Look at the Billing home page instead.")
    limits = aws("lambda", "get-account-settings")
    if limits:
        print(f"Lambda limit: {limits['AccountLimit']['ConcurrentExecutions']} at once in Mumbai")
    print("Nothing was changed.")


def terraform(*words):
    """Run Terraform with the short-lived credentials from aws login. No key is saved."""
    keys = aws("configure", "export-credentials", "--format", "process")
    if not keys:
        sys.exit("Could not get temporary credentials. Run:  aws login")
    environment = dict(os.environ, AWS_ACCESS_KEY_ID=keys["AccessKeyId"], AWS_REGION=REGION,
                       AWS_SECRET_ACCESS_KEY=keys["SecretAccessKey"])
    environment.pop("AWS_SESSION_TOKEN", None)
    environment.pop("AWS_PROFILE", None)
    if keys.get("SessionToken"):
        environment["AWS_SESSION_TOKEN"] = keys["SessionToken"]
    capture = words[0] == "output"
    done = subprocess.run([program("terraform"), f"-chdir={INFRA}", *words], env=environment,
                          capture_output=capture, text=True)
    if done.returncode:
        sys.exit("Terraform stopped before finishing. Read the message above.")
    return done.stdout


def up():
    who()
    load_secrets()
    hashes = f"-var-file={LOCAL / 'hashes.tfvars.json'}"
    terraform("init", "-input=false")
    terraform("apply", hashes)                 # shows the list, then waits for you to type yes
    outputs = json.loads(terraform("output", "-json"))
    ADDRESSES.write_text(json.dumps({name: value["value"].rstrip("/") for name, value in outputs.items()}))
    print("\nThe backend is on AWS. Now run:  python -m tools.demo --aws")


def down():
    who()
    load_secrets()
    terraform("init", "-input=false")
    terraform("destroy", f"-var-file={LOCAL / 'hashes.tfvars.json'}")
    ADDRESSES.unlink(missing_ok=True)
    print("\nEverything this project created on AWS has been removed.")


if __name__ == "__main__":
    jobs = {"check": check, "up": up, "down": down}
    if len(sys.argv) != 2 or sys.argv[1] not in jobs:
        sys.exit(__doc__)
    jobs[sys.argv[1]]()

"""One gateway per hall. It never forgets a batch until the backend says "stored"."""
import json
import sqlite3
import urllib.error
import urllib.request

KEEP_SECONDS = 24 * 3600     # stored batches are kept a day, for the recovery drill


def http_sender(url, hall, secret):
    """Returns a function that sends one batch and gives back (status, answer)."""
    def send(body):
        request = urllib.request.Request(url, data=body.encode(), method="POST", headers={
            "content-type": "application/json", "x-hall": hall, "x-secret": secret})
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                return answer.status, json.loads(answer.read())
        except urllib.error.HTTPError as error:
            return error.code, {}
        except (OSError, ValueError):
            return 0, {}           # no network, or no usable answer
    return send


class Gateway:
    def __init__(self, hall, send, database):
        self.hall = hall
        self.send = send
        self.offline_until = 0
        self.db = sqlite3.connect(database)
        self.db.execute("CREATE TABLE IF NOT EXISTS outbox "
                        "(hall TEXT, window INTEGER, body TEXT, state TEXT, PRIMARY KEY (hall, window))")

    def save(self, window, readings, last=False):
        """Write to disk first. Only then may we try to send."""
        body = {"hall": self.hall, "window": window, "readings": readings, "last": last}
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO outbox VALUES (?, ?, ?, 'waiting')",
                            (self.hall, window, json.dumps(body)))
            self.db.execute("DELETE FROM outbox WHERE hall = ? AND state = 'stored' AND window < ?",
                            (self.hall, window - KEEP_SECONDS))

    def count(self, state):
        return self.db.execute("SELECT COUNT(*) FROM outbox WHERE hall = ? AND state = ?",
                               (self.hall, state)).fetchone()[0]

    def mark(self, window, state):
        with self.db:
            self.db.execute("UPDATE outbox SET state = ? WHERE hall = ? AND window = ?", (state, self.hall, window))

    def send_waiting(self, now):
        """Send everything waiting, oldest first. Returns drill commands."""
        commands = []
        waiting = self.db.execute("SELECT window, body FROM outbox WHERE hall = ? AND state = 'waiting' "
                                  "ORDER BY window", (self.hall,)).fetchall()
        for position, (window, body) in enumerate(waiting):
            if now < self.offline_until:
                break                                   # the network drill has cut the cable
            message = dict(json.loads(body), waiting=len(waiting) - position - 1)
            status, answer = self.send(json.dumps(message))
            if status == 200 and answer.get("stored"):
                self.mark(window, "stored")
                for command in answer.get("commands", []):
                    if command["kind"] == "network":
                        self.offline_until = now + command["seconds"]
                    commands.append(command)
            elif status in (400, 413):
                self.mark(window, "refused")            # broken data: set aside, do not block the rest
            else:
                break                                   # try again next time, in the same order
        return commands

import subprocess
import sys

# Path to your replica.py
replica_script = "replica.py"

# Run replica.py as a subprocess
# Use stdout=subprocess.PIPE to capture output
process = subprocess.Popen(
    [sys.executable, replica_script],
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True
)

# Read lines from stdout
try:
    while True:
        line = process.stdout.readline()
        if not line:
            break
        print(line.strip())
except KeyboardInterrupt:
    process.terminate()

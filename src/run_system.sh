#!/bin/bash

# Script to run the distributed shopping lists system
# Usage: ./run_system.sh [number_of_ring_nodes]
# Example: ./run_system.sh 3  (runs server_teste.py, 3 ring_nodes and 2 UI_teste.py)

# Number of ring nodes (default: 3)
NUM_NODES=${1:-3}

echo "=========================================="
echo "  Distributed Shopping Lists System"
echo "=========================================="
echo ""
echo "Starting with $NUM_NODES ring nodes..."
echo ""

# Save base directory
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
SERVER_DIR="$BASE_DIR/server"
CLIENT_DIR="$BASE_DIR/client"

# Array to store process PIDs
declare -a PIDS

# Function to cleanup processes on exit
cleanup() {
    echo ""
    echo "Terminating processes..."
    for pid in "${PIDS[@]}"; do
        if kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null
        fi
    done
    echo "All processes terminated."
    exit 0
}

# Capture Ctrl+C and other signals
trap cleanup SIGINT SIGTERM

# Create bin directory if it doesn't exist and change to it
mkdir -p "$BASE_DIR/bin"
cd "$BASE_DIR/bin"

# 1. Run server_teste.py
echo "[1/$(($NUM_NODES + 3))] Starting server_teste.py..."
python3 ../server/server_teste.py &
PIDS+=($!)
sleep 1

# 2. Run ring_nodes
for i in $(seq 1 $NUM_NODES); do
    echo "[$(($i + 1))/$(($NUM_NODES + 3))] Starting ring_node.py (node $i)..."
    python3 ../server/ring_node.py $i &
    PIDS+=($!)
    sleep 0.5
done

# Wait a bit for nodes to initialize
sleep 2

# 3. Run first UI_teste.py
echo "[$(($NUM_NODES + 2))/$(($NUM_NODES + 3))] Starting UI_teste.py (instance 1)..."
python3 ../client/UI_teste.py &
PIDS+=($!)

sleep 2

# 4. Run second UI_teste.py
echo "[$(($NUM_NODES + 3))/$(($NUM_NODES + 3))] Starting UI_teste.py (instance 2)..."
python3 ../client/UI_teste.py &
PIDS+=($!)

sleep 2
echo ""
echo "=========================================="
echo "  System started successfully!"
echo "=========================================="
echo ""
echo "Running processes:"
echo "  - server_teste.py (PID: ${PIDS[0]})"
for i in $(seq 1 $NUM_NODES); do
    echo "  - ring_node.py $i (PID: ${PIDS[$i]})"
done
echo "  - UI_teste.py instance 1 (PID: ${PIDS[-2]})"
echo "  - UI_teste.py instance 2 (PID: ${PIDS[-1]})"
echo ""
echo "Press Ctrl+C to terminate all processes."
echo ""

# Wait until user terminates
wait

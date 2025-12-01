import zmq
import json
import time
import sys
import threading

data_file_path = 'server_shopping_lists'

def load_data(replica_num):
    try:
        with open(f"{data_file_path}{replica_num}.json", 'r') as f:
            return json.load(f) or {}
    except (FileNotFoundError, ValueError):
        return {}

def save_data(data, replica_num):
    with open(f"{data_file_path}{replica_num}.json", 'w') as file:
        json.dump(data, file, indent=4) 

def merge_list(data, list_id, remote_state):  
    #case last list takes precedence (for now)
    #here we would use crdt to merge changes
    
    data[list_id] = remote_state
    return remote_state, True

def merge_data(message, data, replica_num):
    request = json.loads(message).get("list", "none")
    
    list_id = request['id']
    remote_state = request['state']
    merged_state, has_changes = merge_list(data, list_id, remote_state)
            
    if has_changes:
        save_data(data, replica_num)
    
    return data

def run_sub_socket(replica, context):
    socket = context.socket(zmq.SUB)
    socket.connect("tcp://localhost:5556")

    socket.setsockopt_string(zmq.SUBSCRIBE, f"{replica}")
    print("SUB server listening on port 5556")
    
    return socket

def run_rep_sock(replica, context):
    socket = context.socket(zmq.REP)
    sock_port = 5557 + replica
    socket.bind(f"tcp://*:{sock_port}")
    print(f"REP server listening on port {sock_port}")
    return socket

def send_current_lists(request, replica_num):
    request = json.loads(request)
    subscribed = request.get('subscribed_lists', [])
    
    all_lists = load_data(replica_num) #se calhar passar só a variável data
    response = {
        'lists': [
            {'id': list_id, 'state': state}
            for list_id, state in all_lists.items()
            if list_id in subscribed
        ],
        'timestamp': time.time()
    }
    return response

def run_replica(replica_num, context):
    print(f"Running replica {replica_num}")
    
    sub_socket = run_sub_socket(replica_num, context)
    rep_socket = run_rep_sock(replica_num, context)
    
    poller = zmq.Poller()
    poller.register(sub_socket, zmq.POLLIN)
    poller.register(rep_socket, zmq.POLLIN)
    
    data = load_data(replica_num)
    
    while True:
        events = dict(poller.poll(timeout=1000))
            
        if sub_socket in events:
            msg = sub_socket.recv_string()
            _, payload = msg.split(" ", 1)
            
            print(payload)
            
            data = merge_data(payload, data, replica_num)
                
        if rep_socket in events:
            request = rep_socket.recv_string()
            response = send_current_lists(request, replica_num)
            rep_socket.send_string(json.dumps(response))


def get_replica_number():
    context = zmq.Context()
    socket = context.socket(zmq.REQ)
    socket.connect("tcp://localhost:5557")

    #request replica number from central server
    num_request = {'method': 'connect'}
    socket.send_string(json.dumps(num_request))
    response = json.loads(socket.recv_string())

    replica_num = response.get('replica_number')
    print(f"Assigned replica number: {replica_num}")

    return replica_num

#uses PUSH and PULL approach
def run_ping_socket(context):
    socket = context.socket(zmq.PUSH)
    socket.connect("tcp://localhost:6000")
    print("PING socket listening on port 6000")
    return socket


def start_ping(replica_num, context, ping_interval=1):
    ping_socket = run_ping_socket(context)
    
    def ping_loop():
        while True:
            ping_message = {
                'replica_number': replica_num,
                'timestamp': time.time()
            }
            ping_socket.send_string(json.dumps(ping_message))
            time.sleep(ping_interval)
            print(f"Sent ping from replica {replica_num}")

    ping_thread = threading.Thread(target=ping_loop, daemon=True)
    ping_thread.start()

if __name__ == "__main__":
    replica_num = get_replica_number()
    
    context = zmq.Context()
    start_ping(replica_num, context, 1)
    run_replica(replica_num, context)


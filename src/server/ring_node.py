import zmq
import json
import time
import sys
import os
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.abspath(os.path.join(_HERE, ".."))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from crdt.shoppinglist import ShoppingListCRDT

data_file_path = 'server_shopping_lists'

def load_data(node_num):
    try:
        with open(f"{data_file_path}{node_num}.json", 'r') as f:
            lists = {}
            
            for id, lst in json.load(f).items():
                lists[id] = ShoppingListCRDT(node_num).from_server_json(lst,  node_num)
                
            print(f"current lists: {lists}")

            return lists
    except (FileNotFoundError, ValueError):
        return {}

def save_data(data, node_num):
    with open(f"{data_file_path}{node_num}.json", 'w') as file:
        to_write = {}
        
        for id, lst in data.items():
            to_write[id] = lst.to_server_json()
            
        json.dump(to_write, file, indent=4) 

def merge_list(data, list_id, remote_state, node_num):  
    #case last list takes precedence (for now)
    #here we would use crdt to merge changes
    remote_crdt = ShoppingListCRDT(node_num).from_server_json(remote_state,  node_num)
    
    if(list_id in data):
        data[list_id].merge_state(remote_crdt.get_state())
    else:
        data[list_id] = remote_crdt
        
    return remote_state, True

def merge_data(message, data, node_num):
    request = json.loads(message).get("list", "none")
    
    list_id = request['id']
    remote_state = request['state']
    merged_state, has_changes = merge_list(data, list_id, remote_state, node_num)
            
    if has_changes:
        save_data(data, node_num)
    
    return data

def run_sub_socket(node, context):
    socket = context.socket(zmq.SUB)
    socket.connect("tcp://localhost:5556")

    socket.setsockopt_string(zmq.SUBSCRIBE, f"{node}")
    print("SUB server listening on port 5556")
    
    return socket

def run_rep_sock(node, context):
    socket = context.socket(zmq.REP)
    sock_port = 5557 + node
    socket.bind(f"tcp://*:{sock_port}")
    print(f"REP server listening on port {sock_port}")
    return socket

def send_current_lists(data ,request):
    request = json.loads(request)
    subscribed = request.get('subscribed_lists', [])
    
    response = {
        'lists': [
            {'id': list_id, 'state': state.to_server_json()}
            for list_id, state in data.items()
            if list_id in subscribed
        ],
        'timestamp': time.time()
    }
    return response

def run_node(node_num, context):
    print(f"Running node {node_num}")
    
    sub_socket = run_sub_socket(node_num, context)
    rep_socket = run_rep_sock(node_num, context)
    
    poller = zmq.Poller()
    poller.register(sub_socket, zmq.POLLIN)
    poller.register(rep_socket, zmq.POLLIN)
    
    data = load_data(node_num)
    
    while True:
        events = dict(poller.poll(timeout=1000))
            
        if sub_socket in events:
            msg = sub_socket.recv_string()
            _, payload = msg.split(" ", 1)
            
            print(payload)
            
            data = merge_data(payload, data, node_num)
                
        if rep_socket in events:
            request = rep_socket.recv_string()
            response = send_current_lists(data, request)
            rep_socket.send_string(json.dumps(response))


def get_node_number():
    context = zmq.Context()
    socket = context.socket(zmq.REQ)
    socket.connect("tcp://localhost:5557")

    #request node number from central server
    num_request = {'method': 'connect'}
    socket.send_string(json.dumps(num_request))
    response = json.loads(socket.recv_string())

    node_num = response.get('node_number')
    print(f"Assigned node number: {node_num}")

    return node_num

#uses PUSH and PULL approach
def run_ping_socket(context):
    socket = context.socket(zmq.PUSH)
    socket.connect("tcp://localhost:5555")
    print("PING socket listening on port 5555")
    return socket

def start_ping(node_num, context, ping_interval=1):
    ping_socket = run_ping_socket(context)
    
    def ping_loop():
        while True:
            ping_message = {
                'node_number': node_num,
                'timestamp': time.time()
            }
            ping_socket.send_string(json.dumps(ping_message))
            time.sleep(ping_interval)
            print(f"Sent ping from node {node_num}")

    ping_thread = threading.Thread(target=ping_loop, daemon=True)
    ping_thread.start()

if __name__ == "__main__":
    node_num = get_node_number()
    
    context = zmq.Context()
    start_ping(node_num, context, 1)
    run_node(node_num, context)


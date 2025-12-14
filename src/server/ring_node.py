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

def load_data(node_num, current_lists):
    try:
        with open(f"{data_file_path}.json", 'r') as f:
            lists = {}
            
            for id, lst in json.load(f).items():
                lists[id] = ShoppingListCRDT(node_num).from_server_json(lst,  node_num)
                if(id in current_lists.keys()):
                    lists[id].merge_state(current_lists[id])
                
            #print(f"current lists: {lists}")

            return lists
    except (FileNotFoundError, ValueError):
        return {}

def save_data(data):
    with open(f"{data_file_path}.json", 'w') as file:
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
        
    return data[list_id], True

def merge_data(message, data, node_num, socket, save=True):
    message_dict = json.loads(message)
    
    if(not save and message_dict.get("sender", "none") == node_num):
        return data
    
    request = message_dict.get("list", "none")
    
    list_id = request['id']
    remote_state = request['state']
    merged_crdt, has_changes = merge_list(data, list_id, remote_state, node_num)
            
    if has_changes and save:
        save_data(data)
        num_request = {'method': 'broadcast', 'sender' : node_num, 'list' : {'id' : list_id, 'state' : merged_crdt.to_server_json()}}
        socket.send_string(json.dumps(num_request))
        print("sent")

    return data

def run_sub_socket(node, context):
    socket = context.socket(zmq.SUB)
    socket.connect("tcp://localhost:5556")

    socket.setsockopt_string(zmq.SUBSCRIBE, f"{node}")
    socket.setsockopt_string(zmq.SUBSCRIBE, "update")
    print("SUB server listening on port 5556")
    
    return socket

def run_rep_sock(node, context):
    socket = context.socket(zmq.REP)
    sock_port = 5557 + node + 1
    socket.connect(f"tcp://localhost:{sock_port}")

    socket.setsockopt(zmq.RCVTIMEO, 2000)
    socket.setsockopt(zmq.LINGER, 0)
    print(f"REP server listening on port {sock_port}")

    return socket

def send_current_lists(data, request, connect_time):
    request = json.loads(request)
    if(request.get("disconnect", -1) == connect_time):
        return -1
    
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

def run_node(node_num, context, connect_time, dealer_socket):
    print(f"Running node {node_num}")
    
    sub_socket = run_sub_socket(node_num, context)
    rep_socket = run_rep_sock(node_num, context)
    
    poller = zmq.Poller()
    poller.register(sub_socket, zmq.POLLIN)
    poller.register(rep_socket, zmq.POLLIN)
    
    loop = True
    data = load_data(node_num, {})
    
    while loop:
        events = dict(poller.poll(timeout=1000))

        if sub_socket in events:
            msg = sub_socket.recv_string()
            header, payload = msg.split(" ", 1)
            
            print(payload)
            
            if(header == "update"):
                print(f"received update: {payload}")
                data = merge_data(payload, data, node_num, dealer_socket, False)
            else:
                data = merge_data(payload, data, node_num, dealer_socket, True)
                
        if rep_socket in events:
            request = rep_socket.recv_string()
            response = send_current_lists(data, request, connect_time)
            if(response == -1):
                loop = False
                continue
            rep_socket.send_string(json.dumps(response))


def get_node_number(socket, context):
    current_time = time.time()

    #request node number from central server
    num_request = {'method': 'connect', 'time' : current_time}
    socket.send_string(json.dumps(num_request))

    try:
        response = json.loads(socket.recv_string())
    except zmq.Again:
        print("Failed to get node number from central server.")
        return None, current_time, socket
    
    if 'error' in response:
        print("Error from central server:", response['error'])
        return None, current_time, socket

    node_num = response.get('node_number')
    print(f"Assigned node number: {node_num}")
    
    socket.close()
    
    socket = context.socket(zmq.DEALER)
    socket.setsockopt(zmq.IDENTITY, str(node_num).encode())
    socket.setsockopt(zmq.RCVTIMEO, 2000)
    socket.setsockopt(zmq.LINGER, 0)
    socket.connect("tcp://localhost:5554")

    return node_num, current_time, socket

#uses PUSH and PULL approach
def run_ping_socket(context):
    socket = context.socket(zmq.PUSH)
    socket.connect("tcp://localhost:5555")
    print("PING socket listening on port 5555")
    return socket

def start_ping(node_num, context, connect_time, ping_interval=5):
    ping_socket = run_ping_socket(context)
    
    def ping_loop():
        while True:
            ping_message = {
                'node_number': node_num,
                'timestamp': time.time(),
                'connect_time': connect_time
            }
            ping_socket.send_string(json.dumps(ping_message))
            time.sleep(ping_interval)

    ping_thread = threading.Thread(target=ping_loop, daemon=True)
    ping_thread.start()

if __name__ == "__main__":
    context = zmq.Context() #temporary socket -> unknown id
    dealer_socket = context.socket(zmq.DEALER)
    dealer_socket.setsockopt(zmq.RCVTIMEO, 2000)
    dealer_socket.setsockopt(zmq.LINGER, 0)
    dealer_socket.connect("tcp://localhost:5554")
    
    node_num, connect_time, dealer_socket = get_node_number(dealer_socket, context)

    if node_num is None:
        print("Node initialization failed. Exiting.")
        sys.exit(1)
    
    context = zmq.Context()
    start_ping(node_num, context, connect_time, 1)
    run_node(node_num, context, connect_time, dealer_socket)


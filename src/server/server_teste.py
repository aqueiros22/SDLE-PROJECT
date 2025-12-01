import zmq
import json
import os
import time
import multiprocessing as mp

data_file_path = 'server_shopping_lists'

def run_rep_sock(node, context):
    socket = context.socket(zmq.REP)
    sock_port = 5557 + node
    socket.bind(f"tcp://*:{sock_port}")
    return socket
        
def run_ping_socket(context):
    socket = context.socket(zmq.PULL)
    socket.bind("tcp://*:5555")
    print("PING socket listening on port 5555")
    return socket
            
def hash_func(id, current_nodes):
    return list(current_nodes)[(sum(ord(c) for c in id) % len(current_nodes))]

def get_node_req(node, context):
    socket = context.socket(zmq.REQ)
    sock_port = 5557 + node
    socket.connect(f"tcp://localhost:{sock_port}")
    return socket

#adds hash and reroutes to corresponding node
#further improvement would be sendng to highest preference available node
def node_push(message, socket, current_nodes):
    request = message.get("list", "none")  
    
    print(request)
    
    id_ = request["id"]
    
    socket.send_string(f"{hash_func(id_, current_nodes)} " + json.dumps(message))
    
def node_get(message, context, current_nodes):
    lists_by_hash = {}
    to_ret = []
    
    for name in message.get('subscribed_lists', []):
        h = hash_func(name, current_nodes)
        lists_by_hash.setdefault(h, []).append(name)
        
    print(lists_by_hash)
        
    for key, names in lists_by_hash.items():
        socket = get_node_req(key, context)
        
        socket.send_string(json.dumps({"subscribed_lists" : names}))
        response = socket.recv_string()
        
        response = json.loads(response)

        to_ret += response.get('lists', [])
     
    return to_ret
        
#central server deals with hashing and routing of requests to appropriate thread
def run_central_server(stop_event):
    context = zmq.Context()
    pub_socket = context.socket(zmq.PUB)
    pub_socket.bind("tcp://*:5556")
    
    rep_socket = run_rep_sock(0, context)

    ping_socket = run_ping_socket(context)
    
    poller = zmq.Poller()
    poller.register(rep_socket, zmq.POLLIN)
    poller.register(ping_socket, zmq.POLLIN)

    current_nodes = set()  #preciso mudar qnd para de haver nodes fixas
    next_node_num = 1

    re_usable_node_nums = []

    ping_dict = {}

    while not stop_event.is_set():
        events = dict(poller.poll(timeout=1000))

        if ping_socket in events:
            ping_message = ping_socket.recv_string()
            ping = json.loads(ping_message)

            node_num = ping['node_number']
            timestamp = ping['timestamp']
            ping_dict[node_num] = timestamp

            #print(f"Received ping: {ping_message}")
            
        if rep_socket in events:
            message = rep_socket.recv_string()
            message = json.loads(message)
            method = message.get('method', "none") 
            
            print(f"received req, method:{method}")
            
            if method == "none":
                continue
            elif method == "push":
                node_push(message, pub_socket, current_nodes)
                rep_socket.send_string(json.dumps({"status": "ok"}))
            elif method == "get":
                lists = node_get(message, context, current_nodes)
                rep_socket.send_string(json.dumps({"lists" : lists}))
            elif method == "connect":
                if re_usable_node_nums:
                    node_num = re_usable_node_nums.pop(0)
                else:
                    node_num = next_node_num
                    next_node_num += 1
                current_nodes.add(node_num)
                node_num_response = {"node_number": node_num}
                rep_socket.send_string(json.dumps(node_num_response))

        current_time = time.time()
        dead_nodes = []

        for node, timestamp in ping_dict.items():
            if current_time - timestamp > 3:
                dead_nodes.append(node)
        
        for dead_node in dead_nodes:
            print(f"Node {dead_node} is considered dead.")
            current_nodes.discard(dead_node)
            del ping_dict[dead_node]
            re_usable_node_nums.append(dead_node)

if __name__ == "__main__":
    mp.set_start_method('spawn', force=True)

    print("Shopping List Server\n")

    processes = []
    stop_event = mp.Event()
    
    run_central_server(stop_event)
    processes[0].start()
            
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("Stopping server...")

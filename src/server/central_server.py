import zmq
import json
import os
import time
import random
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

def run_router_socket(context):
    socket = context.socket(zmq.ROUTER)
    socket.bind("tcp://*:5554")
    return socket
            
def hash_func(id, max_nodes):
    hash_num = sum(ord(c) for c in id) % max_nodes      
    return hash_num

def get_closest_node(hash, nodes):
    higher_nodes = sorted(x for x in nodes.keys() if x >= hash)
    
    if(len(higher_nodes) == 0):
        higher_nodes = sorted(nodes)
    
    return higher_nodes[0]
    
#falta fazer time_check para ver se node que retorna fica live ou é rejeitado
def assign_node_id(context, current_nodes, router_socket, requester_id, max_nodes):

    if(len(current_nodes) >= max_nodes):
        router_socket.send_multipart([requester_id, json.dumps({"error": "ring_full"}).encode()])
        return current_nodes, None

    node_num = random.randint(0, max_nodes - 1)

    attempts = 0
    while(node_num in current_nodes.keys()):
        #when ring is full switch assign approach
        if(attempts > 10):
            node_num += 1
        else:
            node_num += random.randint(5, 10)
        
        if(node_num >= max_nodes):
            node_num = 0
        
        attempts += 1

    socket = create_node_req(node_num, context)
    current_nodes[node_num] = socket

    router_socket.send_multipart([requester_id, json.dumps({"node_number": node_num}).encode()])
        
    return current_nodes, node_num

def create_node_req(node, context):
    socket = context.socket(zmq.REQ)
    sock_port = 5557 + node + 1
    socket.bind(f"tcp://localhost:{sock_port}")

    #set recv timeout to avoid hanging, and drop messages on close
    socket.setsockopt(zmq.RCVTIMEO, 2000)
    socket.setsockopt(zmq.LINGER, 0)

    return socket

#adds hash and reroutes to corresponding node
#further improvement would be sendng to highest preference available node
def node_push(message, socket, current_nodes, max_nodes):
    request = message.get("list", "none")  
    
    print(request)
    
    id_ = request["id"]
    closest_node = get_closest_node(hash_func(id_, max_nodes), current_nodes)
    
    #change so it hashes, then finds the closest node clockwise to the hash
    socket.send_string(f"{closest_node} " + json.dumps(message))
    
#fix server hanging if recv_string doesnt receive anything
def node_get(message, current_nodes, max_nodes):
    lists_by_hash = {}
    to_ret = []
    
    for name in message.get('subscribed_lists', []):
        h = get_closest_node(hash_func(name, max_nodes), current_nodes)
        lists_by_hash.setdefault(h, []).append(name)
        
    print(lists_by_hash)
        
    for key, names in lists_by_hash.items():
        socket = current_nodes[key]

        try:
            socket.send_string(json.dumps({"subscribed_lists" : names}))
        except Exception as e:
            print(f"Error sending to node {key}: {e}")
            continue

        try:
            response = socket.recv_string()
        except zmq.Again:
            print(f"Timeout receiving from node {key}")
            continue
        except Exception as e:
            print(f"Error receiving from node {key}: {e}")
            continue
    
        try:
            response = json.loads(response)
        except ValueError as e:
            print(f"Error decoding JSON from node {key}: {e}")
            continue

        to_ret += response.get('lists', [])
     
    return to_ret

def deal_with_ping(context, current_nodes, ping_dict, connect_time_dict, node_num, timestamp, connect_time):
    #node was replaced by newer node
    if(node_num in connect_time_dict and connect_time_dict[node_num] != connect_time):
        socket = current_nodes[node_num]
        socket.send_string(json.dumps({"disconnect" : connect_time}))
    else:
        ping_dict[node_num] = timestamp
        connect_time_dict[node_num] = connect_time
        if(node_num not in current_nodes):
            current_nodes[node_num] = create_node_req(node_num, context)
            
    return ping_dict, current_nodes, connect_time_dict
        
#central server deals with hashing and routing of requests to appropriate thread
def run_central_server(stop_event, max_nodes):
    context = zmq.Context()
    pub_socket = context.socket(zmq.PUB)
    pub_socket.bind("tcp://*:5556")
    
    rep_socket = run_rep_sock(0, context)

    ping_socket = run_ping_socket(context)
    
    router_socket = run_router_socket(context)
    
    poller = zmq.Poller()
    poller.register(rep_socket, zmq.POLLIN)
    poller.register(ping_socket, zmq.POLLIN)
    poller.register(router_socket, zmq.POLLIN)

    current_nodes = {}
    ping_dict = {}
    connect_time_dict = {} #dict used to resolve conflicts between dead node and replacing node

    while not stop_event.is_set():
        events = dict(poller.poll(timeout=1000))

        if ping_socket in events:
            ping_message = ping_socket.recv_string()
            ping = json.loads(ping_message)

            node_num = ping['node_number']
            timestamp = ping['timestamp']
            connect_time = ping['connect_time']
            
            ping_dict, current_nodes, connect_time_dict = deal_with_ping(context, current_nodes, ping_dict, connect_time_dict, node_num, timestamp, connect_time)

        dead_nodes = []
        current_time = time.time()

        for node, timestamp in ping_dict.items():
            if current_time - timestamp > 3:
                dead_nodes.append(node)
                print(f"Node {node} is considered dead.")

                current_nodes[node].close()
                del current_nodes[node]
                
                if(node in connect_time_dict):
                    connect_time_dict[node] = -1

        for node in dead_nodes:
            del ping_dict[node]

        if router_socket in events:
            frames = router_socket.recv_multipart()
            
            message = json.loads(frames[1])
            method = message.get('method', "none") 
            
            print(f"received request, method: {method}")
            
            if method == "connect":
                connect_time = message.get('time', -1) 
                current_nodes, new_id = assign_node_id(context, current_nodes, router_socket, frames[0], max_nodes)
                connect_time_dict[new_id] = connect_time
                print(f"Connection at {connect_time}, assigned node {new_id}")
            
            elif method == "broadcast":
                print(f"broadcast: {message}")
                pub_socket.send_string("update " + json.dumps(message))
            
            #print(f"Received ping: {ping_message}")
            
        if rep_socket in events:
            message = rep_socket.recv_string()
            message = json.loads(message)
            method = message.get('method', "none") 
            
            print(f"received req, method:{method}")
            
            if method == "none":
                continue
            elif method == "push":
                node_push(message, pub_socket, current_nodes, max_nodes)
                rep_socket.send_string(json.dumps({"status": "ok"}))
                
            elif method == "get":
                lists = node_get(message, current_nodes, max_nodes)
                rep_socket.send_string(json.dumps({"lists" : lists}))

if __name__ == "__main__":
    mp.set_start_method('spawn', force=True)

    print("Shopping List Server\n")

    processes = []
    stop_event = mp.Event()
    
    max_nodes = 256
    
    run_central_server(stop_event, max_nodes)
    processes[0].start()
            
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("Stopping server...")

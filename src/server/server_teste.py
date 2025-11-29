import zmq
import json
import os
import time
import multiprocessing as mp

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
    return socket

def run_ping_socket(context):
    socket = context.socket(zmq.PULL)
    socket.bind("tcp://*:6000")
    print("PING socket listening on port 6000")
    return socket

def merge_data(message, data, replica_num):
    request = json.loads(message).get("list", "none")
    
    list_id = request['id']
    remote_state = request['state']
    merged_state, has_changes = merge_list(data, list_id, remote_state)
            
    if has_changes:
        save_data(data, replica_num)
    
    return data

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

def run_replica(replica_num, stop_event_replica):
    context = zmq.Context()
    print(f"Running replica {replica_num}")
    
    sub_socket = run_sub_socket(replica_num, context)
    rep_socket = run_rep_sock(replica_num, context)
    
    poller = zmq.Poller()
    poller.register(sub_socket, zmq.POLLIN)
    poller.register(rep_socket, zmq.POLLIN)
    
    data = load_data(replica_num)
    
    while not stop_event_replica.is_set():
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
        
            
def hash_func(id, num_replicas):
    return (sum(ord(c) for c in id) % num_replicas) + 1

def get_replica_req(replica, context):
    socket = context.socket(zmq.REQ)
    sock_port = 5557 + replica
    socket.connect(f"tcp://localhost:{sock_port}")
    return socket

#adds hash and reroutes to corresponding replca
#further improvement would be sendng to highest preference available replica
def replica_push(message, socket, num_replicas):
    request = message.get("list", "none")  
    
    print(request)
    
    id_ = request["id"]
    
    socket.send_string(f"{hash_func(id_, num_replicas)} " + json.dumps(message))
    
def replica_get(message, context, num_replicas):
    lists_by_hash = {}
    to_ret = []
    
    for name in message.get('subscribed_lists', []):
        h = hash_func(name, num_replicas)
        lists_by_hash.setdefault(h, []).append(name)
        
    print(lists_by_hash)
        
    for key, names in lists_by_hash.items():
        socket = get_replica_req(key, context)
        
        socket.send_string(json.dumps({"subscribed_lists" : names}))
        response = socket.recv_string()
        
        response = json.loads(response)

        to_ret += response.get('lists', [])
     
    return to_ret
        
#central server deals with hashing and routing of requests to appropriate thread
def run_central_server(num_replicas, stop_event):
    context = zmq.Context()
    pub_socket = context.socket(zmq.PUB)
    pub_socket.bind("tcp://*:5556")
    
    rep_socket = run_rep_sock(0, context)

    ping_socket = run_ping_socket(context)
    
    poller = zmq.Poller()
    poller.register(rep_socket, zmq.POLLIN)
    poller.register(ping_socket, zmq.POLLIN)

    current_replicas = set(range(1, num_replicas + 1))  #preciso mudar qnd para de haver replicas fixas
    next_replica_num = num_replicas + 1

    re_usable_replica_nums = []

    ping_dict = {}

    while not stop_event.is_set():
        events = dict(poller.poll(timeout=1000))

        if ping_socket in events:
            ping_message = ping_socket.recv_string()
            ping = json.loads(ping_message)

            replica_num = ping['replica_number']
            timestamp = ping['timestamp']
            ping_dict[replica_num] = timestamp

            print(f"Received ping: {ping_message}")
            
        if rep_socket in events:
            message = rep_socket.recv_string()
            message = json.loads(message)
            method = message.get('method', "none") #either push or get
            
            print(f"received req, method:{method}")
            
            if method == "none":
                continue
            elif method == "push":
                replica_push(message, pub_socket, num_replicas)
                rep_socket.send_string(json.dumps({"status": "ok"}))
            elif method == "get":
                lists = replica_get(message, context, num_replicas)
                rep_socket.send_string(json.dumps({"lists" : lists}))
            elif method == "connect":
                if re_usable_replica_nums:
                    replica_num = re_usable_replica_nums.pop(0)
                else:
                    replica_num = next_replica_num
                    next_replica_num += 1
                current_replicas.add(replica_num)
                replica_num_response = {"replica_number": replica_num}
                rep_socket.send_string(json.dumps(replica_num_response))

        current_time = time.time()
        dead_replicas = []

        for replica, timestamp in ping_dict.items():
            if current_time - timestamp > 3:
                dead_replicas.append(replica)
        
        for dead_replica in dead_replicas:
            print(f"Replica {dead_replica} is considered dead.")
            current_replicas.discard(dead_replica)
            del ping_dict[dead_replica]
            re_usable_replica_nums.append(dead_replica)

        print("alive central")

if __name__ == "__main__":
    mp.set_start_method('spawn', force=True)

    print("Shopping List Server\n")

    processes = []
    stop_event = mp.Event()
    replica_count = 6

    stop_events = []
    stop_events.append(stop_event)
    
    processes.append(mp.Process(target=run_central_server, args=(replica_count, stop_event), daemon=True))
    processes[0].start()

    for r in range(1, replica_count + 1):
        stop_event_replicas = mp.Event()
        stop_events.append(stop_event_replicas)
        processes.append(mp.Process(target=run_replica, args=(r, stop_event_replicas), daemon=True))
        processes[r].start()
        
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("Stopping all Replicas...")
        for stop_event in stop_events:
            print(f"stop event: {stop_event}")
            stop_event.set()
        
    for p in processes:
        p.join()
        if p.is_alive():
            p.terminate()

import zmq
import json
import os
import time

data_file_path = 'server_shopping_lists.json'

def load_data():
    try:
        with open(data_file_path, 'r') as f:
            return json.load(f) or {}
    except (FileNotFoundError, json.JSONDecodeError, ValueError):
        return {}

def save_data(data):
    with open(data_file_path, 'w') as file:
        json.dump(data, file, indent=4) 

def merge_list(data, list_id, remote_state):  
    #case last list takes precedence (for now)
    #here we would use crdt to merge changes
    
    data[list_id] = remote_state
    return remote_state, True

def run_sub_socket(replica, context):
    socket = context.socket(zmq.SUB)
    socket.bind("tcp://*:5556")
    socket.setsockopt_string(zmq.SUBSCRIBE, f"{replica}")
    print("SUB server listening on port 5556")
    
    return socket

def run_rep_sock(replica, context):
    socket = context.socket(zmq.REP)
    sock_port = 5556 + replica
    socket.bind(f"tcp://*:{sock_port}")
    return socket

def merge_data(message, data):
    for lst in message.get('lists', []):
        list_id = lst['id']
        remote_state = lst['state']
        merged_state, has_changes = merge_list(data, list_id, remote_state)
            
        if has_changes:
            save_data(data)
    
    return data

def send_current_lists(request):
    subscribed = request.get('subscribed_lists', [])
    
    all_lists = load_data() #se calhar passar só a variável data
    response = {
        'lists': [
            {'id': list_id, 'state': state}
            for list_id, state in all_lists.items()
            if list_id in subscribed
        ],
        'timestamp': time.time()
    }
    return response

def run_replica(replica_num):
    context = zmq.Context.instance()
    sub_socket = run_sub_socket(replica_num, context)
    rep_socket = run_rep_sock(replica_num, context)
    
    poller = zmq.Poller()
    poller.register(sub_socket, zmq.POLLIN)
    poller.register(rep_socket, zmq.POLLIN)
    
    running = True
    
    data = load_data()
    
    
    try:
        while running:
            events = dict(poller.poll(timeout=1000))
            
            if sub_socket in events:
                msg = sub_socket.recv_string()
                data = merge_data(msg, data)
                
            if sub_socket in events:
                request = rep_socket.recv_string()
                response = send_current_lists(request)
                rep_socket.send_string(json.dumps(response))
    
    except KeyboardInterrupt:
        print("Shutting down...")
        running = False

        # Cleanup
        sub_socket.close()
        rep_socket.close()
        context.term()
        print("Stopped.")    

if __name__ == "__main__":
    print("Shopping List Server\n")

    pub_socket = run_replica(1)

    zmq.Context.instance().term()

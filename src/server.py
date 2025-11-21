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


def run_sync_server(pub_socket):
    context = zmq.Context.instance()
    socket = context.socket(zmq.REP)
    socket.bind("tcp://*:5556")
    
    print("REQ/REP server listening on port 5556")
    
    while True:
        message = socket.recv_string()
        request = json.loads(message)
        
        subscribed = request.get('subscribed_lists', [])
        
        data = load_data()
        updated_lists = []
        
        # Merge client changes
        for lst in request.get('lists', []):
            list_id = lst['id']
            remote_state = lst['state']
            merged_state, has_changes = merge_list(data, list_id, remote_state)
            
            if has_changes:
                updated_lists.append({'id': list_id, 'state': merged_state})
                save_data(data)
        
        #publish updates if any (notifies all subscribers), PUB/SUB
        if updated_lists:
            update_msg = {
                'type': 'update',
                'lists': updated_lists,
                'timestamp': time.time()
            }
            pub_socket.send_string(json.dumps(update_msg))
            print(f"Published update for {len(updated_lists)} list(s)")
        
        #send back complete lists (make client lists consistent), REQ/REP
        all_lists = load_data()
        response = {
            'lists': [
                {'id': list_id, 'state': state}
                for list_id, state in all_lists.items()
                if list_id in subscribed
            ],
            'timestamp': time.time()
        }
        socket.send_string(json.dumps(response))
        
        print(f"Processed sync request with {len(request.get('lists', []))} list(s)")

    socket.close()


def run_pub_server():
    context = zmq.Context.instance()
    socket = context.socket(zmq.PUB)
    socket.bind("tcp://*:5557")
    
    print("PUB server listening on port 5557")
    
    return socket


if __name__ == "__main__":
    print("Shopping List Server\n")

    pub_socket = run_pub_server()

    time.sleep(0.1)

    run_sync_server(pub_socket)
    pub_socket.close()
    zmq.Context.instance().term()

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
    list_exists = data.get(list_id)
    has_changes = False
    
    #case where new list is added
    if not list_exists:
        data[list_id] = remote_state
        save_data(data)
        return remote_state, True
    
    #get timestamps for list name
    remote_name_ts = remote_state.get('name_timestamp', 0)
    existing_name_ts = list_exists.get('name_timestamp', 0)
    
    #updates to list name
    if remote_name_ts > existing_name_ts:
        list_exists['name'] = remote_state.get('name', list_exists.get('name', ''))
        list_exists['name_timestamp'] = remote_name_ts
        has_changes = True
    
    #if no items exist yet, initialize items dict
    if 'items' not in list_exists:
        list_exists['items'] = {}

    remote_items = remote_state.get('items', {})
    for item_id, remote_item in remote_items.items():
        remote_ts = remote_item.get('timestamp', 0)
        
        if item_id not in list_exists['items']:
            #new item, just add
            list_exists['items'][item_id] = remote_item
            has_changes = True
        else:
            #existing item, check timestamp
            existing_ts = list_exists['items'][item_id].get('timestamp', 0)
            if remote_ts > existing_ts:
                list_exists['items'][item_id] = remote_item
                has_changes = True
    
    #delete items
    deleted_items = remote_state.get('deleted_items', [])
    for item_id in deleted_items:

        if item_id in list_exists['items']:
            remote_ts = remote_state.get('delete_timestamp', {}).get(item_id, 0)
            existing_ts = list_exists['items'][item_id].get('timestamp', 0)

            if remote_ts > existing_ts:
                del list_exists['items'][item_id]
                has_changes = True
    
    if has_changes:
        save_data(data)
    
    return list_exists, has_changes


def run_sync_server(pub_socket):
    context = zmq.Context.instance()
    socket = context.socket(zmq.REP)
    socket.bind("tcp://*:5556")
    
    print("REQ/REP server listening on port 5556")
    
    while True:
        message = socket.recv_string()
        request = json.loads(message)
        
        data = load_data()
        updated_lists = []
        
        # Merge client changes
        for lst in request.get('lists', []):
            list_id = lst['id']
            remote_state = lst['state']
            merged_state, has_changes = merge_list(data, list_id, remote_state)
            
            if has_changes:
                updated_lists.append({'id': list_id, 'state': merged_state})
        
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

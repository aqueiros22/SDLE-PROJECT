import zmq
import json
import time

def build_message(lists, subscribed_lists):
    current_time = time.time()
    lists_data = []

    for list_id, list_info in lists.items():
        # Ensure list timestamp
        if 'name_timestamp' not in list_info:
            list_info['name_timestamp'] = current_time

        # Ensure item timestamps
        items_with_timestamps = {}
        for item_id, item in list_info.get('items', {}).items():
            if 'timestamp' not in item:
                item['timestamp'] = current_time
            items_with_timestamps[item_id] = item

        list_state = {
            'name': list_info.get('name', ''),
            'name_timestamp': list_info['name_timestamp'],
            'items': items_with_timestamps
        }

        lists_data.append({'id': list_id, 'state': list_state})

    return {
        'method' : 'push',
        'list': lists_data[0]
    }

def main():
    # Example stored lists data
    lists = {
        "362895fc-3cba-48f6-b5a1-40hellowowe2e3fa": {
            "name": "New List",
            "name_timestamp": 1764330800.0105674,
            "items": {
                "63ba358a-b401-4063-aed7-422013d1df65": {
                    "name": "New Item",
                    "target_qty": 3,
                    "acquired_qty": 0,
                    "timestamp": 1764330815.8222432
                }
            }
        }
    }

    subscribed_lists = ["362895fc-3cba-48f6-b5a1-40hellowowe2e3fa", "362895fc-3cba-48f6-b5a1-40helluwhate2e3fa"]

    # Build outgoing message
    request_message = build_message(lists, subscribed_lists)
    
    #request_message = {"method" : "get", "subscribed_lists" : subscribed_lists}
    
    # ZMQ REQ socket
    context = zmq.Context()
    socket = context.socket(zmq.REQ)
    socket.connect("tcp://localhost:5557")

    # Send JSON
    socket.send_string(json.dumps(request_message))
    
    reply = socket.recv_string()
    
    print(reply)


if __name__ == "__main__":
    main()
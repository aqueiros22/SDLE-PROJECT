import tkinter as tk
from tkinter import ttk, messagebox
import uuid
import json
import os
import zmq
import threading
import time

class ShoppingListApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Shopping List - Collaborative")
        self.data_file = "shopping_lists.json"
        self.lists = self.load_data()
        self.current_list_id = None
        self.selected_item_id = None
        
        # ZeroMQ client setup
        self.context = zmq.Context()
        self.sync_socket = None
        self.sub_socket = None
        self.listening = False
        self.listener_thread = None
        self.server_connected = False
        
        # Try to connect to server
        self.connect_to_server()

        # Main UI logic
        self.build_ui()
        self.update_ui()
        
        # Handle window close
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

    def load_data(self):
        if os.path.exists(self.data_file):
            with open(self.data_file, 'r') as f:
                content = f.read()
                if not content.strip():
                    return {}
                return json.loads(content)
        return {}

    def save_data(self):
        with open(self.data_file, 'w') as f:
            json.dump(self.lists, f, indent=4)
        # Sync to server after saving locally
        if self.server_connected:
            self.sync_to_server()
    
    def connect_to_server(self):
        try:
            # REQ socket for syncing
            self.sync_socket = self.context.socket(zmq.REQ)
            self.sync_socket.connect("tcp://localhost:5556")
            self.sync_socket.setsockopt(zmq.RCVTIMEO, 2000)  # 2 second timeout
            
            # SUB socket for receiving updates
            self.sub_socket = self.context.socket(zmq.SUB)
            self.sub_socket.connect("tcp://localhost:5557")
            self.sub_socket.setsockopt_string(zmq.SUBSCRIBE, "")
            
            # Test connection by trying to pull from server
            request = {'lists': []}
            self.sync_socket.send_string(json.dumps(request))
            response_str = self.sync_socket.recv_string()
            response = json.loads(response_str)
            
            # Only mark as connected if we got a valid response
            self.server_connected = True
            print("Connected to server")
            
            # Start listening thread
            self.listening = True
            self.listener_thread = threading.Thread(target=self._listen_for_updates, daemon=True)
            self.listener_thread.start()
            
            # Apply initial server state
            self._apply_server_state(response)
            
        except Exception as e:
            print(f"Could not connect to server: {e}")
            print("Running in offline mode")
            self.server_connected = False
            # Clean up sockets if connection failed
            try:
                if self.sync_socket:
                    self.sync_socket.close()
                if self.sub_socket:
                    self.sub_socket.close()
            except:
                pass
            
    def get_followed_lists(self):
        return list(self.lists.keys())
    
    def sync_to_server(self):
        """Send local changes to server."""
        if not self.server_connected:
            return
        
        try:
            # Prepare data with timestamps
            lists_data = []
            current_time = time.time()
            
            for list_id, list_info in self.lists.items():
                # Add timestamps if not present
                if 'name_timestamp' not in list_info:
                    list_info['name_timestamp'] = current_time
                
                items_with_timestamps = {}
                for item_id, item in list_info.get('items', {}).items():
                    if 'timestamp' not in item:
                        item['timestamp'] = current_time
                    items_with_timestamps[item_id] = item
                
                list_state = {
                    'name': list_info.get('name', ''),
                    'name_timestamp': list_info.get('name_timestamp', current_time),
                    'items': items_with_timestamps
                }
                
                lists_data.append({'id': list_id, 'state': list_state})
            
            # Send to server
            request = {'lists': lists_data, 'subscribed_lists': self.get_followed_lists()}
            self.sync_socket.send_string(json.dumps(request))
            
            # Receive response
            response_str = self.sync_socket.recv_string()
            response = json.loads(response_str)
            
            # Update local data with server state (in case of merges)
            self._apply_server_state(response)
            
            print(f"Synced {len(lists_data)} list(s) to server")
            
        except zmq.error.Again:
            print("Server timeout - running in offline mode")
            self.server_connected = False
        except Exception as e:
            print(f"Sync error: {e}")
    
    def _apply_server_state(self, response):
        """Apply server state to local data."""
        server_lists = response.get('lists', [])
        
        for lst in server_lists:
            list_id = lst['id']
            state = lst['state']
            
            # Merge server state with local
            if list_id not in self.lists:
                # New list from server
                self.lists[list_id] = {
                    'name': state.get('name', ''),
                    'name_timestamp': state.get('name_timestamp', 0),
                    'items': state.get('items', {})
                }
            else:
                # Merge existing list (LWW)
                local_list = self.lists[list_id]
                
                # Update name if server version is newer
                server_name_ts = state.get('name_timestamp', 0)
                local_name_ts = local_list.get('name_timestamp', 0)
                if server_name_ts > local_name_ts:
                    local_list['name'] = state.get('name', '')
                    local_list['name_timestamp'] = server_name_ts
                
                # Merge items
                server_items = state.get('items', {})
                local_items = local_list.get('items', {})
                
                for item_id, server_item in server_items.items():
                    server_ts = server_item.get('timestamp', 0)
                    
                    if item_id not in local_items:
                        # New item from server
                        local_items[item_id] = server_item
                    else:
                        # Compare timestamps
                        local_ts = local_items[item_id].get('timestamp', 0)
                        if server_ts > local_ts:
                            local_items[item_id] = server_item
                
                local_list['items'] = local_items
        
        # Save merged state
        with open(self.data_file, 'w') as f:
            json.dump(self.lists, f, indent=4)
        
        # Refresh UI if currently viewing a list
        if self.current_list_id:
            self.root.after(0, self.update_ui)

    def _listen_for_updates(self):
        """Background thread listening for server updates."""
        while self.listening:
            try:
                if self.sub_socket.poll(100):  # 100ms timeout
                    message = self.sub_socket.recv_string()
                    update = json.loads(message)
                    
                    print(f"Received update from server")
                    
                    # Apply update in main thread
                    self.root.after(0, lambda: self._handle_server_update(update))
                    
            except Exception as e:
                if self.listening:
                    print(f"Listen error: {e}")
    
    def _handle_server_update(self, update):
        """Handle incoming update from server."""
        updated_lists = update.get('lists', [])
        
        for lst in updated_lists:
            list_id = lst['id']
            state = lst['state']
            
            # Check if this is a list we're currently viewing
            is_current = (list_id == self.current_list_id)
            
            # Apply the update
            if list_id not in self.lists:
                self.lists[list_id] = {
                    'name': state.get('name', ''),
                    'name_timestamp': state.get('name_timestamp', 0),
                    'items': state.get('items', {})
                }
                if is_current:
                    messagebox.showinfo("Update", "List updated by another user!")
            else:
                # Merge with local state
                local_list = self.lists[list_id]
                
                # Update name if newer
                if state.get('name_timestamp', 0) > local_list.get('name_timestamp', 0):
                    local_list['name'] = state.get('name', '')
                    local_list['name_timestamp'] = state.get('name_timestamp', 0)
                
                # Replace items with server state (server is source of truth after merge)
                local_list['items'] = state.get('items', {})
                
                if is_current:
                    # Show notification
                    self.root.title("Shopping List - Collaborative UPDATED")
                    self.root.after(2000, lambda: self.root.title("Shopping List - Collaborative"))
            
            # Save and refresh UI
            with open(self.data_file, 'w') as f:
                json.dump(self.lists, f, indent=4)
            
            if is_current:
                self.update_ui()
    
    def on_closing(self):
        """Clean up when closing the application."""
        self.listening = False
        if self.listener_thread:
            self.listener_thread.join(timeout=1)
        if self.sync_socket:
            self.sync_socket.close()
        if self.sub_socket:
            self.sub_socket.close()
        self.context.term()
        self.root.destroy()

    def build_ui(self):
        # Main frame of the app
        main = ttk.Frame(self.root)
        main.pack(padx=10, pady=10, fill=tk.BOTH, expand=True)

        # Top controls
        top = ttk.Frame(main)
        top.pack(fill=tk.X, pady=5)
        ttk.Button(top, text="Create New List", command=self.create_new_list).pack(side=tk.LEFT, padx=5)
        ttk.Label(top, text="List ID:").pack(side=tk.LEFT)
        self.list_id_entry = ttk.Entry(top, width=30)
        self.list_id_entry.pack(side=tk.LEFT, padx=5)
        ttk.Button(top, text="Join List", command=self.join_list).pack(side=tk.LEFT, padx=5)

        # List info
        info = ttk.Frame(main)
        info.pack(fill=tk.X, pady=5)
        ttk.Label(info, text="Current List ID:").pack(side=tk.LEFT, padx=5)
        self.current_id_label = ttk.Label(info, text="")
        self.current_id_label.pack(side=tk.LEFT, padx=5)
        ttk.Label(info, text="Name:").pack(side=tk.LEFT)
        self.list_name_entry = ttk.Entry(info, width=30)
        self.list_name_entry.pack(side=tk.LEFT, padx=5)
        ttk.Button(info, text="Update Name", command=self.update_list_name).pack(side=tk.RIGHT, padx=5)

        # Items tree
        items_frame = ttk.Frame(main)
        items_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        ttk.Button(items_frame, text="Add Item", command=self.add_item).pack(pady=5)

        cols = ('name', 'target_qty', 'acquired_qty')
        self.items_tree = ttk.Treeview(items_frame, columns=cols, show='headings', height=10)
        for col in cols:
            self.items_tree.heading(col, text=col.replace('_',' ').title())
        self.items_tree.pack(fill=tk.BOTH, expand=True)
        scrollbar = ttk.Scrollbar(items_frame, orient=tk.VERTICAL, command=self.items_tree.yview)
        self.items_tree.configure(yscroll=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.items_tree.bind('<<TreeviewSelect>>', self.on_item_select)

        # Item edit
        edit = ttk.Frame(main)
        edit.pack(fill=tk.X, pady=5)
        self.item_name_entry = self.add_labeled_entry(edit, "Item Name:", 0, 0)
        self.target_qty_entry = self.add_labeled_entry(edit, "Target Qty:", 1, 0, width=10)
        self.acquired_qty_entry = self.add_labeled_entry(edit, "Acquired Qty:", 1, 2, width=10)
        ttk.Button(edit, text="Update Item", command=self.update_item).grid(row=2, column=0, pady=5)
        ttk.Button(edit, text="Delete Item", command=self.delete_item).grid(row=2, column=1, pady=5)

    def add_labeled_entry(self, parent, label, row, col, width=20):
        ttk.Label(parent, text=label).grid(row=row, column=col)
        entry = ttk.Entry(parent, width=width)
        entry.grid(row=row, column=col+1, padx=5)
        return entry

    # List management
    def create_new_list(self):
        self.current_list_id = str(uuid.uuid4())
        current_time = time.time()
        self.lists[self.current_list_id] = {
            'name': 'New List',
            'name_timestamp': current_time,
            'items': {}
        }
        self.save_data()
        self.update_ui()

    def join_list(self):
        list_id = self.list_id_entry.get().strip()
        if list_id in self.lists:
            self.current_list_id = list_id
            self.update_ui()
        else:
            messagebox.showerror("Error", "List ID not found locally. Try syncing with server first.")

    def update_list_name(self):
        if self.current_list_id:
            name = self.list_name_entry.get().strip()
            if name:
                self.lists[self.current_list_id]['name'] = name
                self.lists[self.current_list_id]['name_timestamp'] = time.time()
                self.save_data()
                self.update_ui()

    # Item management
    def add_item(self):
        if not self.current_list_id:
            messagebox.showerror("Error", "No list selected")
            return
        item_id = str(uuid.uuid4())
        self.lists[self.current_list_id]['items'][item_id] = {
            'name': 'New Item',
            'target_qty': 1,
            'acquired_qty': 0,
            'timestamp': time.time()
        }
        self.save_data()
        self.update_items_tree()

    def update_item(self):
        if not (self.current_list_id and self.selected_item_id):
            return
        try:
            self.lists[self.current_list_id]['items'][self.selected_item_id] = {
                'name': self.item_name_entry.get().strip(),
                'target_qty': int(self.target_qty_entry.get()),
                'acquired_qty': int(self.acquired_qty_entry.get()),
                'timestamp': time.time()
            }
        except ValueError:
            messagebox.showerror("Error", "Quantities must be integers")
            return
        self.save_data()
        self.update_items_tree()

    def delete_item(self):
        if not (self.current_list_id and self.selected_item_id):
            return
        del self.lists[self.current_list_id]['items'][self.selected_item_id]
        self.save_data()
        self.update_items_tree()
        self.clear_edit_fields()

    # UI updates
    def on_item_select(self, event):
        selected = self.items_tree.selection()
        if selected:
            self.selected_item_id = selected[0]
            item = self.lists[self.current_list_id]['items'][self.selected_item_id]
            self.item_name_entry.delete(0, tk.END)
            self.item_name_entry.insert(0, item['name'])
            self.target_qty_entry.delete(0, tk.END)
            self.target_qty_entry.insert(0, str(item['target_qty']))
            self.acquired_qty_entry.delete(0, tk.END)
            self.acquired_qty_entry.insert(0, str(item['acquired_qty']))
        else:
            self.clear_edit_fields()

    def clear_edit_fields(self):
        for entry in [self.item_name_entry, self.target_qty_entry, self.acquired_qty_entry]:
            entry.delete(0, tk.END)
        self.selected_item_id = None

    def update_ui(self):
        if self.current_list_id:
            self.current_id_label.config(text=self.current_list_id)
            self.list_name_entry.delete(0, tk.END)
            self.list_name_entry.insert(0, self.lists[self.current_list_id]['name'])
        else:
            self.current_id_label.config(text="")
            self.list_name_entry.delete(0, tk.END)
        self.update_items_tree()
        self.clear_edit_fields()

    def update_items_tree(self):
        self.items_tree.delete(*self.items_tree.get_children())
        if self.current_list_id:
            for item_id, item in self.lists[self.current_list_id]['items'].items():
                self.items_tree.insert('', tk.END, iid=item_id, values=(
                    item['name'], item['target_qty'], item['acquired_qty']
                ))

if __name__ == "__main__":
    root = tk.Tk()
    app = ShoppingListApp(root)
    root.mainloop()

import tkinter as tk
from tkinter import ttk, messagebox
import uuid
import json
import os
import zmq
import threading
import time
import sys

# Add parent directory to path for CRDT imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from crdt.pncounter import PNCounter

class ShoppingListApp:
    def __init__(self, root):
        self.root = root
        
        # Load or create unique replica ID for this client FIRST
        self.replica_id = self._load_or_create_replica_id()
        
        # Update window title with replica ID
        self.root.title(f"Shopping List - Collaborative")
        
        # Data file (each client runs in its own folder)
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
        
        # Start disconnected by default; connect when user requests

        # Main UI logic
        self.build_ui()
        self.update_ui()
        
        # Handle window close
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
    
    def _load_or_create_replica_id(self):
   
        import hashlib
        import os as os_module
        
        # Create unique ID from: machine name + process ID + random component
        unique_data = f"{os_module.getpid()}-{uuid.uuid4()}"
        replica_id = hashlib.md5(unique_data.encode()).hexdigest()[:8]
        
        print(f"Client replica ID: {replica_id}")
        return replica_id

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
        # Note: Manual push/pull - no auto-sync
    
    def connect_to_server(self):
        try:
            # REQ socket for syncing - porta 5557 (central server REP)
            self.sync_socket = self.context.socket(zmq.REQ)
            self.sync_socket.connect("tcp://localhost:5557")
            self.sync_socket.setsockopt(zmq.RCVTIMEO, 2000)  # 2 second timeout
            
            # SUB socket for receiving updates - porta 5556 (central server PUB)
            self.sub_socket = self.context.socket(zmq.SUB)
            self.sub_socket.connect("tcp://localhost:5556")
            self.sub_socket.setsockopt_string(zmq.SUBSCRIBE, "")
            
            # Test connection - usar o protocolo correto do servidor
            request = {'method': 'get', 'subscribed_lists': self.get_followed_lists()}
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
    
    def push_to_server(self):
        """Push local changes to server without pulling."""
        if not self.server_connected:
            messagebox.showwarning("Not Connected", "Please connect to server first")
            return
        
        try:
            current_time = time.time()
            
            # Send each list individually with method 'push'
            for list_id, list_info in self.lists.items():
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
                
                request = {
                    'method': 'push',
                    'list': {'id': list_id, 'state': list_state}
                }
                self.sync_socket.send_string(json.dumps(request))
                self.sync_socket.recv_string()  # Wait for response
            
            print(f"Pushed changes to server")
            messagebox.showinfo("Push Complete", "Local changes pushed to server")
            
        except zmq.error.Again:
            print("Server timeout")
            messagebox.showerror("Push Failed", "Server timeout")
            self.server_connected = False
        except Exception as e:
            print(f"Push error: {e}")
            messagebox.showerror("Push Failed", f"Error: {e}")
    
    def pull_from_server(self):
        """Pull server state and merge without pushing local changes."""
        if not self.server_connected:
            messagebox.showwarning("Not Connected", "Please connect to server first")
            return
        
        try:
            # Get updated lists from server
            get_request = {'method': 'get', 'subscribed_lists': self.get_followed_lists()}
            self.sync_socket.send_string(json.dumps(get_request))
            response_str = self.sync_socket.recv_string()
            response = json.loads(response_str)
            
            self._apply_server_state(response)
            print(f"Pulled updates from server")
            messagebox.showinfo("Pull Complete", "Server updates applied")
            
        except zmq.error.Again:
            print("Server timeout")
            messagebox.showerror("Pull Failed", "Server timeout")
            self.server_connected = False
        except Exception as e:
            print(f"Pull error: {e}")
            messagebox.showerror("Pull Failed", f"Error: {e}")

    def disconnect_from_server(self):
        """Disconnect from server and stop listener thread."""
        # Stop listener
        self.listening = False
        if self.listener_thread:
            self.listener_thread.join(timeout=1)
            self.listener_thread = None

        # Close sockets
        try:
            if self.sync_socket:
                self.sync_socket.close()
        except Exception:
            pass
        try:
            if self.sub_socket:
                self.sub_socket.close()
        except Exception:
            pass

        self.sync_socket = None
        self.sub_socket = None
        self.server_connected = False
        self.update_connection_button()

    def toggle_connection(self):
        """Toggle connection to server from UI button."""
        if self.server_connected:
            self.disconnect_from_server()
        else:
            # Attempt to (re)connect
            try:
                self.connect_to_server()
            except Exception:
                pass
            # update button text based on outcome
            self.update_connection_button()

    def update_connection_button(self):
        """Update connect button label to reflect state."""
        if getattr(self, 'conn_button', None):
            if self.server_connected:
                self.conn_button.config(text="Disconnect")
            else:
                self.conn_button.config(text="Connect")
        
        # Enable/disable push and pull buttons
        if getattr(self, 'push_button', None):
            self.push_button.config(state=tk.NORMAL if self.server_connected else tk.DISABLED)
        if getattr(self, 'pull_button', None):
            self.pull_button.config(state=tk.NORMAL if self.server_connected else tk.DISABLED)
    
    def _merge_pn_counter(self, local_state, server_state):
        """Merge two PN-Counter states. Takes max per replica for both P and N."""
        if not local_state:
            local_state = {'P': {}, 'N': {}}
        if not server_state:
            server_state = {'P': {}, 'N': {}}
        
        merged = {'P': dict(local_state.get('P', {})), 'N': dict(local_state.get('N', {}))}
        
        # Merge P (positive increments) - take max per replica
        for replica, val in server_state.get('P', {}).items():
            merged['P'][replica] = max(merged['P'].get(replica, 0), val)
        
        # Merge N (negative/decrements) - take max per replica
        for replica, val in server_state.get('N', {}).items():
            merged['N'][replica] = max(merged['N'].get(replica, 0), val)
        
        return merged
    
    def _compute_counter_value(self, state):
        """Compute the value of a PN-Counter from its state."""
        if not state:
            return 0
        p_sum = sum(state.get('P', {}).values())
        n_sum = sum(state.get('N', {}).values())
        return p_sum - n_sum
    
    def _merge_item_with_timestamps(self, local_item, server_item):
        """Merge two items considering timestamps for removal logic."""
        
        # Merge PN-Counter states
        merged_target = self._merge_pn_counter(
            local_item.get('target'),
            server_item.get('target')
        )
        merged_acquired = self._merge_pn_counter(
            local_item.get('acquired'),
            server_item.get('acquired')
        )
        
        # Merge timestamps
        local_created = local_item.get('created_at', 0)
        server_created = server_item.get('created_at', 0)
        # Usar o mais antigo (primeiro a criar)
        merged_created = min(local_created, server_created) if local_created and server_created else (local_created or server_created)
        
        local_removed = local_item.get('removed_at')
        server_removed = server_item.get('removed_at')
        # Usar o mais recente se existir
        if local_removed and server_removed:
            merged_removed = max(local_removed, server_removed)
        else:
            merged_removed = local_removed or server_removed
        
        local_modified = local_item.get('last_modified', 0)
        server_modified = server_item.get('last_modified', 0)
        merged_modified = max(local_modified, server_modified)
        
        return {
            'name': local_item.get('name') or server_item.get('name'),
            'target': merged_target,
            'acquired': merged_acquired,
            'target_qty': self._compute_counter_value(merged_target),
            'acquired_qty': self._compute_counter_value(merged_acquired),
            'created_at': merged_created,
            'removed_at': merged_removed,
            'last_modified': merged_modified,
            'timestamp': max(local_item.get('timestamp', 0), server_item.get('timestamp', 0))
        }
    
    def _is_item_visible(self, item):
        """Check if an item should be visible (not removed or edited after removal)."""
        removed_at = item.get('removed_at')
        if removed_at is None:
            return True
        last_modified = item.get('last_modified', 0)
        # Item is visible if it was modified after being removed
        return last_modified > removed_at
    
    def _apply_server_state(self, response):
        """Apply server state to local data using CRDT merge.
        Uses PN-Counter merge: takes max per replica for both P and N components.
        Handles item removal with timestamps.
        """
        server_lists = response.get('lists', [])
        
        for lst in server_lists:
            list_id = lst['id']
            state = lst['state']
            
            # Get server items with full CRDT state
            server_items = state.get('items', {})
            
            # Merge server state with local
            if list_id not in self.lists:
                # New list from server - add it with converted items
                converted_items = {}
                for item_id, item in server_items.items():
                    converted_items[item_id] = {
                        'name': item.get('name'),
                        'target': item.get('target', {'P': {}, 'N': {}}),
                        'acquired': item.get('acquired', {'P': {}, 'N': {}}),
                        'target_qty': item.get('target_qty', self._compute_counter_value(item.get('target'))),
                        'acquired_qty': item.get('acquired_qty', self._compute_counter_value(item.get('acquired'))),
                        'created_at': item.get('created_at', time.time()),
                        'removed_at': item.get('removed_at'),
                        'last_modified': item.get('last_modified', time.time()),
                        'timestamp': item.get('timestamp', 0)
                    }
                self.lists[list_id] = {
                    'name': state.get('name', ''),
                    'name_timestamp': state.get('name_timestamp', 0),
                    'items': converted_items
                }
            else:
                # Merge existing list using CRDT semantics
                local_list = self.lists[list_id]

                # Update name using LWW (Last Writer Wins)
                server_name_ts = state.get('name_timestamp', 0)
                local_name_ts = local_list.get('name_timestamp', 0)
                if server_name_ts > local_name_ts:
                    local_list['name'] = state.get('name', '')
                    local_list['name_timestamp'] = server_name_ts

                # Merge items using CRDT
                local_items = local_list.get('items', {})

                # Build map from item name -> local key (to handle UUID keys)
                name_to_local_key = {}
                for local_key, local_item in local_items.items():
                    item_name = local_item.get('name', local_key) if isinstance(local_item, dict) else local_key
                    name_to_local_key[item_name] = local_key

                for server_key, server_item in server_items.items():
                    server_name = server_item.get('name', server_key)
                    server_created = server_item.get('created_at', 0)

                    # Check if item exists locally by name (not by key)
                    if server_name in name_to_local_key:
                        local_key = name_to_local_key[server_name]
                        local_item = local_items[local_key]
                        local_created = local_item.get('created_at', 0)
                        
                        # Always merge CRDT states (PN-Counters)
                        # Even if created_at differs, we merge the counters and timestamps
                        merged_item = self._merge_item_with_timestamps(local_item, server_item)
                        
                        # Remove old key if it was a UUID, use name as key
                        if local_key != server_name:
                            del local_items[local_key]
                        
                        local_items[server_name] = merged_item
                    else:
                        # Item only on server - add it locally
                        if server_item.get('name'):
                            local_items[server_name] = {
                                'name': server_name,
                                'target': server_item.get('target', {'P': {}, 'N': {}}),
                                'acquired': server_item.get('acquired', {'P': {}, 'N': {}}),
                                'target_qty': server_item.get('target_qty', self._compute_counter_value(server_item.get('target'))),
                                'acquired_qty': server_item.get('acquired_qty', self._compute_counter_value(server_item.get('acquired'))),
                                'created_at': server_item.get('created_at', time.time()),
                                'removed_at': server_item.get('removed_at'),
                                'last_modified': server_item.get('last_modified', time.time()),
                                'timestamp': server_item.get('timestamp', 0)
                            }

                local_list['items'] = local_items
        
        # Save merged state
        with open(self.data_file, 'w') as f:
            json.dump(self.lists, f, indent=4)
        
        # Refresh UI if currently viewing a list
        if self.current_list_id:
            self.root.after(0, self.update_ui)

    def _listen_for_updates(self):
        while self.listening:
            try:
                if self.sub_socket.poll(100):  # 100ms timeout
                    message = self.sub_socket.recv_string()
                    
                    # O servidor PUB envia com prefixo "node_num payload"
                    # Precisamos separar o prefixo do JSON
                    try:
                        # Tenta parse direto primeiro
                        update = json.loads(message)
                    except json.JSONDecodeError:
                        # Se falhar, tenta separar prefixo
                        if ' ' in message:
                            _, payload = message.split(' ', 1)
                            update = json.loads(payload)
                        else:
                            print(f"Could not parse message: {message[:50]}...")
                            continue
                    
                    print(f"Received update from server")
                    
                    # Apply update in main thread
                    self.root.after(0, lambda u=update: self._handle_server_update(u))
                    
            except Exception as e:
                if self.listening:
                    print(f"Listen error: {e}")
    
    def _handle_server_update(self, update):
        """Handle incoming update from server using CRDT merge."""
        updated_lists = update.get('lists', [])
        
        for lst in updated_lists:
            list_id = lst['id']
            state = lst['state']
            
            # Check if this is a list we're currently viewing
            is_current = (list_id == self.current_list_id)
            
            server_items = state.get('items', {})

            if list_id not in self.lists:
                # New list from server - add it
                converted_items = {}
                for item_id, item in server_items.items():
                    converted_items[item_id] = {
                        'name': item.get('name'),
                        'target': item.get('target', {'P': {}, 'N': {}}),
                        'acquired': item.get('acquired', {'P': {}, 'N': {}}),
                        'target_qty': item.get('target_qty', self._compute_counter_value(item.get('target'))),
                        'acquired_qty': item.get('acquired_qty', self._compute_counter_value(item.get('acquired'))),
                        'created_at': item.get('created_at', time.time()),
                        'removed_at': item.get('removed_at'),
                        'last_modified': item.get('last_modified', time.time()),
                        'timestamp': item.get('timestamp', 0)
                    }
                self.lists[list_id] = {
                    'name': state.get('name', ''),
                    'name_timestamp': state.get('name_timestamp', 0),
                    'items': converted_items
                }
                if is_current:
                    messagebox.showinfo("Update", "New list received from server!")
            else:
                # Merge with local state using CRDT semantics
                local_list = self.lists[list_id]

                # Update name using LWW
                server_name_ts = state.get('name_timestamp', 0)
                local_name_ts = local_list.get('name_timestamp', 0)
                if server_name_ts > local_name_ts:
                    local_list['name'] = state.get('name', '')
                    local_list['name_timestamp'] = server_name_ts

                local_items = local_list.get('items', {})

                # Build map from item name -> local key (to handle UUID keys)
                name_to_local_key = {}
                for local_key, local_item in local_items.items():
                    item_name = local_item.get('name', local_key) if isinstance(local_item, dict) else local_key
                    name_to_local_key[item_name] = local_key

                for server_key, server_item in server_items.items():
                    server_name = server_item.get('name', server_key)
                    server_created = server_item.get('created_at', 0)

                    # Check if item exists locally by name (not by key)
                    if server_name in name_to_local_key:
                        local_key = name_to_local_key[server_name]
                        local_item = local_items[local_key]
                        local_created = local_item.get('created_at', 0)
                        
                        # Always merge CRDT states (PN-Counters)
                        # Even if created_at differs, we merge the counters and timestamps
                        merged_item = self._merge_item_with_timestamps(local_item, server_item)
                        
                        # Remove old key if it was a UUID, use name as key
                        if local_key != server_name:
                            del local_items[local_key]
                        
                        local_items[server_name] = merged_item
                    else:
                        # Item only on server - add it locally
                        if server_item.get('name'):
                            local_items[server_name] = {
                                'name': server_name,
                                'target': server_item.get('target', {'P': {}, 'N': {}}),
                                'acquired': server_item.get('acquired', {'P': {}, 'N': {}}),
                                'target_qty': server_item.get('target_qty', self._compute_counter_value(server_item.get('target'))),
                                'acquired_qty': server_item.get('acquired_qty', self._compute_counter_value(server_item.get('acquired'))),
                                'created_at': server_item.get('created_at', time.time()),
                                'removed_at': server_item.get('removed_at'),
                                'last_modified': server_item.get('last_modified', time.time()),
                                'timestamp': server_item.get('timestamp', 0)
                            }

                local_list['items'] = local_items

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
        
        # Create new list controls
        create_frame = ttk.Frame(top)
        create_frame.pack(side=tk.LEFT, padx=(0, 20))
        ttk.Label(create_frame, text="New List:").pack(side=tk.LEFT, padx=5)
        self.new_list_entry = ttk.Entry(create_frame, width=15)
        self.new_list_entry.pack(side=tk.LEFT, padx=5)
        self.new_list_entry.bind('<Return>', lambda event: self.create_new_list())
        ttk.Button(create_frame, text="Create", command=self.create_new_list).pack(side=tk.LEFT, padx=5)
        
        # Join list controls
        join_frame = ttk.Frame(top)
        join_frame.pack(side=tk.LEFT)
        ttk.Label(join_frame, text="List ID:").pack(side=tk.LEFT, padx=5)
        self.list_id_entry = ttk.Entry(join_frame, width=30)
        self.list_id_entry.pack(side=tk.LEFT, padx=5)
        ttk.Button(join_frame, text="Join List", command=self.join_list).pack(side=tk.LEFT, padx=5)

        # Connection controls (start disconnected)
        conn_frame = ttk.Frame(top)
        conn_frame.pack(side=tk.LEFT, padx=(10,0))
        self.conn_button = ttk.Button(conn_frame, text="Connect", command=self.toggle_connection)
        self.conn_button.pack(side=tk.LEFT, padx=2)
        
        # Push and Pull buttons
        self.push_button = ttk.Button(conn_frame, text="Push", command=self.push_to_server, state=tk.DISABLED)
        self.push_button.pack(side=tk.LEFT, padx=2)
        self.pull_button = ttk.Button(conn_frame, text="Pull", command=self.pull_from_server, state=tk.DISABLED)
        self.pull_button.pack(side=tk.LEFT, padx=2)
        
        # ensure correct label
        self.update_connection_button()

        # List info
        info = ttk.Frame(main)
        info.pack(fill=tk.X, pady=5)
        ttk.Label(info, text="Current List ID:").pack(side=tk.LEFT, padx=5)
        self.current_id_label = ttk.Label(info, text="")
        self.current_id_label.pack(side=tk.LEFT, padx=5)
        ttk.Label(info, text="Name:").pack(side=tk.LEFT)
        self.list_name_label = ttk.Label(info, text="", width=30)
        self.list_name_label.pack(side=tk.LEFT, padx=5)

        # Main content area with sidebar and items
        content_frame = ttk.Frame(main)
        content_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        
        # Left sidebar for shopping lists
        sidebar = ttk.Frame(content_frame)
        sidebar.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
        
        ttk.Label(sidebar, text="Shopping Lists:", font=('TkDefaultFont', 10, 'bold')).pack(anchor='w', pady=(0, 5))
        
        # Lists listbox
        self.lists_listbox = tk.Listbox(sidebar, width=25, height=15)
        self.lists_listbox.pack(fill=tk.BOTH, expand=True)
        self.lists_listbox.bind('<<ListboxSelect>>', self.on_list_select)
        
        # Items tree area
        items_frame = ttk.Frame(content_frame)
        items_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        
        # Add item controls
        add_frame = ttk.Frame(items_frame)
        add_frame.pack(pady=5)
        ttk.Label(add_frame, text="New Item:").pack(side=tk.LEFT, padx=5)
        self.new_item_entry = ttk.Entry(add_frame, width=15)
        self.new_item_entry.pack(side=tk.LEFT, padx=5)
        self.new_item_entry.bind('<Return>', lambda event: self.add_item())
        ttk.Button(add_frame, text="Add", command=self.add_item).pack(side=tk.LEFT, padx=5)

        cols = ('name', 'acquired_qty', 'target_qty')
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
        
        # Item name (read-only label)
        ttk.Label(edit, text="Item Name:").grid(row=0, column=0, sticky='w')
        self.item_name_label = ttk.Label(edit, text="", width=20, relief='sunken', anchor='w')
        self.item_name_label.grid(row=0, column=1, padx=5, sticky='w')
        
        # Acquired quantity with up/down buttons
        ttk.Label(edit, text="Acquired Qty:").grid(row=1, column=0, sticky='w')
        acquired_frame = ttk.Frame(edit)
        acquired_frame.grid(row=1, column=1, padx=5, sticky='w')
        ttk.Button(acquired_frame, text="−", width=3, command=self.decrease_acquired_entry).pack(side=tk.LEFT)
        self.acquired_qty_entry = ttk.Entry(acquired_frame, width=5)
        self.acquired_qty_entry.pack(side=tk.LEFT, padx=2)
        ttk.Button(acquired_frame, text="+", width=3, command=self.increase_acquired_entry).pack(side=tk.LEFT)

        # Target quantity with up/down buttons
        ttk.Label(edit, text="Target Qty:").grid(row=1, column=2, sticky='w', padx=(20, 0))
        target_frame = ttk.Frame(edit)
        target_frame.grid(row=1, column=3, padx=5, sticky='w')
        ttk.Button(target_frame, text="−", width=3, command=self.decrease_target_entry).pack(side=tk.LEFT)
        self.target_qty_entry = ttk.Entry(target_frame, width=5)
        self.target_qty_entry.pack(side=tk.LEFT, padx=2)
        ttk.Button(target_frame, text="+", width=3, command=self.increase_target_entry).pack(side=tk.LEFT)
        
        # Action buttons
        ttk.Button(edit, text="Update Item", command=self.update_item).grid(row=2, column=0, pady=5)
        ttk.Button(edit, text="Delete Item", command=self.delete_item).grid(row=2, column=1, pady=5)

    def add_labeled_entry(self, parent, label, row, col, width=20):
        ttk.Label(parent, text=label).grid(row=row, column=col)
        entry = ttk.Entry(parent, width=width)
        entry.grid(row=row, column=col+1, padx=5)
        return entry

    # List management
    def create_new_list(self):
        # Get list name from entry field, default to "New List" if empty
        list_name = self.new_list_entry.get().strip()
        if not list_name:
            list_name = "New List"
        
        self.current_list_id = str(uuid.uuid4())
        current_time = time.time()
        self.lists[self.current_list_id] = {
            'name': list_name,
            'name_timestamp': current_time,
            'items': {}
        }
        
        # Clear the entry field after creating
        self.new_list_entry.delete(0, tk.END)
        
        self.save_data()
        self.update_ui()
        # Auto-select the newly created list in the sidebar
        list_ids = list(self.lists.keys())
        if self.current_list_id in list_ids:
            current_index = list_ids.index(self.current_list_id)
            self.lists_listbox.selection_set(current_index)

    def join_list(self):
        list_id = self.list_id_entry.get().strip()
        if not list_id:
            messagebox.showerror("Error", "Please enter a List ID")
            return
            
        # If list already exists locally, just select it
        if list_id in self.lists:
            self.current_list_id = list_id
            self.update_ui()
            # Auto-select the joined list in the sidebar
            list_ids = list(self.lists.keys())
            if self.current_list_id in list_ids:
                current_index = list_ids.index(self.current_list_id)
                self.lists_listbox.selection_set(current_index)
            return
        
        # List not found locally - try to fetch from server
        if not self.server_connected:
            messagebox.showerror("Error", "List not found locally. Connect to server to fetch remote lists.")
            return
        
        try:
            # Request the specific list from server
            get_request = {'method': 'get', 'subscribed_lists': [list_id]}
            self.sync_socket.send_string(json.dumps(get_request))
            response_str = self.sync_socket.recv_string()
            response = json.loads(response_str)
            
            server_lists = response.get('lists', [])
            
            # Check if server has this list
            found_list = None
            for lst in server_lists:
                if lst['id'] == list_id:
                    found_list = lst
                    break
            
            if not found_list:
                messagebox.showerror("Error", f"List ID '{list_id}' not found on server.")
                return
            
            # Add the list locally
            state = found_list['state']
            server_items = state.get('items', {})
            
            converted_items = {}
            for item_id, item in server_items.items():
                converted_items[item_id] = {
                    'name': item.get('name'),
                    'target': item.get('target', {'P': {}, 'N': {}}),
                    'acquired': item.get('acquired', {'P': {}, 'N': {}}),
                    'target_qty': item.get('target_qty', self._compute_counter_value(item.get('target'))),
                    'acquired_qty': item.get('acquired_qty', self._compute_counter_value(item.get('acquired'))),
                    'timestamp': item.get('timestamp', 0)
                }
            
            self.lists[list_id] = {
                'name': state.get('name', ''),
                'name_timestamp': state.get('name_timestamp', 0),
                'items': converted_items
            }
            
            self.save_data()
            
            # Select the newly joined list
            self.current_list_id = list_id
            self.update_ui()
            
            # Auto-select in sidebar
            list_ids = list(self.lists.keys())
            if self.current_list_id in list_ids:
                current_index = list_ids.index(self.current_list_id)
                self.lists_listbox.selection_set(current_index)
            
            messagebox.showinfo("Success", f"Joined list '{state.get('name', list_id)}' from server")
            
        except zmq.error.Again:
            messagebox.showerror("Error", "Server timeout. Please try again.")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to fetch list from server: {e}")

    # Item management
    def add_item(self):
        if not self.current_list_id:
            messagebox.showerror("Error", "No list selected")
            return
        
        # Get item name from entry field, default to "New Item" if empty
        item_name = self.new_item_entry.get().strip()
        if not item_name:
            item_name = "New Item"
        
        current_time = time.time()
        
        # Check if item with same name already exists and is visible
        existing_item = self.lists[self.current_list_id]['items'].get(item_name)
        if existing_item and self._is_item_visible(existing_item):
            messagebox.showerror("Error", f"Item '{item_name}' already exists in this list")
            return
        
        # Create new item (even if there's a removed item with same name)
        # New created_at ensures it's treated as a new item
        self.lists[self.current_list_id]['items'][item_name] = {
            'name': item_name,
            # CRDT state for target (P = positive increments, N = negative/decrements)
            'target': {'P': {self.replica_id: 1}, 'N': {}},
            # CRDT state for acquired
            'acquired': {'P': {}, 'N': {}},
            # Computed values for display
            'target_qty': 1,
            'acquired_qty': 0,
            'created_at': current_time,
            'removed_at': None,
            'last_modified': current_time,
            'timestamp': current_time
        }
        
        # Clear the entry field after adding
        self.new_item_entry.delete(0, tk.END)
        
        self.save_data()
        self.update_items_tree()

    def update_item(self):
        if not (self.current_list_id and self.selected_item_id):
            return
        try:
            new_target = int(self.target_qty_entry.get())
            new_acquired = int(self.acquired_qty_entry.get())
        except ValueError:
            messagebox.showerror("Error", "Quantities must be integers")
            return
        
        current_item = self.lists[self.current_list_id]['items'][self.selected_item_id]
        old_target = current_item.get('target_qty', 0)
        old_acquired = current_item.get('acquired_qty', 0)
        
        # Calculate deltas
        target_delta = new_target - old_target
        acquired_delta = new_acquired - old_acquired
        
        # Get or initialize CRDT state
        target_state = current_item.get('target', {'P': {}, 'N': {}})
        acquired_state = current_item.get('acquired', {'P': {}, 'N': {}})
        
        # Apply deltas to CRDT state using this replica's ID
        if target_delta > 0:
            target_state['P'][self.replica_id] = target_state['P'].get(self.replica_id, 0) + target_delta
        elif target_delta < 0:
            target_state['N'][self.replica_id] = target_state['N'].get(self.replica_id, 0) + abs(target_delta)
        
        if acquired_delta > 0:
            acquired_state['P'][self.replica_id] = acquired_state['P'].get(self.replica_id, 0) + acquired_delta
        elif acquired_delta < 0:
            acquired_state['N'][self.replica_id] = acquired_state['N'].get(self.replica_id, 0) + abs(acquired_delta)
        
        # Update item with new CRDT state and computed values
        current_time = time.time()
        self.lists[self.current_list_id]['items'][self.selected_item_id] = {
            'name': current_item['name'],
            'target': target_state,
            'acquired': acquired_state,
            'target_qty': new_target,
            'acquired_qty': new_acquired,
            'created_at': current_item.get('created_at', current_time),
            'removed_at': current_item.get('removed_at'),  # Preserve removal state
            'last_modified': current_time,  # Update modification time
            'timestamp': current_time
        }
        
        self.save_data()
        self.update_items_tree()

    def delete_item(self):
        if not (self.current_list_id and self.selected_item_id):
            return
        
        # Mark item as removed instead of deleting (tombstone)
        current_item = self.lists[self.current_list_id]['items'].get(self.selected_item_id)
        if current_item:
            current_time = time.time()
            current_item['removed_at'] = current_time
            # Don't update last_modified here - we want removal to win unless there's a later edit
        
        self.save_data()
        self.update_items_tree()
        self.clear_edit_fields()

    # Entry helper methods for increment/decrement buttons
    def increase_target_entry(self):
        try:
            current_val = int(self.target_qty_entry.get() or "0")
            self.target_qty_entry.delete(0, tk.END)
            self.target_qty_entry.insert(0, str(current_val + 1))
        except ValueError:
            self.target_qty_entry.delete(0, tk.END)
            self.target_qty_entry.insert(0, "1")

    def decrease_target_entry(self):
        try:
            current_val = int(self.target_qty_entry.get() or "0")
            new_val = max(0, current_val - 1)  # Don't go below 0
            self.target_qty_entry.delete(0, tk.END)
            self.target_qty_entry.insert(0, str(new_val))
        except ValueError:
            self.target_qty_entry.delete(0, tk.END)
            self.target_qty_entry.insert(0, "0")

    def increase_acquired_entry(self):
        try:
            current_val = int(self.acquired_qty_entry.get() or "0")
            self.acquired_qty_entry.delete(0, tk.END)
            self.acquired_qty_entry.insert(0, str(current_val + 1))
        except ValueError:
            self.acquired_qty_entry.delete(0, tk.END)
            self.acquired_qty_entry.insert(0, "1")

    def decrease_acquired_entry(self):
        try:
            current_val = int(self.acquired_qty_entry.get() or "0")
            new_val = max(0, current_val - 1)  # Don't go below 0
            self.acquired_qty_entry.delete(0, tk.END)
            self.acquired_qty_entry.insert(0, str(new_val))
        except ValueError:
            self.acquired_qty_entry.delete(0, tk.END)
            self.acquired_qty_entry.insert(0, "0")

    # UI updates
    def on_list_select(self, event):
        selection = self.lists_listbox.curselection()
        if selection:
            # Get the list ID from the selected item
            selected_index = selection[0]
            list_ids = list(self.lists.keys())
            if selected_index < len(list_ids):
                self.current_list_id = list_ids[selected_index]
                self.update_items_tree()
                self.clear_edit_fields()
                # Update the current list info display
                self.current_id_label.config(text=self.current_list_id)
                self.list_name_label.config(text=self.lists[self.current_list_id]['name'])

    def on_item_select(self, event):
        selected = self.items_tree.selection()
        if selected:
            self.selected_item_id = selected[0]
            item = self.lists[self.current_list_id]['items'][self.selected_item_id]
            self.item_name_label.config(text=item['name'])
            self.target_qty_entry.delete(0, tk.END)
            self.target_qty_entry.insert(0, str(item['target_qty']))
            self.acquired_qty_entry.delete(0, tk.END)
            self.acquired_qty_entry.insert(0, str(item['acquired_qty']))
        else:
            self.clear_edit_fields()

    def clear_edit_fields(self):
        self.item_name_label.config(text="")
        self.target_qty_entry.delete(0, tk.END)
        self.acquired_qty_entry.delete(0, tk.END)
        self.selected_item_id = None

    def update_ui(self):
        # Update lists sidebar
        self.lists_listbox.delete(0, tk.END)
        list_ids = list(self.lists.keys())
        for list_id in list_ids:
            list_name = self.lists[list_id].get('name', 'Unnamed List')
            # Show list name with truncated ID for better readability
            display_text = f"{list_name} ({list_id[:8]}...)"
            self.lists_listbox.insert(tk.END, display_text)
        
        # Select current list in sidebar if it exists
        if self.current_list_id and self.current_list_id in list_ids:
            current_index = list_ids.index(self.current_list_id)
            self.lists_listbox.selection_set(current_index)
        
        # Update current list info
        if self.current_list_id:
            self.current_id_label.config(text=self.current_list_id)
            self.list_name_label.config(text=self.lists[self.current_list_id]['name'])
        else:
            self.current_id_label.config(text="")
            self.list_name_label.config(text="")
        
        self.update_items_tree()
        self.clear_edit_fields()

    def update_items_tree(self):
        # Guardar a seleção atual antes de atualizar
        current_selection = self.selected_item_id
        
        self.items_tree.delete(*self.items_tree.get_children())
        if self.current_list_id:
            # Collect visible items
            visible_items = []
            for item_id, item in self.lists[self.current_list_id]['items'].items():
                # Filter out removed items
                if not self._is_item_visible(item):
                    continue
                
                # Support both local UI format and server CRDT format
                name = item.get('name')
                acquired = item.get('acquired_qty', item.get('acquired', 0))
                target = item.get('target_qty', item.get('desired', 1))
                
                visible_items.append((item_id, name, acquired, target))
            
            # Sort items alphabetically by name (case-insensitive)
            visible_items.sort(key=lambda x: x[1].lower() if x[1] else '')
            
            # Insert sorted items into tree
            for item_id, name, acquired, target in visible_items:
                self.items_tree.insert('', tk.END, iid=item_id, values=(
                    name, acquired, target
                ))
            
            # Restaurar a seleção se o item ainda existir e estiver visível
            if current_selection and current_selection in self.lists[self.current_list_id]['items']:
                item = self.lists[self.current_list_id]['items'][current_selection]
                if self._is_item_visible(item):
                    self.items_tree.selection_set(current_selection)
                    self.items_tree.focus(current_selection)

if __name__ == "__main__":
    root = tk.Tk()
    app = ShoppingListApp(root)
    root.mainloop()
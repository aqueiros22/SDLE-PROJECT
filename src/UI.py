import tkinter as tk
from tkinter import ttk, messagebox
import uuid
import json
import os

class ShoppingListApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Local-First Shopping List")
        self.data_file = "shopping_lists.json"
        self.lists = self.load_data()
        self.current_list_id = None
        self.selected_item_id = None

        # Main UI logic
        self.build_ui()
        self.update_ui()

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
        self.lists[self.current_list_id] = {'name': 'New List', 'items': {}}
        self.save_data()
        self.update_ui()

    def join_list(self):
        list_id = self.list_id_entry.get().strip()
        if list_id in self.lists:
            self.current_list_id = list_id
            self.update_ui()
        else:
            messagebox.showerror("Error", "List ID not found")

    def update_list_name(self):
        if self.current_list_id:
            name = self.list_name_entry.get().strip()
            if name:
                self.lists[self.current_list_id]['name'] = name
                self.save_data()
                self.update_ui()

    # Item management
    def add_item(self):
        if not self.current_list_id:
            messagebox.showerror("Error", "No list selected")
            return
        item_id = str(uuid.uuid4())
        self.lists[self.current_list_id]['items'][item_id] = {
            'name': 'New Item', 'target_qty': 1, 'acquired_qty': 0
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
                'acquired_qty': int(self.acquired_qty_entry.get())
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

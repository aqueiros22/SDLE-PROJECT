import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from storage import LocalStorage, ShoppingList, Item
from lww_sync import SyncClient

try:
    import ttkbootstrap as tb
except Exception:
    tb = None

def ThemedButton(parent, *args, **kwargs):
    bootstyle = kwargs.pop("bootstyle", None)
    if tb is not None:
        return tb.Button(parent, *args, bootstyle=bootstyle, **kwargs)
    return ttk.Button(parent, *args, **kwargs)


class ShoppingApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Local Shopping Lists")
        self.geometry("980x560")

        self.store = LocalStorage()
        self.current_list_id = self.store.get_selected_list_id()
        # networking: REQ for sync, SUB for near real-time updates
        self.sync = SyncClient(self.store)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._apply_styles()
        self._build_ui()
        self._refresh_lists()
        if self.current_list_id is None:
            created = self.store.create_list("My First List")
            self.current_list_id = created.id
        self._select_list(self.current_list_id)
        # initial sync of current list (best-effort)
        try:
            if self.current_list_id:
                self.sync.sync_list(self.current_list_id)
        except Exception:
            pass
        # schedule background sync for all lists (useful after offline periods)
        try:
            for lst in self.store.all_lists():
                self.sync.schedule_sync(lst.id)
        except Exception:
            pass
        # refresh UI on remote updates
        self.sync.add_update_callback(lambda: self._on_remote_update())

    def _on_close(self):
        try:
            self.sync.close()
        except Exception:
            pass
        self.destroy()

    # --- sync helpers ---
    def _sync_async(self, list_id: str | None):
        if not list_id:
            return
        def run():
            try:
                self.status_var.set("Syncing…")
                self.sync.sync_list(list_id)
            finally:
                # keep status but will be quickly replaced by _refresh_items updates
                self.after(0, lambda: self.status_var.set(""))
        import threading
        threading.Thread(target=run, name="UI-Sync", daemon=True).start()

    def _apply_styles(self):
        if tb is not None:
            style = tb.Style("darkly")
        else:
            style = ttk.Style(self)
            try:
                style.theme_use('clam')
            except Exception:
                pass
        self.style = style
        style.configure('Treeview', rowheight=26)
        style.configure('TButton', padding=(8, 4))
        style.configure('TLabel', padding=(2, 2))
        style.configure('Treeview.Heading', font=("TkDefaultFont", 10, 'bold'))

    def _set_theme(self, name: str):
        if tb is not None:
            try:
                self.style.theme_use(name)
            except Exception:
                pass


    def _build_ui(self):
        self.columnconfigure(0, weight=0)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        left = ttk.Frame(self)
        left.grid(row=0, column=0, sticky="nsw", padx=8, pady=8)

        ttk.Label(left, text="Lists").grid(row=0, column=0, columnspan=3, sticky="w")
        self.listbox = tk.Listbox(left, width=28, height=22)
        self.listbox.grid(row=1, column=0, columnspan=3, sticky="nsw")
        self.listbox.bind("<<ListboxSelect>>", self._on_list_selected)

        ttk.Button(left, text="New", command=self._new_list).grid(row=2, column=0, pady=(6,0), sticky="ew")
        ttk.Button(left, text="Rename", command=self._rename_list).grid(row=2, column=1, pady=(6,0), sticky="ew")
        ttk.Button(left, text="Delete", command=self._delete_list).grid(row=2, column=2, pady=(6,0), sticky="ew")

        # connection toggle row
        self._online = True
        self.conn_btn = ttk.Button(left, text="Go Offline", command=self._toggle_connection)
        self.conn_btn.grid(row=3, column=0, columnspan=3, pady=(8,0), sticky="ew")

        menubar = tk.Menu(self)
        view_menu = tk.Menu(menubar, tearoff=False)
        if tb is not None:
            view_menu.add_command(label="Darkly (dark)", command=lambda: self._set_theme("darkly"))
            view_menu.add_command(label="Minty (light)", command=lambda: self._set_theme("minty"))
            
        else:
            view_menu.add_command(label="Use default theme", command=lambda: None)
        menubar.add_cascade(label="View", menu=view_menu)
        self.config(menu=menubar)

        # Right pane - items
        right = ttk.Frame(self)
        right.grid(row=0, column=1, sticky="nsew", padx=8, pady=8)
        right.columnconfigure(0, weight=1)
        right.rowconfigure(2, weight=1)

        self.list_name_var = tk.StringVar(value="")
        name_row = ttk.Frame(right)
        name_row.grid(row=0, column=0, sticky="ew")
        ttk.Label(name_row, text="List:").pack(side=tk.LEFT)
        ttk.Label(name_row, textvariable=self.list_name_var, font=("TkDefaultFont", 11, "bold")).pack(side=tk.LEFT, padx=(6,0))

        add_row = ttk.Frame(right)
        add_row.grid(row=1, column=0, sticky="ew", pady=(6,6))
        ttk.Label(add_row, text="Item:").pack(side=tk.LEFT)
        self.item_name = ttk.Entry(add_row, width=30)
        self.item_name.pack(side=tk.LEFT, padx=(6,12))
        ttk.Label(add_row, text="Target qty:").pack(side=tk.LEFT)
        self.target_qty = tk.Spinbox(add_row, from_=1, to=999, width=5)
        self.target_qty.delete(0, tk.END)
        self.target_qty.insert(0, "1")
        self.target_qty.pack(side=tk.LEFT, padx=(6,12))
        ThemedButton(add_row, text="Add", command=self._add_item, bootstyle="success").pack(side=tk.LEFT)

        columns = ("name", "target", "acquired_qty", "acquired")
        tree_container = ttk.Frame(right)
        tree_container.grid(row=2, column=0, sticky="nsew")
        tree_container.columnconfigure(0, weight=1)
        tree_container.rowconfigure(0, weight=1)

        self.tree = ttk.Treeview(tree_container, columns=columns, show="headings", selectmode="browse")
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.heading("name", text="Item")
        self.tree.heading("target", text="Target")
        self.tree.heading("acquired_qty", text="Acquired qty")
        self.tree.heading("acquired", text="Acquired?")
        self.tree.column("name", stretch=True, width=320)
        self.tree.column("target", width=80, anchor="center")
        self.tree.column("acquired_qty", width=110, anchor="center")
        self.tree.column("acquired", width=90, anchor="center")

        vsb = ttk.Scrollbar(tree_container, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.grid(row=0, column=1, sticky="ns")

        btns = ttk.Frame(right)
        btns.grid(row=3, column=0, sticky="ew", pady=(6,0))
        ThemedButton(btns, text="Toggle acquired", command=self._toggle_acquired, bootstyle="info").pack(side=tk.LEFT)
        ThemedButton(btns, text="Inc qty", command=lambda: self._bump_qty(+1), bootstyle="primary").pack(side=tk.LEFT, padx=(8,0))
        ThemedButton(btns, text="Dec qty", command=lambda: self._bump_qty(-1), bootstyle="secondary").pack(side=tk.LEFT, padx=(8,0))
        ThemedButton(btns, text="Delete item", command=self._delete_item, bootstyle="danger").pack(side=tk.LEFT, padx=(8,0))

        self.status_var = tk.StringVar(value="")
        status = ttk.Label(self, textvariable=self.status_var, anchor="w")
        status.grid(row=1, column=0, columnspan=2, sticky="ew", padx=8, pady=(0,6))

    # ---------- helpers ----------
    def _refresh_lists(self):
        self.listbox.delete(0, tk.END)
        self._lists_cache = self.store.all_lists()
        for lst in self._lists_cache:
            self.listbox.insert(tk.END, f"{lst.name} ({lst.id[:6]})")

    def _select_list(self, list_id: str | None):
        self.current_list_id = list_id
        self.store.set_selected_list(list_id)
        self._refresh_lists()
        idx = 0
        if list_id:
            for i, lst in enumerate(self._lists_cache):
                if lst.id == list_id:
                    idx = i
                    break
        if self._lists_cache:
            self.listbox.selection_clear(0, tk.END)
            self.listbox.selection_set(idx)
            self.listbox.activate(idx)
        self._refresh_items()

    def _current_list(self) -> ShoppingList | None:
        if not self.current_list_id:
            return None
        return self.store.get_list(self.current_list_id)

    def _refresh_items(self):
        self.tree.delete(*self.tree.get_children())
        lst = self._current_list()
        if not lst:
            self.list_name_var.set("<no list>")
            return
        self.list_name_var.set(lst.name)
        acquired_count = 0
        for it in lst.items:
            if getattr(it, 'deleted', False):
                continue
            is_done = bool(it.acquired or (it.acquired_qty >= it.target_qty))
            tags = ("acquired",) if is_done else ("pending",)
            if is_done:
                acquired_count += 1
            self.tree.insert(
                "",
                tk.END,
                iid=it.id,
                values=(it.name, it.target_qty, it.acquired_qty, "Yes" if is_done else "No"),
                tags=tags,
            )
        try:
            self.tree.tag_configure("acquired", foreground="#2e7d32") 
            self.tree.tag_configure("pending", foreground="#FF0000")
        except Exception:
            pass
        total = len(lst.items)
        self.status_var.set(f"Items: {total}  |  Acquired: {acquired_count}")

    # ---------- list actions ----------
    def _on_list_selected(self, _evt=None):
        sel = self.listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if 0 <= idx < len(self._lists_cache):
            lid = self._lists_cache[idx].id
            self._select_list(lid)
            # schedule sync on selection to push/pull latest if needed
            try:
                self.sync.schedule_sync(lid)
            except Exception:
                pass

    def _toggle_connection(self):
        if self._online:
            # disable network
            try:
                self.sync.disable()
            except Exception:
                pass
            self._online = False
            self.conn_btn.configure(text="Go Online")
            self.status_var.set("Offline (changes queued)")
        else:
            try:
                self.sync.enable()
            except Exception:
                pass
            self._online = True
            self.conn_btn.configure(text="Go Offline")
            self.status_var.set("Reconnecting & flushing pending…")
            # optional immediate async push of current list
            if self.current_list_id:
                self._sync_async(self.current_list_id)

    def _new_list(self):
        name = simpledialog.askstring("New list", "List name:", parent=self)
        if not name:
            return
        lst = self.store.create_list(name)
        self._select_list(lst.id)
        self._sync_async(lst.id)

    def _rename_list(self):
        lst = self._current_list()
        if not lst:
            return
        new_name = simpledialog.askstring("Rename list", "New name:", initialvalue=lst.name, parent=self)
        if not new_name:
            return
        self.store.rename_list(lst.id, new_name)
        self._refresh_lists()
        self._refresh_items()
        self._sync_async(lst.id)

    def _delete_list(self):
        lst = self._current_list()
        if not lst:
            return
        if not messagebox.askyesno("Delete list", f"Delete '{lst.name}'?"):
            return
        # Mark remote deletion and sync, then remove locally
        try:
            self.store.tombstone_list(lst.id)
            self._sync_async(lst.id)
        except Exception:
            pass
        self.store.delete_list(lst.id)
        remain = self.store.all_lists()
        next_id = remain[0].id if remain else None
        self._select_list(next_id)

    # ---------- item actions ----------
    def _add_item(self):
        lst = self._current_list()
        if not lst:
            messagebox.showerror("No list", "Please create a list first")
            return
        name = self.item_name.get().strip()
        if not name:
            return
        try:
            target = int(self.target_qty.get())
        except ValueError:
            target = 1
        it = self.store.add_item(lst.id, name=name, target_qty=max(1, target))
        self.item_name.delete(0, tk.END)
        self.target_qty.delete(0, tk.END)
        self.target_qty.insert(0, "1")
        self._refresh_items()
        # select the new row
        self.tree.selection_set(it.id)
        self.tree.see(it.id)
        # push sync on add
        try:
            self.sync.sync_list(lst.id)
        except Exception:
            pass

    def _selected_item_id(self) -> str | None:
        sel = self.tree.selection()
        return sel[0] if sel else None

    def _toggle_acquired(self):
        lst = self._current_list()
        it_id = self._selected_item_id()
        if not lst or not it_id:
            return

        curr = next((i for i in lst.items if i.id == it_id), None)
        if not curr:
            return
        target = max(1, int(curr.target_qty))
 
        if bool(curr.acquired or (curr.acquired_qty >= target)):
            new_qty = 0
        else:
            new_qty = target
        self.store.set_quantities(lst.id, it_id, acquired_qty=new_qty)
        self._refresh_items()
        self.tree.selection_set(it_id)
        self._sync_async(lst.id)

    def _bump_qty(self, delta: int):
        lst = self._current_list()
        it_id = self._selected_item_id()
        if not lst or not it_id:
            return
        # find current acquired qty
        curr = next((i for i in lst.items if i.id == it_id), None)
        if not curr:
            return
        new_qty = max(0, curr.acquired_qty + delta)
        self.store.set_quantities(lst.id, it_id, acquired_qty=new_qty)
        self._refresh_items()
        self.tree.selection_set(it_id)
        self._sync_async(lst.id)

    def _delete_item(self):
        lst = self._current_list()
        it_id = self._selected_item_id()
        if not lst or not it_id:
            return

        item_vals = self.tree.item(it_id, 'values') if self.tree.exists(it_id) else None
        item_name = item_vals[0] if item_vals else "this item"
        if not messagebox.askyesno("Delete item", f"Delete '{item_name}'?"):
            return
        try:
            self.store.delete_item(lst.id, it_id)
            # after tombstone, push sync so other replicas remove
            self._sync_async(lst.id)
        except Exception:
            pass
        self._refresh_items()

    # called from SUB thread via callback; schedule on Tk thread
    def _on_remote_update(self):
        try:
            self.after(0, self._refresh_after_remote)
        except Exception:
            pass

    def _refresh_after_remote(self):
        # refresh lists and items; preserve current selection
        curr = self.current_list_id
        self._refresh_lists()
        if curr:
            self._select_list(curr)


if __name__ == "__main__":
    app = ShoppingApp()
    app.mainloop()

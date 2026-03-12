"""
photo_gig_manager.py
--------------------
A GUI app for photographers to:
  1. Add photographer names + emails
  2. Add event names
  3. Define subfolders to create inside each photographer's folder
  4. Preview the setup, then create Dropbox folders and send share invites

Each user enters and saves their own Dropbox access token via the Settings tab.
The token is saved to a local config file (config.json) in the same folder as
this script — it never needs to be hardcoded or shared.

Requirements:
  pip install dropbox

Setup:
  1. Run: python photo_gig_manager.py
  2. Go to the Settings tab and paste in your Dropbox access token
  3. Click Save Token — you only need to do this once
"""

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import dropbox
from dropbox.exceptions import ApiError, AuthError
from dropbox.sharing import MemberSelector, AddMember, AccessLevel
import threading
import time
import json
import os

# ─────────────────────────────────────────────
# Config file path — same folder as this script
# Stores the user's Dropbox token between sessions
# ─────────────────────────────────────────────
SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(SCRIPT_DIR, "config.json")

# Root folder in Dropbox where all gig folders will be created
DROPBOX_ROOT = "/Photography Gigs"

# Characters that Dropbox does not allow in folder names
INVALID_CHARS = r'\/:*?"<>|'

# ─────────────────────────────────────────────
# Config helpers — read/write the config.json file
# ─────────────────────────────────────────────
def load_config():
    """Read config.json and return its contents as a dict. Returns {} if missing."""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_config(data):
    """Write a dict to config.json."""
    with open(CONFIG_FILE, "w") as f:
        json.dump(data, f, indent=2)


# ─────────────────────────────────────────────
# Color palette — change these to restyle the whole app
# ─────────────────────────────────────────────
BG_DARK       = "#1e1f22"   # Main window background
BG_PANEL      = "#2b2d30"   # Tab/panel background
BG_INPUT      = "#3c3f41"   # Entry fields and listboxes
BG_LOG        = "#141416"   # Log/preview background
FG_WHITE      = "#f0f0f0"   # Primary text
FG_DIM        = "#9da0a3"   # Dimmed/secondary text
FG_LOG        = "#c8c8c8"   # Log text
FG_GREEN      = "#6abf69"   # Success indicators
FG_RED        = "#e06c6c"   # Error indicators
BTN_BLUE      = "#1f5a8a"   # Primary action buttons
BTN_BLUE_HOV  = "#26709e"   # Hover state for blue buttons
BTN_GREY      = "#333538"   # Neutral/secondary buttons
BTN_RED       = "#6b1f1f"   # Destructive buttons (remove)
BTN_ORANGE    = "#7a4010"   # Warning-level buttons (reset)
BTN_GREEN     = "#1a5c2a"   # Save/confirm buttons
TAB_ACTIVE    = "#1f5a8a"   # Active tab highlight
TAB_INACTIVE  = "#2b2d30"   # Inactive tab background
BORDER        = "#45474a"   # Subtle borders/separators


# ─────────────────────────────────────────────
# Helper: Input sanitization
# Checks a folder name for characters Dropbox won't accept
# ─────────────────────────────────────────────
def find_invalid_chars(name):
    return [c for c in INVALID_CHARS if c in name]


# ─────────────────────────────────────────────
# Helper: Styled button factory
# Uses tk.Label instead of tk.Button — macOS overrides tk.Button colors,
# but cannot override Label background colors.
# ─────────────────────────────────────────────
def make_button(parent, text, command, bg=BTN_BLUE, font_size=10, bold=False, padx=14, pady=6):
    weight = "bold" if bold else "normal"
    hover_map = {
        BTN_BLUE:   BTN_BLUE_HOV,
        BTN_GREY:   "#444649",
        BTN_RED:    "#882626",
        BTN_ORANGE: "#9a5018",
        BTN_GREEN:  "#236b33",
    }
    hover_color = hover_map.get(bg, BTN_BLUE_HOV)

    btn = tk.Label(
        parent, text=text,
        bg=bg, fg=FG_WHITE,
        cursor="hand2",
        padx=padx, pady=pady,
        font=("Helvetica Neue", font_size, weight)
    )
    btn.bind("<Button-1>", lambda e: command())
    btn.bind("<Enter>",    lambda e: btn.config(bg=hover_color))
    btn.bind("<Leave>",    lambda e: btn.config(bg=bg))
    return btn


# ─────────────────────────────────────────────
# Helper: Section label with a subtle divider line
# ─────────────────────────────────────────────
def make_section_label(parent, text):
    frame = tk.Frame(parent, bg=BG_PANEL)
    frame.pack(fill="x", padx=20, pady=(14, 4))
    tk.Label(frame, text=text, bg=BG_PANEL, fg=FG_DIM,
             font=("Helvetica Neue", 9, "bold")).pack(anchor="w")
    tk.Frame(frame, bg=BORDER, height=1).pack(fill="x", pady=(3, 0))


# ─────────────────────────────────────────────
# Helper: Create a Dropbox folder if it doesn't exist
# ─────────────────────────────────────────────
def create_folder_if_missing(dbx, path, log):
    try:
        dbx.files_create_folder_v2(path)
        log(f"  ✅ Created: {path}")
        return True
    except ApiError as e:
        if e.error.is_path() and e.error.get_path().is_conflict():
            log(f"  ℹ️  Already exists (skipping): {path}")
            return True
        else:
            log(f"  ❌ Failed to create {path}: {e}")
            return False


# ─────────────────────────────────────────────
# Helper: Share a Dropbox folder with a photographer (editor access)
# Handles both immediate and async responses from Dropbox
# ─────────────────────────────────────────────
def share_folder_with_email(dbx, path, email, log):
    try:
        launch_result = dbx.sharing_share_folder(path)

        if launch_result.is_complete():
            shared_folder_id = launch_result.get_complete().shared_folder_id
        else:
            job_id = launch_result.get_async_job_id()
            log(f"  ⏳ Waiting for Dropbox to finish sharing...")
            while True:
                job_status = dbx.sharing_check_share_job_status(job_id)
                if job_status.is_complete():
                    shared_folder_id = job_status.get_complete().shared_folder_id
                    break
                elif job_status.is_failed():
                    log(f"  ❌ Dropbox failed to share: {path}")
                    return False
                time.sleep(2)

        member = AddMember(
            member=MemberSelector.email(email),
            access_level=AccessLevel.editor
        )
        dbx.sharing_add_folder_member(shared_folder_id, [member])
        log(f"  ✅ Invite sent → {email}")
        return True

    except ApiError as e:
        error_str = str(e)
        if "already_shared" in error_str or "already_a_member" in error_str:
            log(f"  ℹ️  {email} already has access (skipping invite)")
            return True
        else:
            log(f"  ❌ Failed to share {path} with {email}: {e}")
            return False


# ─────────────────────────────────────────────
# Main GUI Application
# ─────────────────────────────────────────────
class PhotoGigManager(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("📷 Photo Gig Manager")
        self.geometry("680x720")
        self.resizable(False, False)
        self.configure(bg=BG_DARK)

        # Internal data
        self.photographers = []
        self.events        = []
        self.subfolders    = []
        self._running      = False

        # Load saved token from config file on startup
        config = load_config()
        self._access_token = config.get("dropbox_token", "")

        self._build_ui()

        # If no token is saved yet, open the Settings tab automatically
        # so the user knows where to go first
        if not self._access_token:
            self.notebook.select(4)  # Settings is the 5th tab (index 4)

    # ──────────────────────────────────────────
    # Build the top-level tabbed layout
    # ──────────────────────────────────────────
    def _build_ui(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TNotebook", background=BG_DARK, borderwidth=0,
                        tabmargins=[0, 0, 0, 0])
        style.configure("TNotebook.Tab", background=TAB_INACTIVE, foreground=FG_DIM,
                        padding=[16, 8], font=("Helvetica Neue", 10))
        style.map("TNotebook.Tab",
                  background=[("selected", TAB_ACTIVE)],
                  foreground=[("selected", FG_WHITE)])

        # ── Top toolbar ──
        toolbar = tk.Frame(self, bg=BG_DARK)
        toolbar.pack(fill="x", padx=12, pady=(8, 0))
        tk.Label(toolbar, text="📷 Photo Gig Manager",
                 bg=BG_DARK, fg=FG_WHITE,
                 font=("Helvetica Neue", 13, "bold")).pack(side="left")
        make_button(toolbar, "↺  New Gig", self._reset_all,
                    bg=BTN_ORANGE, font_size=9).pack(side="right")

        tk.Frame(self, bg=BORDER, height=1).pack(fill="x", pady=(6, 0))

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)

        # Tab 1: Photographers
        tab1 = tk.Frame(self.notebook, bg=BG_PANEL)
        self.notebook.add(tab1, text="  👤  Photographers  ")
        self._build_photographers_tab(tab1)

        # Tab 2: Events
        tab2 = tk.Frame(self.notebook, bg=BG_PANEL)
        self.notebook.add(tab2, text="  🎉  Events  ")
        self._build_events_tab(tab2)

        # Tab 3: Subfolders
        tab3 = tk.Frame(self.notebook, bg=BG_PANEL)
        self.notebook.add(tab3, text="  📂  Subfolders  ")
        self._build_subfolders_tab(tab3)

        # Tab 4: Preview & Run
        tab4 = tk.Frame(self.notebook, bg=BG_PANEL)
        self.notebook.add(tab4, text="  🚀  Preview & Run  ")
        self._build_run_tab(tab4)

        # Tab 5: Settings
        tab5 = tk.Frame(self.notebook, bg=BG_PANEL)
        self.notebook.add(tab5, text="  ⚙️  Settings  ")
        self._build_settings_tab(tab5)

    # ──────────────────────────────────────────
    # Reset: clear all gig data for a fresh start
    # ──────────────────────────────────────────
    def _reset_all(self):
        if not messagebox.askyesno(
            "Start New Gig?",
            "This will clear all photographers, events, and subfolders.\n\nAre you sure?"
        ):
            return

        self.photographers.clear()
        self.events.clear()
        self.subfolders.clear()

        self.photo_listbox.delete(0, tk.END)
        self.event_listbox.delete(0, tk.END)
        self.subfolder_listbox.delete(0, tk.END)

        self.photo_name_entry.delete(0, tk.END)
        self.photo_email_entry.delete(0, tk.END)
        self.event_entry.delete(0, tk.END)
        self.subfolder_entry.delete(0, tk.END)

        self._set_text(self.preview_text, "")
        self._set_text(self.log_text, "")
        self._log("New gig started — all fields cleared.")

    # ──────────────────────────────────────────
    # TAB 1: Photographers
    # ──────────────────────────────────────────
    def _build_photographers_tab(self, parent):
        entry_style = {"bg": BG_INPUT, "fg": FG_WHITE, "insertbackground": FG_WHITE,
                       "relief": "flat", "font": ("Helvetica Neue", 11),
                       "highlightthickness": 1, "highlightbackground": BORDER,
                       "highlightcolor": BTN_BLUE}

        make_section_label(parent, "PHOTOGRAPHER DETAILS")

        tk.Label(parent, text="Name", bg=BG_PANEL, fg=FG_DIM,
                 font=("Helvetica Neue", 10)).pack(anchor="w", padx=22)
        self.photo_name_entry = tk.Entry(parent, width=44, **entry_style)
        self.photo_name_entry.pack(padx=20, pady=(2, 10), ipady=5)

        tk.Label(parent, text="Dropbox Email", bg=BG_PANEL, fg=FG_DIM,
                 font=("Helvetica Neue", 10)).pack(anchor="w", padx=22)
        self.photo_email_entry = tk.Entry(parent, width=44, **entry_style)
        self.photo_email_entry.pack(padx=20, pady=(2, 10), ipady=5)

        btn_row = tk.Frame(parent, bg=BG_PANEL)
        btn_row.pack(padx=20, pady=(0, 10), anchor="w")
        make_button(btn_row, "+ Add Photographer", self._add_photographer).pack(side="left")

        make_section_label(parent, "ADDED PHOTOGRAPHERS")

        self.photo_listbox = tk.Listbox(
            parent, width=56, height=10, bg=BG_INPUT, fg=FG_WHITE, relief="flat",
            font=("Helvetica Neue", 10), selectbackground=BTN_BLUE,
            selectforeground=FG_WHITE, highlightthickness=1, highlightbackground=BORDER,
            activestyle="none", borderwidth=0)
        self.photo_listbox.pack(padx=20, pady=(4, 8))

        make_button(parent, "x  Remove Selected", self._remove_photographer,
                    bg=BTN_RED, font_size=9).pack(anchor="w", padx=20)

    def _add_photographer(self):
        name  = self.photo_name_entry.get().strip()
        email = self.photo_email_entry.get().strip()
        if not name or not email:
            messagebox.showwarning("Missing Info", "Please enter both a name and email.")
            return
        if "@" not in email:
            messagebox.showwarning("Invalid Email", "That doesn't look like a valid email.")
            return
        bad = find_invalid_chars(name)
        if bad:
            messagebox.showwarning("Invalid Characters",
                f"Photographer name contains characters not allowed in folder names:\n"
                f"  {'  '.join(bad)}\n\nPlease remove them and try again.")
            return
        for p in self.photographers:
            if p["email"].lower() == email.lower():
                messagebox.showwarning("Duplicate", f"{email} is already added.")
                return
        self.photographers.append({"name": name, "email": email})
        self.photo_listbox.insert(tk.END, f"  {name}  ·  {email}")
        self.photo_name_entry.delete(0, tk.END)
        self.photo_email_entry.delete(0, tk.END)

    def _remove_photographer(self):
        selected = self.photo_listbox.curselection()
        if not selected:
            return
        index = selected[0]
        self.photographers.pop(index)
        self.photo_listbox.delete(index)

    # ──────────────────────────────────────────
    # TAB 2: Events
    # ──────────────────────────────────────────
    def _build_events_tab(self, parent):
        entry_style = {"bg": BG_INPUT, "fg": FG_WHITE, "insertbackground": FG_WHITE,
                       "relief": "flat", "font": ("Helvetica Neue", 11),
                       "highlightthickness": 1, "highlightbackground": BORDER,
                       "highlightcolor": BTN_BLUE}

        make_section_label(parent, "EVENT NAME")

        tk.Label(parent, text="Event Name", bg=BG_PANEL, fg=FG_DIM,
                 font=("Helvetica Neue", 10)).pack(anchor="w", padx=22)
        self.event_entry = tk.Entry(parent, width=44, **entry_style)
        self.event_entry.pack(padx=20, pady=(2, 10), ipady=5)

        btn_row = tk.Frame(parent, bg=BG_PANEL)
        btn_row.pack(padx=20, pady=(0, 10), anchor="w")
        make_button(btn_row, "+ Add Event", self._add_event).pack(side="left")

        make_section_label(parent, "ADDED EVENTS")

        self.event_listbox = tk.Listbox(
            parent, width=56, height=10, bg=BG_INPUT, fg=FG_WHITE, relief="flat",
            font=("Helvetica Neue", 10), selectbackground=BTN_BLUE,
            selectforeground=FG_WHITE, highlightthickness=1, highlightbackground=BORDER,
            activestyle="none", borderwidth=0)
        self.event_listbox.pack(padx=20, pady=(4, 8))

        make_button(parent, "x  Remove Selected", self._remove_event,
                    bg=BTN_RED, font_size=9).pack(anchor="w", padx=20)

    def _add_event(self):
        name = self.event_entry.get().strip()
        if not name:
            messagebox.showwarning("Missing Info", "Please enter an event name.")
            return
        if name in self.events:
            messagebox.showwarning("Duplicate", f"'{name}' is already added.")
            return
        bad = find_invalid_chars(name)
        if bad:
            messagebox.showwarning("Invalid Characters",
                f"Event name contains characters not allowed in folder names:\n"
                f"  {'  '.join(bad)}\n\nPlease remove them and try again.")
            return
        self.events.append(name)
        self.event_listbox.insert(tk.END, f"  {name}")
        self.event_entry.delete(0, tk.END)

    def _remove_event(self):
        selected = self.event_listbox.curselection()
        if not selected:
            return
        index = selected[0]
        self.events.pop(index)
        self.event_listbox.delete(index)

    # ──────────────────────────────────────────
    # TAB 3: Subfolders
    # ──────────────────────────────────────────
    def _build_subfolders_tab(self, parent):
        entry_style = {"bg": BG_INPUT, "fg": FG_WHITE, "insertbackground": FG_WHITE,
                       "relief": "flat", "font": ("Helvetica Neue", 11),
                       "highlightthickness": 1, "highlightbackground": BORDER,
                       "highlightcolor": BTN_BLUE}

        make_section_label(parent, "SUBFOLDER NAME")

        tk.Label(parent,
                 text="These subfolders will be created inside every photographer's folder.",
                 bg=BG_PANEL, fg=FG_DIM, font=("Helvetica Neue", 9),
                 wraplength=500, justify="left").pack(anchor="w", padx=22, pady=(0, 8))

        tk.Label(parent, text="Subfolder Name  (e.g. RAW, Edited, Delivered)",
                 bg=BG_PANEL, fg=FG_DIM,
                 font=("Helvetica Neue", 10)).pack(anchor="w", padx=22)
        self.subfolder_entry = tk.Entry(parent, width=44, **entry_style)
        self.subfolder_entry.pack(padx=20, pady=(2, 10), ipady=5)

        btn_row = tk.Frame(parent, bg=BG_PANEL)
        btn_row.pack(padx=20, pady=(0, 10), anchor="w")
        make_button(btn_row, "+ Add Subfolder", self._add_subfolder).pack(side="left", padx=(0, 8))
        make_button(btn_row, "Clear All", self._clear_subfolders,
                    bg=BTN_GREY, font_size=9).pack(side="left")

        make_section_label(parent, "ADDED SUBFOLDERS")

        self.subfolder_listbox = tk.Listbox(
            parent, width=56, height=10, bg=BG_INPUT, fg=FG_WHITE, relief="flat",
            font=("Helvetica Neue", 10), selectbackground=BTN_BLUE,
            selectforeground=FG_WHITE, highlightthickness=1, highlightbackground=BORDER,
            activestyle="none", borderwidth=0)
        self.subfolder_listbox.pack(padx=20, pady=(4, 8))

        make_button(parent, "x  Remove Selected", self._remove_subfolder,
                    bg=BTN_RED, font_size=9).pack(anchor="w", padx=20)

    def _add_subfolder(self):
        name = self.subfolder_entry.get().strip()
        if not name:
            messagebox.showwarning("Missing Info", "Please enter a subfolder name.")
            return
        if name in self.subfolders:
            messagebox.showwarning("Duplicate", f"'{name}' is already added.")
            return
        bad = find_invalid_chars(name)
        if bad:
            messagebox.showwarning("Invalid Characters",
                f"Subfolder name contains characters not allowed in folder names:\n"
                f"  {'  '.join(bad)}\n\nPlease remove them and try again.")
            return
        self.subfolders.append(name)
        self.subfolder_listbox.insert(tk.END, f"  {name}")
        self.subfolder_entry.delete(0, tk.END)

    def _remove_subfolder(self):
        selected = self.subfolder_listbox.curselection()
        if not selected:
            return
        index = selected[0]
        self.subfolders.pop(index)
        self.subfolder_listbox.delete(index)

    def _clear_subfolders(self):
        self.subfolders.clear()
        self.subfolder_listbox.delete(0, tk.END)

    # ──────────────────────────────────────────
    # TAB 4: Preview & Run
    # ──────────────────────────────────────────
    def _build_run_tab(self, parent):
        btn_row = tk.Frame(parent, bg=BG_PANEL)
        btn_row.pack(pady=(18, 8), padx=20, anchor="w")
        make_button(btn_row, "Preview Setup", self._show_preview,
                    bg=BTN_GREY).pack(side="left", padx=(0, 10))
        self._run_btn = make_button(btn_row, "Create Folders & Send Invites",
                                    self._confirm_and_run, bold=True)
        self._run_btn.pack(side="left")

        make_section_label(parent, "FOLDER PREVIEW")
        self.preview_text = scrolledtext.ScrolledText(
            parent, width=74, height=9, bg=BG_LOG, fg=FG_LOG,
            font=("Courier New", 9), relief="flat", state="disabled",
            borderwidth=0, highlightthickness=1, highlightbackground=BORDER)
        self.preview_text.pack(padx=20, pady=(4, 6))

        make_section_label(parent, "STATUS LOG")
        self.log_text = scrolledtext.ScrolledText(
            parent, width=74, height=10, bg=BG_LOG, fg=FG_LOG,
            font=("Courier New", 9), relief="flat", state="disabled",
            borderwidth=0, highlightthickness=1, highlightbackground=BORDER)
        self.log_text.pack(padx=20, pady=(4, 10))

    def _show_preview(self):
        if not self.photographers:
            messagebox.showwarning("No Photographers", "Add at least one photographer first.")
            return
        if not self.events:
            messagebox.showwarning("No Events", "Add at least one event first.")
            return
        lines = ["Dropbox folder structure that will be created:\n"]
        lines.append(f"{DROPBOX_ROOT}/")
        for event in self.events:
            lines.append(f"  └── {event}/")
            for p in self.photographers:
                lines.append(f"        └── {p['name']}/  <- invite -> {p['email']}")
                for sub in self.subfolders:
                    lines.append(f"              └── {sub}/")
        if not self.subfolders:
            lines.append("\n  (No subfolders defined - only photographer folders will be created.)")
        lines.append("\nReady? Click 'Create Folders & Send Invites' to proceed.")
        self._set_text(self.preview_text, "\n".join(lines))

    def _confirm_and_run(self):
        if self._running:
            return
        if not self._access_token:
            messagebox.showerror(
                "No Token Saved",
                "No Dropbox token found.\n\n"
                "Go to the Settings tab, paste your token, and click Save Token."
            )
            self.notebook.select(4)
            return
        if not self.photographers or not self.events:
            messagebox.showwarning("Missing Data",
                                   "You need at least one photographer and one event.")
            return
        n_photographers = len(self.photographers)
        n_events        = len(self.events)
        n_subfolders    = len(self.subfolders)
        sub_note = f"{n_subfolders} subfolder(s) per photographer" if n_subfolders else "no subfolders"
        confirmed = messagebox.askyesno(
            "Confirm Setup",
            f"Ready to create folders and send invites?\n\n"
            f"  • {n_photographers} photographer(s)\n"
            f"  • {n_events} event(s)\n"
            f"  • {sub_note}\n\n"
            f"Dropbox invites will be sent immediately.\nProceed?"
        )
        if confirmed:
            self._run()

    def _run(self):
        """Kick off Dropbox work on a background thread to keep the UI responsive."""
        self._running = True
        self._run_btn.config(bg=BTN_GREY, text="⏳ Running...")
        self._set_text(self.log_text, "")
        thread = threading.Thread(target=self._run_worker, daemon=True)
        thread.start()

    def _run_worker(self):
        """
        Runs on a background thread — all UI updates go through self.after()
        which is the thread-safe way to update tkinter widgets.
        """
        try:
            self._log("Connecting to Dropbox...")
            try:
                dbx = dropbox.Dropbox(self._access_token)
                account = dbx.users_get_current_account()
                self._log(f"✅ Connected as: {account.email}\n")
            except AuthError:
                self._log(
                    "❌ Authentication failed.\n\n"
                    "Your token may have expired. Go to Settings,\n"
                    "generate a new token from the Dropbox Developer\n"
                    "Console, paste it in, and click Save Token."
                )
                return
            except Exception as e:
                self._log(f"❌ Could not connect: {e}")
                return

            create_folder_if_missing(dbx, DROPBOX_ROOT, self._log)

            for event in self.events:
                self._log(f"\n📁 Event: {event}")
                event_path = f"{DROPBOX_ROOT}/{event}"
                create_folder_if_missing(dbx, event_path, self._log)

                for p in self.photographers:
                    photographer_path = f"{event_path}/{p['name']}"
                    self._log(f"  👤 {p['name']}")
                    success = create_folder_if_missing(dbx, photographer_path, self._log)
                    if success:
                        share_folder_with_email(dbx, photographer_path, p["email"], self._log)
                        for sub in self.subfolders:
                            sub_path = f"{photographer_path}/{sub}"
                            create_folder_if_missing(dbx, sub_path, self._log)

            self._log("\n✅ All done!")

        finally:
            self.after(0, self._run_complete)

    def _run_complete(self):
        self._running = False
        self._run_btn.config(bg=BTN_BLUE, text="Create Folders & Send Invites")

    # ──────────────────────────────────────────
    # TAB 5: Settings
    # ──────────────────────────────────────────
    def _build_settings_tab(self, parent):
        entry_style = {"bg": BG_INPUT, "fg": FG_WHITE, "insertbackground": FG_WHITE,
                       "relief": "flat", "font": ("Helvetica Neue", 11),
                       "highlightthickness": 1, "highlightbackground": BORDER,
                       "highlightcolor": BTN_BLUE}

        make_section_label(parent, "DROPBOX ACCESS TOKEN")

        # Instructions block
        instructions = (
            "Each user needs their own Dropbox access token. To get yours:\n\n"
            "  1. Go to dropbox.com/developers/apps\n"
            "  2. Create a new app → Scoped Access → Full Dropbox\n"
            "  3. Under Permissions, enable:\n"
            "       files.content.write  /  files.content.read  /  sharing.write\n"
            "  4. Under Settings → OAuth 2 → Generated Access Token, click Generate\n"
            "  5. Paste the token below and click Save Token"
        )
        tk.Label(parent, text=instructions, bg=BG_PANEL, fg=FG_DIM,
                 font=("Helvetica Neue", 10), justify="left",
                 wraplength=580).pack(anchor="w", padx=22, pady=(4, 14))

        tk.Label(parent, text="Access Token", bg=BG_PANEL, fg=FG_DIM,
                 font=("Helvetica Neue", 10)).pack(anchor="w", padx=22)

        # Token entry — show="•" masks the token like a password field
        self.token_entry = tk.Entry(parent, width=60, show="•", **entry_style)
        self.token_entry.pack(padx=20, pady=(2, 4), ipady=5)

        # Pre-fill the field if a token is already saved
        if self._access_token:
            self.token_entry.insert(0, self._access_token)

        # Status label — shows feedback after saving or testing
        self._token_status = tk.Label(parent, text="", bg=BG_PANEL,
                                       font=("Helvetica Neue", 10))
        self._token_status.pack(anchor="w", padx=22, pady=(2, 10))

        # Update status label based on whether a token is already loaded
        if self._access_token:
            self._set_token_status("Token loaded from config.json", ok=True)
        else:
            self._set_token_status("No token saved yet — paste yours above", ok=False)

        # Buttons row
        btn_row = tk.Frame(parent, bg=BG_PANEL)
        btn_row.pack(padx=20, pady=(0, 10), anchor="w")
        make_button(btn_row, "💾  Save Token", self._save_token,
                    bg=BTN_GREEN).pack(side="left", padx=(0, 10))
        make_button(btn_row, "🔗  Test Connection", self._test_token,
                    bg=BTN_GREY).pack(side="left")

        make_section_label(parent, "ABOUT CONFIG FILE")

        tk.Label(parent,
                 text=f"Your token is saved to:  config.json  (in the same folder as this script)\n\n"
                      f"This file is local to your machine and is not shared with anyone.\n"
                      f"Make sure config.json is listed in your .gitignore if you push to GitHub.",
                 bg=BG_PANEL, fg=FG_DIM, font=("Helvetica Neue", 10),
                 justify="left", wraplength=580).pack(anchor="w", padx=22, pady=(4, 0))

    def _set_token_status(self, message, ok=True):
        """Update the status label under the token field with colour-coded feedback."""
        color = FG_GREEN if ok else FG_RED
        self._token_status.config(text=message, fg=color)

    def _save_token(self):
        """Save the entered token to config.json and update the in-memory token."""
        token = self.token_entry.get().strip()
        if not token:
            self._set_token_status("Token field is empty — nothing saved.", ok=False)
            return

        # Save to config file
        config = load_config()
        config["dropbox_token"] = token
        save_config(config)

        # Update the in-memory token so the rest of the app picks it up immediately
        self._access_token = token
        self._set_token_status("✅ Token saved to config.json", ok=True)

    def _test_token(self):
        """
        Try connecting to Dropbox with the currently entered token.
        Gives immediate feedback without needing to run a full gig setup.
        """
        token = self.token_entry.get().strip()
        if not token:
            self._set_token_status("Paste a token first before testing.", ok=False)
            return

        self._set_token_status("Testing connection...", ok=True)
        self.update_idletasks()

        # Run the test on a background thread so the UI doesn't freeze
        def _test_worker():
            try:
                dbx     = dropbox.Dropbox(token)
                account = dbx.users_get_current_account()
                # Schedule the UI update back on the main thread
                self.after(0, lambda: self._set_token_status(
                    f"✅ Connected as: {account.email}", ok=True))
            except AuthError:
                self.after(0, lambda: self._set_token_status(
                    "❌ Invalid token — authentication failed.", ok=False))
            except Exception as e:
                self.after(0, lambda: self._set_token_status(
                    f"❌ Connection error: {e}", ok=False))

        threading.Thread(target=_test_worker, daemon=True).start()

    # ──────────────────────────────────────────
    # Utilities
    # ──────────────────────────────────────────
    def _log(self, message):
        """Thread-safe log append — routes to main thread via self.after()."""
        def _update():
            self.log_text.config(state="normal")
            self.log_text.insert(tk.END, message + "\n")
            self.log_text.see(tk.END)
            self.log_text.config(state="disabled")
        self.after(0, _update)

    def _set_text(self, widget, text):
        """Replace all content in a scrolled text widget."""
        widget.config(state="normal")
        widget.delete("1.0", tk.END)
        widget.insert(tk.END, text)
        widget.config(state="disabled")


# ─────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────
if __name__ == "__main__":
    app = PhotoGigManager()
    app.mainloop()

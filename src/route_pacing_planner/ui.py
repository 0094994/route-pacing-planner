"""The window and tray icon. The only module that uses the shared tray wrapper."""
from __future__ import annotations

import sys
import threading
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .shared import single_instance
from .shared.tray import Dispatcher, MenuEntry, Tray

from . import planner, store
from .activity import load_activity
from .gpx import load_route
from .pacing import HEAT, RECOMMENDED_KM, RECOMMENDED_RUNS, Run
from .units import IMPERIAL, METRIC, UNITS

MODES = (("interval", "Every … {}"), ("distances", "At these {}"), ("legs", "Leg lengths"),
         ("file", "GPX waypoints"), ("typed", "Coordinates"))
ACTIVITY_TYPES = [("Activities", "*.fit *.tcx *.gpx *.zip"), ("All files", "*.*")]


class App:
    def __init__(self, root, config, runs_path=None):
        self.root = root
        self.route, self.parts, self.result = None, [], None
        self.split_notes = []
        self.runs = []                  # (description, run)
        self.climbs, self.stops = {}, {}
        self.runs_path = runs_path or store.default_path()
        self.prefs_path = Path(self.runs_path).with_name("prefs.json")
        self.units = METRIC
        self.fade_value = config.fade_percent_per_km / 100     # exact, per km
        self.mode_buttons = {}
        root.title("Route Pacing Planner")
        root.geometry("1100x700")
        root.minsize(900, 560)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)
        self._inputs(config)
        self._table()
        self._footer()
        self._restore_runs()
        self.set_units(store.load_units(self.prefs_path), save=False)

    # layout
    def _inputs(self, config):
        top = ttk.Frame(self.root, padding=8)
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)

        route = ttk.LabelFrame(top, text="1. Route and splits", padding=8)
        route.grid(row=0, column=0, sticky="nsew")
        ttk.Button(route, text="Open GPX route…", command=self.open_route).grid(row=0, column=0, sticky="w")
        self.route_info = ttk.Label(route, text="No route yet", wraplength=250)
        self.route_info.grid(row=0, column=1, columnspan=2, sticky="w", padx=8)
        self.mode = tk.StringVar(value="interval")
        for i, (value, label) in enumerate(MODES):
            button = ttk.Radiobutton(route, text=label.format("km"), value=value, variable=self.mode,
                                     command=self._mode_changed)
            button.grid(row=1 + i // 3, column=i % 3, sticky="w")
            self.mode_buttons[value] = (button, label)
        self.split_text = tk.Text(route, width=38, height=3)
        self.split_text.grid(row=3, column=0, columnspan=3, sticky="ew", pady=4)
        self.split_hint = ttk.Label(route, text="")
        self.split_hint.grid(row=4, column=0, columnspan=2, sticky="w")
        ttk.Button(route, text="Split route", command=self.split_route).grid(row=4, column=2, sticky="e")
        self.split_texts = {"interval": f"{config.split_km:g}"}    # what was typed, per mode
        self.shown_mode = None
        self._mode_changed()

        runs = ttk.LabelFrame(top, text="2. Recent runs", padding=8)
        runs.grid(row=0, column=1, sticky="nsew", padx=8)
        runs.columnconfigure(0, weight=1)
        ttk.Label(runs, text=f"Best with {RECOMMENDED_RUNS} recent runs of {RECOMMENDED_KM:g} km "
                             "(20 miles) or more.").grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Label(runs, text=RUN_ADVICE, wraplength=400, justify="left").grid(
            row=6, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.run_list = tk.Listbox(runs, height=4, exportselection=False)
        self.run_list.grid(row=1, column=0, columnspan=4, sticky="nsew", pady=4)
        ttk.Button(runs, text="Add files…", command=self.add_files).grid(row=2, column=0, sticky="w")
        ttk.Button(runs, text="Remove", command=self.remove_run).grid(row=2, column=3, sticky="e")
        manual = ttk.Frame(runs)
        manual.grid(row=3, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.manual, self.manual_labels = [], []
        for label, width in (("Time h:mm:ss", 8), ("km", 6), ("Climb m", 6)):
            text = ttk.Label(manual, text=label)
            text.pack(side="left", padx=(0, 3))
            self.manual_labels.append(text)
            entry = ttk.Entry(manual, width=width)
            entry.pack(side="left", padx=(0, 8))
            self.manual.append(entry)
        ttk.Button(runs, text="Add typed run", command=self.add_manual).grid(row=4, column=0, sticky="w", pady=(4, 0))
        hot = ttk.Frame(runs)
        hot.grid(row=5, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Label(hot, text="Heat on the selected run").pack(side="left", padx=(0, 6))
        self.run_heat = ttk.Combobox(hot, values=list(HEAT), width=9, state="readonly")
        self.run_heat.pack(side="left")
        self.run_heat.bind("<<ComboboxSelected>>", lambda _: self.set_run_heat())
        self.run_list.bind("<<ListboxSelect>>", lambda _: self._run_selected())
        self.run_list.bind("<Button-1>", self._box_clicked)
        self.use_run = tk.BooleanVar(value=True)
        ttk.Checkbutton(hot, text="Use this run", variable=self.use_run,
                        command=lambda: self.set_use(self.use_run.get())).pack(side="left", padx=(12, 0))

        options = ttk.LabelFrame(top, text="3. Plan", padding=8)
        options.grid(row=0, column=2, sticky="nsew")
        self.fade_label = ttk.Label(options, text="Fade % per km")
        self.fade_label.grid(row=0, column=0, sticky="w")
        self.fade = ttk.Entry(options, width=16)
        self.fade.insert(0, f"{config.fade_percent_per_km:g}")
        self.fade.grid(row=0, column=1, sticky="w", pady=2)
        ttk.Label(options, text=FADE_HINT, wraplength=250, justify="left").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(0, 4))
        fields = []
        for row, label in ((2, "Start date"), (3, "Start time")):
            ttk.Label(options, text=label).grid(row=row, column=0, sticky="w")
            entry = ttk.Entry(options, width=16)
            entry.grid(row=row, column=1, sticky="w", pady=2)
            fields.append(entry)
        self.date, self.start = fields
        ttk.Label(options, text="DD/MM/YYYY and HH:MM. Both add night.").grid(
            row=4, column=0, columnspan=2, sticky="w")
        ttk.Label(options, text="Safety margin %").grid(row=5, column=0, sticky="w")
        self.margin = ttk.Entry(options, width=16)
        self.margin.insert(0, "0")
        self.margin.grid(row=5, column=1, sticky="w", pady=2)
        ttk.Label(options, text="Heat on the day").grid(row=6, column=0, sticky="w")
        self.heat = ttk.Combobox(options, values=list(HEAT), width=13, state="readonly")
        self.heat.set("Cool")
        self.heat.grid(row=6, column=1, sticky="w", pady=2)
        ttk.Button(options, text="Make plan", command=self.make_plan).grid(row=7, column=0, sticky="w", pady=6)
        self.export_button = ttk.Button(options, text="Export CSV…", command=self.export, state="disabled")
        self.export_button.grid(row=7, column=1, sticky="w")
        ttk.Button(options, text="Help", command=self.show_help).grid(row=8, column=0, sticky="w")
        choice = ttk.Frame(options)
        choice.grid(row=8, column=1, sticky="w")
        self.unit_choice = tk.StringVar(value="metric")
        for name, label in (("metric", "km"), ("imperial", "miles")):
            ttk.Radiobutton(choice, text=label, value=name, variable=self.unit_choice,
                            command=lambda: self.set_units(UNITS[self.unit_choice.get()])).pack(side="left")

    def _table(self):
        frame = ttk.Frame(self.root, padding=(8, 0))
        frame.grid(row=1, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        self.table = ttk.Treeview(frame, columns=planner.COLUMNS, show="headings", selectmode="browse")
        for i, name in enumerate(planner.COLUMNS):
            self.table.heading(name, text=name)
            self.table.column(name, width=200 if i == 0 else 80, anchor="w" if i == 0 else "e")
        self.table.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.table.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.bind("<<TreeviewSelect>>", self._row_selected)

    def _footer(self):
        bottom = ttk.Frame(self.root, padding=8)
        bottom.grid(row=2, column=0, sticky="ew")
        edit = ttk.Frame(bottom)
        edit.pack(fill="x")
        ttk.Label(edit, text="Selected segment:  stop at end (minutes)").pack(side="left")
        self.stop_entry = ttk.Entry(edit, width=7)
        self.stop_entry.pack(side="left", padx=4)
        self.climb_label = ttk.Label(edit, text="climb (m)")
        self.climb_entry = ttk.Entry(edit, width=7)
        self.apply_button = ttk.Button(edit, text="Apply", command=self.apply_row)
        self.apply_button.pack(side="left", padx=4)     # the climb box goes before this when needed
        for entry in (self.stop_entry, self.climb_entry):
            entry.bind("<Return>", lambda _: self.apply_row())
        self.summary = ttk.Label(bottom, text="", font=("TkDefaultFont", 11, "bold"))
        self.summary.pack(anchor="w", pady=(6, 0))
        self.notes = ttk.Label(bottom, text=planner.CAUTION, wraplength=1060, justify="left")
        self.notes.pack(anchor="w")

    # units
    def _fade_text(self, per_km):
        return f"{round(self.units.fade(per_km) * 100, 3):g}"

    def _read_fade(self):
        """The fade per km. An untouched box keeps its exact value, despite rounding in miles."""
        text = self.fade.get().strip()
        if text != self._fade_text(self.fade_value):
            self.fade_value = planner.parse_number(text, "Fade") / 100 / self.units.km_per
        return self.fade_value

    def _describe_route(self):
        u = self.units
        heights = (f"{u.h(self.route.gain_m):.0f} {u.height} climb" if self.route.has_elevation
                   else "no heights: enter climb per segment below")
        self.route_info.configure(text=f"{self.route_name}\n{u.d(self.route.length_km):.2f} {u.dist}, {heights}")

    def set_units(self, units, save=True):
        """Switch what is shown and typed. What is already in the boxes keeps its meaning."""
        old = self.units
        self.unit_choice.set(units.name)
        if units is old:
            return
        try:
            self._read_fade()
        except ValueError:
            pass                                   # leave a mistyped fade for Make plan to report

        def convert(text, to_old, to_new, places=2):
            try:
                return f"{round(to_new(to_old(float(text))), places):g}"
            except ValueError:
                return text

        def distances(text):
            if text in ("10", "5") and text == ("10" if old is METRIC else "5"):
                return "5" if units is IMPERIAL else "10"      # the usual split, not 6.21
            return ", ".join(convert(p, old.km, units.d) for p in text.replace(",", " ").split())

        if self.shown_mode not in (None, "file"):
            self.split_texts[self.shown_mode] = self.split_text.get("1.0", "end").strip()
        for mode in ("interval", "distances", "legs"):
            if mode in self.split_texts:
                self.split_texts[mode] = distances(self.split_texts[mode])
        for entry, to_old, to_new in ((self.manual[1], old.km, units.d), (self.manual[2], old.m, units.h)):
            text = entry.get()
            entry.delete(0, "end")
            entry.insert(0, convert(text, to_old, to_new))

        self.units = units
        self.shown_mode = None                     # redraw the split box from what we just converted
        self._mode_changed()
        for button, label in self.mode_buttons.values():
            button.configure(text=label.format(units.dist))
        self.manual_labels[1].configure(text=units.dist)
        self.manual_labels[2].configure(text=f"Climb {units.height}")
        self.climb_label.configure(text=f"climb ({units.height})")
        self.fade_label.configure(text=f"Fade % per {units.word}")
        self.fade.delete(0, "end")
        self.fade.insert(0, self._fade_text(self.fade_value))
        for column, heading in zip(planner.COLUMNS, planner.columns(units)):
            self.table.heading(column, text=heading)
        runs, self.runs = self.runs, []
        self.run_list.delete(0, "end")
        for run in runs:
            self._list_run(run)
        self.run_heat.set("")
        if self.route:
            self._describe_route()
        if self.result:
            self.make_plan()
        elif self.parts:
            self._show_segments()
        if save:
            self._guard(lambda: store.save_units(self.prefs_path, units))

    # actions
    def _guard(self, fn):
        """Run an action, showing any input problem instead of failing silently."""
        self.root.configure(cursor="watch")
        self.root.update_idletasks()
        try:
            fn()
            return True
        except (ValueError, OSError) as e:
            messagebox.showerror("Route Pacing Planner", str(e), parent=self.root)
            return False
        finally:
            self.root.configure(cursor="")

    def _mode_changed(self):
        mode = self.mode.get()
        word = "km" if self.units is METRIC else "miles"
        hints = {"interval": f"Length of each split, in {word}", "distances": "e.g. 8.5, 17, 30",
                 "legs": "e.g. 8.5, 8.5, 13", "file": "Uses the waypoints saved in the file",
                 "typed": "One per line: name, lat, lon"}
        self.split_hint.configure(text=hints[mode])
        self.split_text.configure(state="normal")
        if self.shown_mode not in (None, "file"):
            self.split_texts[self.shown_mode] = self.split_text.get("1.0", "end").strip()
        self.split_text.delete("1.0", "end")
        self.split_text.insert("1.0", self.split_texts.get(mode, ""))
        if mode == "file":
            self.split_text.configure(state="disabled")
        self.shown_mode = mode

    def open_route(self, path=None):
        path = path or filedialog.askopenfilename(parent=self.root, title="Choose a GPX route",
                                                  filetypes=[("GPX routes", "*.gpx"), ("All files", "*.*")])
        if not path:
            return

        def load():
            self.route = load_route(path)
            self.climbs, self.stops = {}, {}
            self.parts, self.split_notes = [], []      # never keep the last route's segments
            self._clear_result()
            self.table.delete(*self.table.get_children())
            self.route_name = Path(path).name
            self._describe_route()

        if self._guard(load):
            self.split_route()
        self._show_climb_box(bool(self.route) and not self.route.has_elevation)

    def _show_climb_box(self, needed):
        """Only a route without heights needs climb typed in; otherwise the box is clutter."""
        if needed:
            self.climb_label.pack(side="left", padx=(8, 0), before=self.apply_button)
            self.climb_entry.pack(side="left", padx=4, before=self.apply_button)
        else:
            self.climb_label.pack_forget()
            self.climb_entry.pack_forget()

    def split_route(self):
        if not self.route:
            return
        mode, text = self.mode.get(), self.split_text.get("1.0", "end").strip()

        def go():
            self.parts, self.split_notes = planner.split(
                self.route, "distances" if mode == "legs" else mode, text, sequential=mode == "legs",
                units=self.units)
            self._clear_result()
            self._show_segments()

        self._guard(go)

    def _show_segments(self):
        """The segments before there is a plan: distances, climb and stops only."""
        self.table.delete(*self.table.get_children())
        for i, s in enumerate(self.parts):
            key = planner.segment_key(s)
            gain = s.gain_m if self.route.has_elevation else self.climbs.get(key)
            u = self.units
            row = [s.label, f"{u.d(s.dist_km):.2f}", f"{u.d(s.end_km):.2f}",
                   "?" if gain is None else f"{u.h(gain):.0f}",
                   "" if gain is None else f"{u.rate(gain / s.dist_km):.0f}", "", "", "", "", "",
                   planner.clock(self.stops[key]) if self.stops.get(key) else ""]
            self.table.insert("", "end", iid=str(i), values=row)
        self.notes.configure(text="\n".join([*self.split_notes, planner.CAUTION]))

    def _clear_result(self):
        self.result = None
        self.export_button.configure(state="disabled")
        self.summary.configure(text="")

    def add_files(self, paths=None):
        paths = paths or filedialog.askopenfilenames(parent=self.root, title="Choose recent runs",
                                                     filetypes=ACTIVITY_TYPES)
        for path in paths:
            def load():
                a = load_activity(path)
                self._add_run(Run(a.moving_s, a.dist_km, a.gain_m, a.start, a.night_factor,
                                  afternoon=a.afternoon, own_fade=a.fade))
                if a.warnings:
                    messagebox.showwarning("Check this run", "\n".join(a.warnings), parent=self.root)
            self._guard(load)

    def add_manual(self):
        def go():
            time, km, climb = (e.get() for e in self.manual)
            run = Run(planner.parse_duration(time), self.units.km(planner.parse_number(km, "Distance")),
                      self.units.m(planner.parse_number(climb, "Climb")))
            if run.moving_s <= 0 or run.dist_km <= 0:
                raise planner.InputError("A run needs a time and distance above zero.")
            self._add_run(run)
            for e in self.manual:
                e.delete(0, "end")

        self._guard(go)

    def _add_run(self, run):
        same = lambda r: (r.moving_s, r.dist_km, r.gain_m, r.start)
        for i, old in enumerate(self.runs):
            if same(old) == same(run):
                run = replace(run, heat=old.heat, include=old.include)      # keep what the runner told us
                if old == run:
                    return
                del self.runs[i]        # re-added with better information (e.g. darkness)
                self.run_list.delete(i)
                break
        self._list_run(run)
        self._save_runs()
        self._replan()

    def _list_run(self, run, at=None):
        when = f"{run.start:%d %b %Y}" if run.start else "Typed"
        text = (f"{'☑' if run.include else '☐'}  {when}  {self.units.d(run.dist_km):.1f} {self.units.dist}  "
                f"+{self.units.h(run.gain_m):.0f} {self.units.height}  {planner.clock(run.moving_s)}"
                + ("  · part dark" if run.night_factor > 1 else ""))
        if run.heat != "Cool":
            text += f"  · {run.heat.lower()}{'' if run.afternoon else ' (no pm running)'}"
        if run.own_fade is not None:
            own = f"{self.units.fade(run.own_fade) * 100:.1f}"
            text += f"  · fade ~{own}" if run.own_fade > 0 else "  · no fade"
        at = len(self.runs) if at is None else at
        self.runs.insert(at, run)
        self.run_list.insert(at, text)

    def _run_selected(self):
        chosen = self.run_list.curselection()
        self.run_heat.set(self.runs[chosen[0]].heat if chosen else "")
        self.use_run.set(self.runs[chosen[0]].include if chosen else True)

    def _box_clicked(self, event):
        i = self.run_list.nearest(event.y)
        box = self.run_list.bbox(i) if i >= 0 else None
        if not box or event.x > box[0] + 18 or not box[1] <= event.y <= box[1] + box[3]:
            return None
        self.run_list.selection_clear(0, "end")
        self.run_list.selection_set(i)
        self.set_use(not self.runs[i].include)
        self._run_selected()
        return "break"

    def set_use(self, use):
        self._change_selected(include=use)

    def show_help(self):
        messagebox.showinfo("How to use Route Pacing Planner", HELP, parent=self.root)

    def set_run_heat(self):
        if not self.run_list.curselection():
            self.run_heat.set("")
            return
        self._change_selected(heat=self.run_heat.get())

    def _change_selected(self, **changes):
        chosen = self.run_list.curselection()
        if not chosen:
            return
        i = chosen[0]
        run = replace(self.runs[i], **changes)
        del self.runs[i]
        self.run_list.delete(i)
        self._list_run(run, i)
        self.run_list.selection_set(i)
        self._run_selected()
        self._save_runs()
        self._replan()

    def _save_runs(self):
        self._guard(lambda: store.save_runs(self.runs_path, self.runs))

    def _restore_runs(self):
        def load():
            runs, problem = store.load_runs(self.runs_path)
            for run in runs:
                self._list_run(run)
            if problem:
                messagebox.showwarning("Route Pacing Planner", problem, parent=self.root)

        self._guard(load)

    def remove_run(self):
        for i in reversed(self.run_list.curselection()):
            del self.runs[i]
            self.run_list.delete(i)
            self._save_runs()
            self.run_heat.set("")
            self._replan()

    def _replan(self):
        """Keep a shown plan in step with its inputs."""
        if self.result is None:
            return
        self._clear_result()
        if any(r.include for r in self.runs):
            self.make_plan()
        else:
            self._show_segments()

    def _row_selected(self, _=None):
        if not self.table.selection():
            return
        key = planner.segment_key(self.parts[int(self.table.selection()[0])])
        stop = self.stops.get(key)
        self.stop_entry.delete(0, "end")
        self.stop_entry.insert(0, f"{stop / 60:g}" if stop else "")
        if not self.route.has_elevation:
            self.climb_entry.delete(0, "end")
            self.climb_entry.insert(0, f"{self.units.h(self.climbs[key]):.0f}" if key in self.climbs else "")

    def apply_row(self):
        if not self.table.selection():
            return
        i = int(self.table.selection()[0])
        key = planner.segment_key(self.parts[i])

        def go():
            stop = planner.parse_stop(self.stop_entry.get())
            text = self.climb_entry.get().strip() if not self.route.has_elevation else ""
            if text:
                self.climbs[key] = self.units.m(planner.parse_number(text, "Climb"))
            self.stops[key] = stop

        if not self._guard(go):
            return
        if self.result:
            self.make_plan()
        else:
            self._show_segments()
        following = str(min(i + 1, len(self.parts) - 1))
        self.table.selection_set(following)
        self.table.see(following)

    def make_plan(self):
        def go():
            if not self.route or not self.parts:
                raise planner.InputError("Open a route and split it first.")
            fade = self._read_fade()
            start = planner.parse_start(self.start.get())
            self.result = planner.build(self.route, self.parts, self.runs, fade,
                                        self.climbs, self.stops, start,
                                        margin=planner.parse_margin(self.margin.get()),
                                        start_date=planner.parse_date(self.date.get()),
                                        heat=self.heat.get(), units=self.units)
            self._show_result()

        if not self._guard(go):
            self._clear_result()
            if self.parts:
                self._show_segments()

    def _show_result(self):
        self.table.delete(*self.table.get_children())
        for i, row in enumerate(planner.rows(self.result)):
            self.table.insert("", "end", iid=str(i), values=row)
        last = self.result.legs[-1]
        dark = sum(leg.dark_km for leg in self.result.legs)
        r, u = self.result, self.units
        text = (f"Finish in {planner.clock(last.arrive_s)}  ·  fresh flat pace "
                f"{planner.pace(u.pace(r.base.flat_pace_s))} /{u.dist}  ·  fade {self._fade_text(r.fade)}% "
                f"per {u.word} ({r.fade_source})")
        if r.margin:
            text += f"  ·  includes {r.margin * 100:g}% safety margin"
        if r.start:
            text += f"  ·  {u.d(dark):.0f} {u.dist} in the dark"
        if r.heat != "Cool":
            text += f"  ·  {r.heat.lower()} day"
        self.summary.configure(text=text)
        self.notes.configure(text="\n".join([*self.split_notes, *self.result.warnings, planner.CAUTION]))
        self.export_button.configure(state="normal")

    def export(self, path=None):
        if not self.result:
            return
        path = path or filedialog.asksaveasfilename(parent=self.root, defaultextension=".csv",
                                                    initialfile="pacing-plan.csv",
                                                    filetypes=[("CSV", "*.csv")])
        if path:
            self._guard(lambda: planner.write_csv(path, self.result))


FADE_HINT = ("0.5 suits most (0.8 per mile). Raise it if you usually slow badly late on; lower it "
             "if you hold your pace well. A run's own figure in the list is only a rough clue.")

RUN_ADVICE = ("Untick runs that something slowed a lot more than usual (injury, illness, not finishing, "
              "walking in the heat, deep snow). Long rests, as in a backyard ultra, can skew the figures too.")

HELP = f"""1. Route and splits
Open a GPX route, choose how to split it and press Split route.

2. Recent runs
Add {RECOMMENDED_RUNS} recent runs of {RECOMMENDED_KM:g} km (20 miles) or more if you can.
{RUN_ADVICE}
Click a run's box to use it or leave it out. Set its heat if it was a warm day.

3. Plan
A start date and time add night. Heat on the day slows the afternoon.
The safety margin slows the whole plan, for example if you are not fully well.
Fade is how much you slow as the distance builds. {FADE_HINT}
Press Make plan. Click a segment to add a checkpoint stop, or its climb if the route has no heights.

Times are estimates: a finish can easily be 10% faster or slower."""


def icon_image():
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((2, 2, 62, 62), fill=(27, 94, 72, 255))
    draw.line([(10, 45), (24, 24), (34, 36), (44, 18), (55, 45)], fill="white", width=5, joint="curve")
    return img


def _start_tray(tray):
    """True only if there is a tray icon with a working menu, so it is safe to hide the window."""
    try:
        import pystray
        if not pystray.Icon.HAS_MENU:      # the bare X11 fallback: no menu, so no way to quit
            print("No tray menu on this desktop (see python3-gi and AppIndicator); "
                  "closing the window will quit.")
            return False
        if sys.platform == "win32":
            tray.start()
        else:    # on Linux the icon needs its own GLib loop, which Tk doesn't provide
            threading.Thread(target=tray.run, name="tray", daemon=True).start()
    except Exception as e:
        print(f"Tray icon unavailable: {e}")
        return False
    return True


def run(config):
    if single_instance.already_running("Local\\RoutePacingPlanner"):
        return
    root = tk.Tk()
    App(root, config)
    dispatcher = Dispatcher()

    def show():
        root.deiconify()
        root.lift()
        if sys.platform != "win32":    # GNOME ignores lift(); a moment of always-on-top works
            root.attributes("-topmost", True)
            root.after(500, lambda: root.attributes("-topmost", False))
        root.focus_force()

    def quit_app():
        tray.stop()
        root.destroy()

    tray = Tray("route-pacing-planner", "Route Pacing Planner", icon_image(),
                [MenuEntry("Open", show, default=True), MenuEntry("Quit", quit_app)], dispatcher)
    if _start_tray(tray):
        root.protocol("WM_DELETE_WINDOW", root.withdraw)
        dispatcher.attach(root)
    root.mainloop()

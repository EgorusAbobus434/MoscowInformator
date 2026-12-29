import tkinter as tk
from tkinter import colorchooser, filedialog, simpledialog, messagebox
import json
import os
import math
import base64
import tempfile
import wave
import threading
import shutil
import atexit
import time

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False

import pygame

try:
    import sounddevice as sd
    HAS_RECORDING = HAS_NUMPY
except ImportError:
    HAS_RECORDING = False

class RecordDialog(tk.Toplevel):
    def __init__(self, parent, on_finish):
        super().__init__(parent)
        self.title("Запись")
        self.configure(bg='#1e1e1e')
        self.resizable(False, False)
        self.on_finish = on_finish

        self.fs = 44100
        self.channels = 1
        self.buffer = []
        self.stream = None
        self.state = 'idle'        
        self._start_time = 0.0
        self._elapsed_base = 0.0
        self._closed = False

        self.status_var = tk.StringVar(value="Готово")
        self.timer_var = tk.StringVar(value="0.0 с")

        main = tk.Frame(self, bg='#1e1e1e', padx=20, pady=20)
        main.pack()

        tk.Label(main, textvariable=self.status_var,
                 font=('Arial', 14, 'bold'), fg='white', bg='#1e1e1e').pack(pady=(0, 4))
        tk.Label(main, textvariable=self.timer_var,
                 font=('Consolas', 24, 'bold'), fg='#5fd35f', bg='#1e1e1e').pack(pady=(0, 16))

        btn_frame = tk.Frame(main, bg='#1e1e1e')
        btn_frame.pack()

        self.record_btn = tk.Button(
            btn_frame, text="Запись", width=10,
            bg='#c0392b', fg='white', font=('Arial', 12, 'bold'),
            relief='flat', cursor='hand2', command=self.start_recording)
        self.record_btn.grid(row=0, column=0, padx=4)

        self.pause_btn = tk.Button(
            btn_frame, text="Пауза", width=10,
            bg='#d68910', fg='white', font=('Arial', 12, 'bold'),
            relief='flat', cursor='hand2', state='disabled',
            command=self.pause_recording)
        self.pause_btn.grid(row=0, column=1, padx=4)

        self.stop_btn = tk.Button(
            btn_frame, text="Стоп", width=10,
            bg='#2874a6', fg='white', font=('Arial', 12, 'bold'),
            relief='flat', cursor='hand2', state='disabled',
            command=self.stop_recording)
        self.stop_btn.grid(row=0, column=2, padx=4)

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self._center_on_parent(parent)
        self.grab_set()
        self._tick()

    def _center_on_parent(self, parent):
        self.update_idletasks()
        w, h = 360, 190
        self.geometry(f"{w}x{h}")
        px = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        py = parent.winfo_rooty() + (parent.winfo_height() - h) // 2
        self.geometry(f"+{max(0, px)}+{max(0, py)}")

    def _detect_channels(self):
        try:
            info = sd.query_devices(kind='input')
            return max(1, min(2, int(info['max_input_channels'])))
        except Exception:
            return 1

    def _audio_callback(self, indata, frames, time_info, status):
        if self._closed:
            return
        if self.state == 'recording':
            self.buffer.append(indata.copy())

    def _current_elapsed(self):
        if self.state == 'recording':
            return self._elapsed_base + (time.time() - self._start_time)
        return self._elapsed_base

    def _tick(self):
        if self._closed:
            return
        self.timer_var.set(f"{self._current_elapsed():.1f} с")
        self.after(50, self._tick)

    def _stop_stream(self):
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None

    def start_recording(self):
        if self.state == 'recording':
            return
        if self.state == 'idle':
            self.channels = self._detect_channels()
            self.buffer = []
            self._elapsed_base = 0.0
            try:
                self.stream = sd.InputStream(
                    samplerate=self.fs,
                    channels=self.channels,
                    dtype='int16',
                    callback=self._audio_callback
                )
                self.stream.start()
            except Exception as e:
                messagebox.showerror("Ошибка",
                                     f"Не удалось начать запись:\n{e}",
                                     parent=self)
                self._stop_stream()
                return
            self.state = 'recording'
            self._start_time = time.time()
            self.record_btn.config(state='disabled')
            self.pause_btn.config(state='normal', text='Пауза')
            self.stop_btn.config(state='normal')
            self.status_var.set("Идёт запись...")
        elif self.state == 'paused':
            self.state = 'recording'
            self._start_time = time.time()
            self.pause_btn.config(text='Пауза')
            self.status_var.set("Идёт запись...")

    def pause_recording(self):
        if self.state == 'recording':
            self._elapsed_base += time.time() - self._start_time
            self.state = 'paused'
            self.pause_btn.config(text='Продолжить')
            self.status_var.set("Пауза")
        elif self.state == 'paused':
            self.state = 'recording'
            self._start_time = time.time()
            self.pause_btn.config(text='Пауза')
            self.status_var.set("Идёт запись...")

    def stop_recording(self):
        if self.state == 'idle':
            return
        if self.state == 'recording':
            self._elapsed_base += time.time() - self._start_time
        self._stop_stream()
        self.state = 'idle'
        self.record_btn.config(state='normal')
        self.pause_btn.config(state='disabled', text='Пауза')
        self.stop_btn.config(state='disabled')
        self.status_var.set("Готово")

        if not self.buffer:
            messagebox.showinfo("Пусто", "Ничего не записано.", parent=self)
            self._closed = True
            self.destroy()
            return

        audio = np.concatenate(self.buffer, axis=0)
        self.buffer = []
        self._closed = True
        try:
            self.on_finish(audio, self.fs, self.channels)
        except Exception as e:
            messagebox.showerror("Ошибка",
                                 f"Не удалось сохранить:\n{e}",
                                 parent=self)
        self.destroy()

    def on_close(self):
        if self.state != 'idle':
            if not messagebox.askyesno("Закрыть",
                                       "Удалить запись?",
                                       parent=self):
                return
        self._closed = True
        self._stop_stream()
        self.state = 'idle'
        self.destroy()

class DJPad:
    def __init__(self, root):
        self.root = root
        self.root.title("Информатор автобусов")
        self.root.geometry("800x800")
        self.root.configure(bg='#1a1a1a')
        self.root.minsize(300, 300)
        
        self.audio_ok = True
        try:
            pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
            pygame.mixer.set_num_channels(64)
        except Exception as e:
            print(f"Ошибка инициализации аудио: {e}")
            self.audio_ok = False

        self.base_sound_cache = {}
        self.sound_cache = {}
        self.temp_dirs = []
        self._rec_dialog = None
        atexit.register(self._cleanup_temp)

        self.num_buttons = 16
        self.buttons_data = [self.default_button(i) for i in range(16)]
        self.button_widgets = []
        self.grid_rows = 4
        self.grid_cols = 4

        self._drag_source = None
        self._drag_start = None
        self._drag_active = False
        self._drag_target = None

        self.setup_menu()

        self.main_frame = tk.Frame(self.root, bg='#1a1a1a')
        self.main_frame.pack(fill='both', expand=True, padx=10, pady=10)
        self.main_frame.bind('<Configure>', self.on_resize)

        self.root.bind('<B1-Motion>', self._on_global_motion)
        self.root.bind('<ButtonRelease-1>', self._on_global_release)

        self.build_grid()

    def default_button(self, i):
        return {
            'name': f'Пад {i + 1}',
            'color': '#3a7ebf',
            'sound': None,
            'volume': 1.0,
        }

    def _cleanup_temp(self):
        for d in self.temp_dirs:
            try:
                shutil.rmtree(d, ignore_errors=True)
            except Exception:
                pass

    def _new_temp_dir(self):
        d = tempfile.mkdtemp(prefix='djpad_')
        self.temp_dirs.append(d)
        return d

    def _button_label(self, data):
        name = data['name']
        vol = data.get('volume', 1.0)
        if abs(vol - 1.0) > 0.005:
            return f"{name}\n{int(round(vol * 100))}%"
        return name

    def _update_button_display(self, index):
        if 0 <= index < len(self.button_widgets):
            self.button_widgets[index].config(text=self._button_label(self.buttons_data[index]))

    def setup_menu(self):
        menubar = tk.Menu(self.root)
        menu = tk.Menu(menubar, tearoff=0)
        menu.add_command(label="Количество кнопок...", command=self.change_count)
        menu.add_separator()
        menu.add_command(label="Сохранить пресет...", command=self.save_preset)
        menu.add_command(label="Загрузить пресет...", command=self.load_preset)
        menubar.add_cascade(label="Меню", menu=menu)
        self.root.config(menu=menubar)

    def calculate_grid(self):
        cols = math.ceil(math.sqrt(self.num_buttons))
        rows = math.ceil(self.num_buttons / cols)
        return rows, cols

    def build_grid(self):
        for w in self.main_frame.winfo_children():
            w.destroy()
        self.button_widgets = []

        self.grid_rows, self.grid_cols = self.calculate_grid()

        for i in range(self.num_buttons):
            data = self.buttons_data[i]
            btn = tk.Button(
                self.main_frame,
                text=self._button_label(data),
                bg=data['color'],
                fg='white',
                font=('Arial', 12, 'bold'),
                relief='flat',
                bd=0,
                highlightthickness=0,
                activebackground=data['color'],
                activeforeground='white',
                cursor='hand2',
            )
            btn.bind('<ButtonPress-1>', lambda e, i=i: self._on_button_press(e, i))
            btn.bind('<Button-3>', lambda e, i=i: self.show_context_menu(e, i))
            self.button_widgets.append(btn)

        self.root.update_idletasks()
        self.layout_buttons()

    def layout_buttons(self):
        if not self.button_widgets:
            return
        W = self.main_frame.winfo_width()
        H = self.main_frame.winfo_height()
        if W < 10 or H < 10:
            self.root.after(50, self.layout_buttons)
            return

        rows, cols = self.grid_rows, self.grid_cols
        padding = 4
        cell = min(
            (W - padding * (cols + 1)) / cols,
            (H - padding * (rows + 1)) / rows
        )
        cell = max(cell, 20)

        total_w = cols * cell + padding * (cols + 1)
        total_h = rows * cell + padding * (rows + 1)
        ox = (W - total_w) / 2
        oy = (H - total_h) / 2

        for i, btn in enumerate(self.button_widgets):
            r = i // cols
            c = i % cols
            x = ox + padding + c * (cell + padding)
            y = oy + padding + r * (cell + padding)
            btn.place(x=int(x), y=int(y), width=int(cell), height=int(cell))
            fs = max(8, min(18, int(cell / 8)))
            btn.config(font=('Arial', fs, 'bold'))

    def on_resize(self, event):
        self.layout_buttons()

    def _amplify(self, base_sound, gain):
        if not HAS_NUMPY:
            return base_sound
        try:
            import pygame.sndarray
            arr = pygame.sndarray.array(base_sound)
            orig_dtype = arr.dtype
            amp = arr.astype(np.float32) * gain
            if np.issubdtype(orig_dtype, np.integer):
                info = np.iinfo(orig_dtype)
                amp = np.clip(amp, info.min, info.max).astype(orig_dtype)
            else:
                amp = np.clip(amp, -1.0, 1.0).astype(orig_dtype)
            return pygame.sndarray.make_sound(amp)
        except Exception as e:
            print(f"Ошибка усиления: {e}")
            return base_sound

    def _get_sound(self, path, gain):
        key = (path, round(gain, 3))
        if key in self.sound_cache:
            return self.sound_cache[key]

        base = self.base_sound_cache.get(path)
        if base is None:
            base = pygame.mixer.Sound(path)
            self.base_sound_cache[path] = base

        if abs(gain - 1.0) < 0.005 or not HAS_NUMPY:
            sound = base
        else:
            sound = self._amplify(base, gain)

        self.sound_cache[key] = sound
        return sound

    def _flash_button(self, index):
        if index is None or index >= len(self.button_widgets):
            return
        btn = self.button_widgets[index]
        if not btn.winfo_exists():
            return
        btn.config(bg='#ffffff')

        def restore():
            try:
                if btn.winfo_exists():
                    btn.config(bg=self.buttons_data[index]['color'])
            except Exception:
                pass

        self.root.after(100, restore)

    def play_sound(self, index):
        data = self.buttons_data[index]
        gain = float(data.get('volume', 1.0))

        if gain <= 0:
            self._flash_button(index)
            return

        if self.audio_ok and data['sound'] and os.path.exists(data['sound']):
            try:
                sound = self._get_sound(data['sound'], gain)
                channel = pygame.mixer.Channel(index % 64)
                channel.stop()
                channel.play(sound)
            except Exception as e:
                print(f"Ошибка воспроизведения: {e}")

        self._flash_button(index)

    def _on_button_press(self, event, index):
        self._drag_source = index
        self._drag_start = (event.x_root, event.y_root)
        self._drag_active = False
        self._drag_target = None
        self.play_sound(index)

    def _on_global_motion(self, event):
        if self._drag_source is None:
            return
        if not self._drag_active:
            dx = event.x_root - self._drag_start[0]
            dy = event.y_root - self._drag_start[1]
            if dx * dx + dy * dy > 15 * 15:
                self._drag_active = True
                self._set_drag_highlight(self._drag_source, '#ffaa00')
        if self._drag_active:
            target = self._button_under_cursor(event.x_root, event.y_root)
            if target != self._drag_target:
                if self._drag_target is not None and self._drag_target != self._drag_source:
                    self._set_drag_highlight(self._drag_target, None)
                self._drag_target = target
                if target is not None and target != self._drag_source:
                    self._set_drag_highlight(target, '#5fd35f')

    def _on_global_release(self, event):
        if self._drag_source is None:
            return
        if (self._drag_active
                and self._drag_target is not None
                and self._drag_target != self._drag_source):
            self._swap_buttons(self._drag_source, self._drag_target)
        if self._drag_source is not None:
            self._set_drag_highlight(self._drag_source, None)
        if self._drag_target is not None:
            self._set_drag_highlight(self._drag_target, None)
        self._drag_source = None
        self._drag_start = None
        self._drag_active = False
        self._drag_target = None

    def _set_drag_highlight(self, index, color):
        if index is None or index >= len(self.button_widgets):
            return
        btn = self.button_widgets[index]
        if not btn.winfo_exists():
            return
        if color is None:
            btn.config(highlightthickness=0)
        else:
            btn.config(highlightthickness=3,
                       highlightbackground=color,
                       highlightcolor=color)

    def _button_under_cursor(self, x_root, y_root):
        try:
            widget = self.root.winfo_containing(x_root, y_root)
        except Exception:
            return None
        for i, btn in enumerate(self.button_widgets):
            if widget == btn:
                return i
        return None

    def _swap_buttons(self, i, j):
        if i == j:
            return
        if not (0 <= i < len(self.buttons_data)) or not (0 <= j < len(self.buttons_data)):
            return
        self.buttons_data[i], self.buttons_data[j] = self.buttons_data[j], self.buttons_data[i]
        self._update_button_display(i)
        self._update_button_display(j)
        self.button_widgets[i].config(
            bg=self.buttons_data[i]['color'],
            activebackground=self.buttons_data[i]['color']
        )
        self.button_widgets[j].config(
            bg=self.buttons_data[j]['color'],
            activebackground=self.buttons_data[j]['color']
        )

    def swap_with_button(self, index):
        total = len(self.buttons_data)
        if total < 2:
            messagebox.showinfo("Обмен",
                                "Нужно минимум 2 кнопки для обмена.",
                                parent=self.root)
            return
        current = self.buttons_data[index]['name']
        if total <= 16:
            listing = "\n".join(f"{i+1}: {self.buttons_data[i]['name']}" for i in range(total))
        else:
            listing = "\n".join(f"{i+1}: {self.buttons_data[i]['name']}" for i in range(16))
            listing += f"\n... (ещё {total - 16})"
        prompt = (
            f"Поменять Пад {index+1} ({current}) с:\n"
            f"Введите номер (1-{total}):\n\n{listing}"
        )
        target = simpledialog.askinteger(
            "Обмен с...", prompt,
            minvalue=1, maxvalue=total,
            parent=self.root
        )
        if target is not None and (target - 1) != index:
            self._swap_buttons(index, target - 1)

    def show_context_menu(self, event, index):
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Переименовать", command=lambda: self.rename_button(index))
        menu.add_command(label="Изменить цвет", command=lambda: self.change_color(index))
        menu.add_command(label="Громкость...", command=lambda: self.change_volume(index))
        menu.add_command(label="Поменять с...", command=lambda: self.swap_with_button(index))
        menu.add_separator()
        menu.add_command(label="Загрузить звук из файла...", command=lambda: self.load_sound(index))
        if HAS_RECORDING:
            menu.add_command(label="Записать звук...", command=lambda: self.record_sound(index))
        menu.add_command(label="Очистить звук", command=lambda: self.clear_sound(index))
        menu.tk_popup(event.x_root, event.y_root)

    def rename_button(self, index):
        new_name = simpledialog.askstring(
            "Переименовать", "Новое название:",
            initialvalue=self.buttons_data[index]['name'],
            parent=self.root
        )
        if new_name:
            self.buttons_data[index]['name'] = new_name
            self._update_button_display(index)

    def change_color(self, index):
        color = colorchooser.askcolor(
            color=self.buttons_data[index]['color'],
            parent=self.root
        )[1]
        if color:
            self.buttons_data[index]['color'] = color
            self.button_widgets[index].config(bg=color, activebackground=color)

    def change_volume(self, index):
        current_pct = int(round(self.buttons_data[index].get('volume', 1.0) * 100))
        hint = "Громкость (%):\n0 = без звука, 100 = обычная, 200 = двойная"
        if not HAS_NUMPY:
            hint += "\n(numpy не установлен — >100% недоступно)"
        pct = simpledialog.askfloat(
            "Громкость", hint,
            minvalue=0, maxvalue=200,
            initialvalue=current_pct,
            parent=self.root
        )
        if pct is None:
            return
        pct = max(0, min(200, pct))
        self.buttons_data[index]['volume'] = pct / 100.0
        self._update_button_display(index)

    def load_sound(self, index):
        path = filedialog.askopenfilename(
            title="Выберите звук",
            filetypes=[("Аудио", "*.wav *.mp3 *.ogg"), ("Все файлы", "*.*")],
            parent=self.root
        )
        if path:
            self.buttons_data[index]['sound'] = path

    def clear_sound(self, index):
        self.buttons_data[index]['sound'] = None
        if self.audio_ok:
            try:
                pygame.mixer.Channel(index % 64).stop()
            except Exception:
                pass

    def record_sound(self, index):
        if not HAS_RECORDING:
            messagebox.showerror("Запись",
                                 "Установите 'sounddevice' и 'numpy' для записи.")
            return
        if self._rec_dialog is not None and self._rec_dialog.winfo_exists():
            self._rec_dialog.lift()
            return
        self._rec_dialog = RecordDialog(
            self.root,
            on_finish=lambda audio, fs, ch: self._save_recording(index, audio, fs, ch)
        )

    def _save_recording(self, index, audio, fs, channels):
        tmp_dir = self._new_temp_dir()
        path = os.path.join(tmp_dir, f"rec_{index}.wav")
        with wave.open(path, 'wb') as wf:
            wf.setnchannels(channels)
            wf.setsampwidth(2)
            wf.setframerate(fs)
            wf.writeframes(audio.tobytes())
        self.buttons_data[index]['sound'] = path

    def change_count(self):
        n = simpledialog.askinteger(
            "Кнопки", "Количество кнопок:",
            minvalue=1, maxvalue=64, initialvalue=self.num_buttons,
            parent=self.root
        )
        if not n or n == self.num_buttons:
            return

        old = self.buttons_data
        self.num_buttons = n
        if n > len(old):
            self.buttons_data = old + [self.default_button(i) for i in range(len(old), n)]
        else:
            self.buttons_data = old[:n]
        self.build_grid()

    def save_preset(self):
        path = filedialog.asksaveasfilename(
            title="Сохранить пресет",
            defaultextension=".json",
            filetypes=[("Пресет DJ Pad", "*.json")],
            parent=self.root
        )
        if not path:
            return

        data = {'num_buttons': self.num_buttons, 'buttons': []}
        for b in self.buttons_data:
            entry = {
                'name': b['name'],
                'color': b['color'],
                'volume': float(b.get('volume', 1.0)),
                'sound_data': None,
                'sound_ext': None,
            }
            if b['sound'] and os.path.exists(b['sound']):
                try:
                    with open(b['sound'], 'rb') as f:
                        entry['sound_data'] = base64.b64encode(f.read()).decode('utf-8')
                    entry['sound_ext'] = os.path.splitext(b['sound'])[1]
                except Exception as e:
                    print(f"Не удалось встроить звук: {e}")
            data['buttons'].append(entry)

        try:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False)
            messagebox.showinfo("Сохранено", "Пресет успешно сохранён.")
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось сохранить: {e}")

    def load_preset(self):
        path = filedialog.askopenfilename(
            title="Загрузить пресет",
            filetypes=[("Пресет DJ Pad", "*.json"), ("Все файлы", "*.*")],
            parent=self.root
        )
        if not path:
            return

        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            self.num_buttons = int(data['num_buttons'])
            self.buttons_data = []

            for entry in data['buttons']:
                btn = {
                    'name': entry.get('name', 'Пад'),
                    'color': entry.get('color', '#3a7ebf'),
                    'volume': float(entry.get('volume', 1.0)),
                    'sound': None,
                }
                if entry.get('sound_data'):
                    tmp = self._new_temp_dir()
                    ext = entry.get('sound_ext') or '.wav'
                    spath = os.path.join(tmp, 'sound' + ext)
                    with open(spath, 'wb') as f:
                        f.write(base64.b64decode(entry['sound_data']))
                    btn['sound'] = spath
                self.buttons_data.append(btn)

            while len(self.buttons_data) < self.num_buttons:
                self.buttons_data.append(self.default_button(len(self.buttons_data)))
            self.buttons_data = self.buttons_data[:self.num_buttons]

            self.sound_cache.clear()
            self.base_sound_cache.clear()
            self.build_grid()
            messagebox.showinfo("Загружено", "Пресет успешно загружен.")
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить: {e}")


if __name__ == "__main__":
    root = tk.Tk()
    app = DJPad(root)
    root.mainloop()

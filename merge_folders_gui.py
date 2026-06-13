import os
import hashlib
import shutil
import threading
import queue
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


CHUNK_SIZE = 1024 * 1024  # 1 MB


class MergeFoldersApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Merge folders by SHA256")
        self.root.geometry("800x600")

        self.source_folders = []
        self.destination_folder = tk.StringVar()

        self.log_queue = queue.Queue()
        self.worker_thread = None
        self.stop_requested = False

        self.create_widgets()
        self.root.after(100, self.process_log_queue)

    def create_widgets(self):
        main_frame = ttk.Frame(self.root, padding=10)
        main_frame.pack(fill=tk.BOTH, expand=True)

        # Source folders
        source_frame = ttk.LabelFrame(main_frame, text="Исходные папки")
        source_frame.pack(fill=tk.BOTH, expand=False)

        self.source_listbox = tk.Listbox(source_frame, height=6)
        self.source_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(5, 0), pady=5)

        source_buttons = ttk.Frame(source_frame)
        source_buttons.pack(side=tk.RIGHT, fill=tk.Y, padx=5, pady=5)

        ttk.Button(source_buttons, text="Добавить папку", command=self.add_source_folder).pack(fill=tk.X, pady=2)
        ttk.Button(source_buttons, text="Удалить выбранную", command=self.remove_source_folder).pack(fill=tk.X, pady=2)
        ttk.Button(source_buttons, text="Очистить", command=self.clear_source_folders).pack(fill=tk.X, pady=2)

        # Destination folder
        destination_frame = ttk.LabelFrame(main_frame, text="Папка назначения")
        destination_frame.pack(fill=tk.X, pady=(10, 0))

        destination_entry = ttk.Entry(destination_frame, textvariable=self.destination_folder)
        destination_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(5, 0), pady=5)

        ttk.Button(destination_frame, text="Выбрать", command=self.select_destination_folder).pack(
            side=tk.RIGHT, padx=5, pady=5
        )

        # Options info
        info_text = (
            "Скрипт сохраняет структуру подпапок. "
            "Дубликаты определяются по SHA256. "
            "Если имя занято, но файл другой, будет добавлено _1, _2 и т.д."
        )
        ttk.Label(main_frame, text=info_text, wraplength=760).pack(fill=tk.X, pady=(10, 0))

        # Progress
        progress_frame = ttk.LabelFrame(main_frame, text="Прогресс")
        progress_frame.pack(fill=tk.X, pady=(10, 0))

        self.progress = ttk.Progressbar(progress_frame, mode="indeterminate")
        self.progress.pack(fill=tk.X, padx=5, pady=5)

        self.status_label = ttk.Label(progress_frame, text="Ожидание запуска")
        self.status_label.pack(fill=tk.X, padx=5, pady=(0, 5))

        # Log
        log_frame = ttk.LabelFrame(main_frame, text="Лог")
        log_frame.pack(fill=tk.BOTH, expand=True, pady=(10, 0))

        self.log_text = tk.Text(log_frame, height=15, state=tk.DISABLED, wrap=tk.WORD)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(5, 0), pady=5)

        scrollbar = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 5), pady=5)

        self.log_text.configure(yscrollcommand=scrollbar.set)

        # Action buttons
        action_frame = ttk.Frame(main_frame)
        action_frame.pack(fill=tk.X, pady=(10, 0))

        self.start_button = ttk.Button(action_frame, text="Начать объединение", command=self.start_merge)
        self.start_button.pack(side=tk.LEFT)

        self.stop_button = ttk.Button(action_frame, text="Остановить", command=self.request_stop, state=tk.DISABLED)
        self.stop_button.pack(side=tk.LEFT, padx=(10, 0))

    def add_source_folder(self):
        folder = filedialog.askdirectory(title="Выберите исходную папку")
        if folder and folder not in self.source_folders:
            self.source_folders.append(folder)
            self.source_listbox.insert(tk.END, folder)

    def remove_source_folder(self):
        selected = self.source_listbox.curselection()
        if not selected:
            return

        index = selected[0]
        self.source_listbox.delete(index)
        del self.source_folders[index]

    def clear_source_folders(self):
        self.source_folders.clear()
        self.source_listbox.delete(0, tk.END)

    def select_destination_folder(self):
        folder = filedialog.askdirectory(title="Выберите папку назначения")
        if folder:
            self.destination_folder.set(folder)

    def log(self, message):
        self.log_queue.put(("log", message))

    def set_status(self, message):
        self.log_queue.put(("status", message))

    def process_log_queue(self):
        try:
            while True:
                message_type, message = self.log_queue.get_nowait()

                if message_type == "log":
                    self.log_text.configure(state=tk.NORMAL)
                    self.log_text.insert(tk.END, message + "\n")
                    self.log_text.see(tk.END)
                    self.log_text.configure(state=tk.DISABLED)

                elif message_type == "status":
                    self.status_label.configure(text=message)

                elif message_type == "done":
                    self.progress.stop()
                    self.start_button.configure(state=tk.NORMAL)
                    self.stop_button.configure(state=tk.DISABLED)
                    self.status_label.configure(text=message)

        except queue.Empty:
            pass

        self.root.after(100, self.process_log_queue)

    def start_merge(self):
        if self.worker_thread and self.worker_thread.is_alive():
            messagebox.showwarning("Уже запущено", "Объединение уже выполняется.")
            return

        if len(self.source_folders) < 2:
            messagebox.showerror("Ошибка", "Выберите минимум две исходные папки.")
            return

        destination = self.destination_folder.get().strip()
        if not destination:
            messagebox.showerror("Ошибка", "Выберите папку назначения.")
            return

        destination_abs = os.path.abspath(destination)

        for folder in self.source_folders:
            if not os.path.exists(folder):
                messagebox.showerror("Ошибка", f"Исходная папка не существует:\n{folder}")
                return

            source_abs = os.path.abspath(folder)

            if source_abs == destination_abs:
                messagebox.showerror(
                    "Ошибка",
                    "Папка назначения не должна совпадать с исходной папкой."
                )
                return

        self.stop_requested = False
        self.progress.start(10)
        self.start_button.configure(state=tk.DISABLED)
        self.stop_button.configure(state=tk.NORMAL)

        self.clear_log()
        self.log("Запуск объединения...")
        self.set_status("Работаю...")

        self.worker_thread = threading.Thread(target=self.merge_directories, daemon=True)
        self.worker_thread.start()

    def request_stop(self):
        self.stop_requested = True
        self.log("Запрошена остановка. Дождитесь завершения текущей операции...")
        self.set_status("Остановка...")

    def clear_log(self):
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def get_sha256(self, file_path):
        sha256_hash = hashlib.sha256()

        try:
            with open(file_path, "rb") as f:
                for byte_block in iter(lambda: f.read(CHUNK_SIZE), b""):
                    if self.stop_requested:
                        return None
                    sha256_hash.update(byte_block)

            return sha256_hash.hexdigest()

        except Exception as e:
            self.log(f"Ошибка чтения файла: {file_path}")
            self.log(f"Причина: {e}")
            return None

    def is_inside_folder(self, path, folder):
        try:
            path_abs = os.path.abspath(path)
            folder_abs = os.path.abspath(folder)
            return os.path.commonpath([path_abs, folder_abs]) == folder_abs
        except ValueError:
            # Например, разные диски на Windows: C:\ и D:\
            return False

    def collect_existing_hashes(self, destination_folder):
        hashes = set()

        if not os.path.exists(destination_folder):
            return hashes

        self.log(f"Проверка уже существующих файлов в папке назначения:")
        self.log(destination_folder)

        for root, dirs, files in os.walk(destination_folder):
            if self.stop_requested:
                break

            for file in files:
                if self.stop_requested:
                    break

                full_path = os.path.join(root, file)
                file_hash = self.get_sha256(full_path)

                if file_hash:
                    hashes.add(file_hash)

        self.log(f"Уже существующих уникальных файлов в папке назначения: {len(hashes)}")
        return hashes

    def make_unique_path(self, dest_path):
        base, ext = os.path.splitext(dest_path)
        counter = 1

        while os.path.exists(dest_path):
            dest_path = f"{base}_{counter}{ext}"
            counter += 1

        return dest_path

    def merge_directories(self):
        destination = self.destination_folder.get().strip()

        copied_count = 0
        duplicate_count = 0
        error_count = 0
        skipped_count = 0

        try:
            os.makedirs(destination, exist_ok=True)

            destination_abs = os.path.abspath(destination)
            seen_hashes = self.collect_existing_hashes(destination)

            for folder in self.source_folders:
                if self.stop_requested:
                    break

                self.log("")
                self.log(f"Сканирование исходной папки:")
                self.log(folder)

                folder_abs = os.path.abspath(folder)

                for root, dirs, files in os.walk(folder):
                    if self.stop_requested:
                        break

                    root_abs = os.path.abspath(root)

                    # Если папка назначения лежит внутри исходной,
                    # не заходим внутрь неё во время обхода.
                    dirs[:] = [
                        d for d in dirs
                        if not self.is_inside_folder(os.path.join(root_abs, d), destination_abs)
                    ]

                    for file in files:
                        if self.stop_requested:
                            break

                        full_path = os.path.join(root, file)

                        # На всякий случай не обрабатываем файлы из destination
                        if self.is_inside_folder(full_path, destination_abs):
                            skipped_count += 1
                            continue

                        self.set_status(f"Проверяю: {full_path}")

                        file_hash = self.get_sha256(full_path)

                        if not file_hash:
                            error_count += 1
                            continue

                        if file_hash in seen_hashes:
                            duplicate_count += 1
                            continue

                        rel_path = os.path.relpath(full_path, folder_abs)
                        dest_path = os.path.join(destination_abs, rel_path)
                        dest_path = self.make_unique_path(dest_path)

                        try:
                            os.makedirs(os.path.dirname(dest_path), exist_ok=True)
                            shutil.copy2(full_path, dest_path)

                            seen_hashes.add(file_hash)
                            copied_count += 1

                            self.log(f"Скопировано: {full_path}")
                            self.log(f"        -> {dest_path}")

                        except Exception as e:
                            error_count += 1
                            self.log(f"Ошибка копирования файла: {full_path}")
                            self.log(f"Причина: {e}")

            self.log("")
            self.log("Готово!" if not self.stop_requested else "Остановлено пользователем.")
            self.log(f"Скопировано уникальных файлов: {copied_count}")
            self.log(f"Отброшено дубликатов по SHA256: {duplicate_count}")
            self.log(f"Пропущено файлов из папки назначения: {skipped_count}")
            self.log(f"Ошибок чтения/копирования: {error_count}")

            final_status = "Готово" if not self.stop_requested else "Остановлено"
            self.log_queue.put(("done", final_status))

        except Exception as e:
            self.log(f"Критическая ошибка: {e}")
            self.log_queue.put(("done", "Ошибка"))


def main():
    root = tk.Tk()
    app = MergeFoldersApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

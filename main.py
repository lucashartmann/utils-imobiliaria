from view.app import App
import tkinter as tk

if __name__ == "__main__":
    root = tk.Tk()
    root.geometry("1180x760")
    root.minsize(900, 600)
    App(root).run()

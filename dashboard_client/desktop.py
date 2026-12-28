"""Windows desktop launcher for the central Private RAG dashboard."""
import queue
import socket
from urllib.parse import urlsplit
import threading
import time
import tkinter as tk
from tkinter import messagebox
import webbrowser


class Dashboard:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.server = self.url = None
        self.opened = False
        root.title("Private RAG")
        root.configure(bg="#f3f6f8")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        header = tk.Frame(root, bg="#10374a", padx=28, pady=22)
        header.pack(fill="x")
        tk.Label(header, text="Private RAG", bg="#10374a", fg="white",
                 font=("Segoe UI", 19, "bold")).pack(anchor="w")
        tk.Label(header, text="Document search and uploads", bg="#10374a",
                 fg="#bfdadf", font=("Segoe UI", 10)).pack(anchor="w")
        body = tk.Frame(root, bg="#f3f6f8", padx=28, pady=24)
        body.pack(fill="both")
        self.status = tk.Label(body, font=("Segoe UI", 13, "bold"), bg="#f3f6f8")
        self.status.pack(anchor="w")
        self.note = tk.Label(body, wraplength=390, width=49, height=4, anchor="nw",
                             justify="left", font=("Segoe UI", 10), bg="#f3f6f8", fg="#3d5362")
        self.note.pack(anchor="w", pady=(7,12))
        self.route = tk.Label(body, font=("Segoe UI", 9), bg="#f3f6f8", fg="#3d5362")
        self.route.pack(anchor="w", pady=(0,12))
        self.action = tk.Button(body, bg="#096756", fg="white", relief="flat",
                                activebackground="#074f43", activeforeground="white",
                                font=("Segoe UI", 11, "bold"), padx=15, pady=9, cursor="hand2")
        self.action.pack(fill="x")
        self.start()
        root.after(100, self.poll)

    def start(self):
        self.status.config(text="Connecting…", fg="#10374a")
        self.note.config(text="Checking the secure connection to the central laptop.")
        self.action.config(text="Please wait", state="disabled")
        self.route.config(text="")
        self.diagnostic=""
        threading.Thread(target=self.connect,daemon=True).start()

    def connect(self):
        try:
            import httpx
            import uvicorn
            from gateway import app, CENTRAL, TLS
            target=urlsplit(CENTRAL)
            addr=(target.hostname,target.port or 443)
            stage="route"
            self.diagnostic=f"Host: {addr[0]}:{addr[1]}"
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.connect(addr)
                self.diagnostic=f"This PC: {probe.getsockname()[0]}    "+self.diagnostic
            stage="tcp"
            with socket.create_connection(addr,timeout=5):
                pass
            stage="https"
            with httpx.Client(verify=TLS, trust_env=False, timeout=6) as client:
                response = client.get(CENTRAL+"/ui/login.html")
                if response.status_code == 403:
                    self.events.put("denied")
                    return
                response.raise_for_status()
                if 'id="login"' not in response.text:
                    self.events.put("unexpected")
                    return
            stage="local"
            if not self.server or not self.server.started:
                sock = socket.socket()
                if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
                    sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                sock.bind(("127.0.0.1",0))
                self.url = f"http://127.0.0.1:{sock.getsockname()[1]}/ui/"
                self.server = uvicorn.Server(uvicorn.Config(app,log_config=None,access_log=False,
                    loop="asyncio",http="h11",ws="none",lifespan="off",proxy_headers=False))
                thread = threading.Thread(target=self.server.run,kwargs={"sockets":[sock]},daemon=True)
                thread.start()
                for _ in range(100):
                    if self.server.started:
                        break
                    if not thread.is_alive():
                        raise RuntimeError("Local server failed")
                    time.sleep(.05)
                if not self.server.started:
                    raise RuntimeError("Local server timed out")
            with httpx.Client(trust_env=False,timeout=8) as client:
                check = client.get(self.url)
                check.raise_for_status()
            self.events.put("ready")
        except Exception as exc:
            msg=str(exc).lower()
            stage=locals().get("stage","setup")
            code=getattr(exc,"winerror",None) or type(exc).__name__
            self.diagnostic=getattr(self,"diagnostic","")+f"\n{stage.upper()} · {code}"
            if "certificate" in msg or "ssl" in msg:
                self.events.put("certificate")
            elif stage=="route":
                self.events.put("route")
            elif isinstance(exc,ConnectionRefusedError):
                self.events.put("refused")
            elif stage=="tcp":
                self.events.put("blocked")
            elif stage=="local":
                self.events.put("install")
            elif isinstance(exc,(ImportError,FileNotFoundError,RuntimeError)):
                self.events.put("install")
            else:
                self.events.put("offline")

    def poll(self):
        try:
            result=self.events.get_nowait()
        except queue.Empty:
            self.root.after(100,self.poll)
            return
        self.route.config(text=self.diagnostic)
        if result=="ready":
            self.status.config(text="Connected",fg="#096756")
            self.note.config(text="Keep this window open while using the dashboard. Uploaded documents are saved on the central laptop.")
            self.action.config(text="Open dashboard",state="normal",command=self.open_browser)
            if not self.opened:
                self.open_browser()
        else:
            title,detail={
                "route":("No network route","Connect to the same Wi-Fi as the host and check the active network adapter."),
                "blocked":("Network connection failed","Check that both laptops share a non-guest Wi-Fi network. Send the addresses and error below to the host. No password was sent."),
                "refused":("Connection refused","Ask the host to check that the shared dashboard is running on the displayed port."),
                "denied":("Device not authorized","Ask the host to check your Wi-Fi IP address against the permitted devices."),
                "certificate":("Certificate check failed","Confirm your clock is correct and get the latest client from the host. Do not enter a password."),
                "unexpected":("Unexpected server response","Check that you are on the correct network and contact the host."),
                "install":("Could not start the app","Extract the full ZIP into a writable folder. For the source version, reinstall the client requirements."),
                "offline":("Cannot reach the central laptop","Check your Wi-Fi. Ask the host to check that the dashboard is running and your device is allowed through the firewall.")
            }[result]
            self.status.config(text=title,fg="#953a20")
            self.note.config(text=detail)
            self.action.config(text="Try again",state="normal",command=self.start)
        self.root.after(100,self.poll)

    def open_browser(self):
        self.opened=True
        try:
            if webbrowser.open(self.url):
                return
        except webbrowser.Error:
            pass
        self.root.clipboard_clear()
        self.root.clipboard_append(self.url)
        messagebox.showinfo("Open dashboard","Paste the copied local address into your browser:\n"+self.url)

    def close(self):
        if self.server:
            self.server.should_exit=True
        self.root.destroy()


if __name__=="__main__":
    root=tk.Tk()
    Dashboard(root)
    root.mainloop()
